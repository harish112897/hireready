"""Admin APIs: dashboard, candidates, interview slots, interviews (mail, rate, cancel), payments."""
import os
import re
from datetime import timedelta

from flask import Blueprint, current_app, g, jsonify, request, send_file

from extensions import db
from models import Document, Interview, InterviewSlot, Payment, Profile, QualifyingTest, User
from services.mailer import build_ics, send_email
from utils import EMAIL_RE, auth_required, err, local_time_str, parse_iso, utcnow

bp = Blueprint("admin", __name__, url_prefix="/api/admin")


def _abs(rel):
    return os.path.join(current_app.config["UPLOAD_DIR"], rel)


def _int(v, lo, hi, default=None):
    try:
        n = int(v)
    except (TypeError, ValueError):
        return default
    return n if lo <= n <= hi else default


# ------------------------------------------------------------------ dashboard
@bp.get("/stats")
@auth_required(admin=True)
def stats():
    q = db.session.query
    revenue = q(db.func.coalesce(db.func.sum(Payment.amount), 0)).filter(Payment.status == "paid").scalar()
    return jsonify(
        candidates=User.query.filter_by(role="user").count(),
        tests_taken=QualifyingTest.query.filter_by(status="submitted").count(),
        tests_passed=QualifyingTest.query.filter_by(passed=True).count(),
        tests_upcoming=QualifyingTest.query.filter_by(status="scheduled").count(),
        interviews_upcoming=Interview.query.filter(Interview.status.in_(["booked", "details_sent"])).count(),
        interviews_pending_mail=Interview.query.filter_by(status="booked").count(),
        interviews_completed=Interview.query.filter_by(status="completed").count(),
        open_slots=InterviewSlot.query.filter(InterviewSlot.is_booked.is_(False), InterviewSlot.start_at > utcnow()).count(),
        revenue=int(revenue or 0),
    )


# ------------------------------------------------------------------ candidates
@bp.get("/users")
@auth_required(admin=True)
def users():
    term = (request.args.get("q") or "").strip().lower()
    query = User.query.filter_by(role="user").outerjoin(Profile)
    if term:
        like = f"%{term}%"
        query = query.filter(db.or_(db.func.lower(User.username).like(like), db.func.lower(Profile.name).like(like),
                                    db.func.lower(Profile.email).like(like), Profile.phone.like(like),
                                    db.func.lower(Profile.target_role).like(like)))
    rows = []
    for u in query.order_by(User.created_at.desc()).limit(300).all():
        p = u.profile
        best_test = db.session.query(db.func.max(QualifyingTest.percent)).filter_by(user_id=u.id).scalar()
        ivs = Interview.query.filter_by(user_id=u.id).all()
        rows.append({
            "id": u.id, "username": u.username, "name": p.name if p else None,
            "email": (p.email if p else None) or u.email, "phone": (p.phone if p else None) or u.phone,
            "role": p.target_role if p else None, "qualification": p.qualification if p else None,
            "experience": ("Fresher" if (not p or p.is_fresher) else f"{p.experience_years:g} yrs"),
            "best_test": best_test, "interviews": len([i for i in ivs if i.status != "cancelled"]),
            "best_rating": max((i.rating or 0 for i in ivs if i.status == "completed"), default=None),
            "joined": u.created_at.isoformat() + "Z",
        })
    return jsonify(users=rows)


@bp.get("/users/<int:uid>")
@auth_required(admin=True)
def user_detail(uid):
    u = db.session.get(User, uid)
    if not u or u.role != "user":
        return err("Candidate not found.", 404)
    return jsonify(
        user=u.to_dict(), profile=u.profile.to_dict() if u.profile else None,
        documents=[d.to_dict() for d in Document.query.filter_by(user_id=uid).order_by(Document.uploaded_at.desc())],
        tests=[t.to_dict() for t in QualifyingTest.query.filter_by(user_id=uid).order_by(QualifyingTest.created_at.desc())],
        interviews=[i.to_dict(admin=True) for i in Interview.query.filter_by(user_id=uid).order_by(Interview.created_at.desc())],
        payments=[p.to_dict() for p in Payment.query.filter_by(user_id=uid).order_by(Payment.created_at.desc())],
    )


@bp.get("/users/<int:uid>/resume")
@auth_required(admin=True)
def user_resume(uid):
    p = Profile.query.filter_by(user_id=uid).first()
    if not p or not p.resume_path or not os.path.exists(_abs(p.resume_path)):
        return err("No resume uploaded.", 404)
    return send_file(_abs(p.resume_path), as_attachment=True, download_name=p.resume_original_name)


@bp.get("/users/<int:uid>/documents/<int:doc_id>")
@auth_required(admin=True)
def user_document(uid, doc_id):
    d = Document.query.filter_by(id=doc_id, user_id=uid).first()
    if not d or not os.path.exists(_abs(d.stored_path)):
        return err("Document not found.", 404)
    return send_file(_abs(d.stored_path), as_attachment=True, download_name=d.original_name)


# ------------------------------------------------------------------ slots
@bp.get("/slots")
@auth_required(admin=True)
def list_slots():
    start = parse_iso(request.args.get("from")) or (utcnow() - timedelta(days=31))
    end = parse_iso(request.args.get("to")) or (utcnow() + timedelta(days=120))
    slots = (InterviewSlot.query.filter(InterviewSlot.start_at >= start, InterviewSlot.start_at <= end)
             .order_by(InterviewSlot.start_at).all())
    out = []
    for s in slots:
        d = s.to_dict()
        iv = Interview.query.filter(Interview.slot_id == s.id, Interview.status != "cancelled").first()
        d["booked_by"] = ({"interview_id": iv.id, "username": iv.user.username,
                           "name": iv.user.profile.name if iv.user.profile else None, "status": iv.status}
                          if iv else None)
        out.append(d)
    return jsonify(slots=out)


@bp.post("/slots")
@auth_required(admin=True)
def create_slots():
    data = request.get_json(silent=True) or {}
    start = parse_iso(data.get("start_at"))
    duration = _int(data.get("duration_min"), 15, 240)
    count = _int(data.get("count", 1), 1, 24)
    gap = _int(data.get("gap_min", 0), 0, 240)
    name = (data.get("interviewer_name") or "").strip()[:100]
    email = (data.get("interviewer_email") or "").strip()[:255]
    link = (data.get("meeting_link") or "").strip()[:500]
    if not start or start <= utcnow():
        return err("Pick a future start date and time.")
    if duration is None or count is None or gap is None:
        return err("Duration must be 15–240 min, slots 1–24, gap 0–240 min.")
    if not name:
        return err("Interviewer name is required.")
    if email and not EMAIL_RE.match(email):
        return err("Interviewer email is not valid.")
    if link and not re.match(r"^https?://", link, re.I):
        return err("Meeting link must start with http:// or https://")

    created, skipped = [], 0
    for i in range(count):
        st = start + timedelta(minutes=i * (duration + gap))
        clash = InterviewSlot.query.filter(
            db.func.lower(InterviewSlot.interviewer_name) == name.lower(),
            InterviewSlot.start_at < st + timedelta(minutes=duration),
            InterviewSlot.start_at > st - timedelta(minutes=240),
        ).all()
        if any(c.start_at + timedelta(minutes=c.duration_min) > st for c in clash):
            skipped += 1
            continue
        s = InterviewSlot(start_at=st, duration_min=duration, interviewer_name=name,
                          interviewer_email=email or None, meeting_link=link or None)
        db.session.add(s)
        created.append(s)
    db.session.commit()
    return jsonify(created=[s.to_dict() for s in created], skipped=skipped), 201


@bp.put("/slots/<int:slot_id>")
@auth_required(admin=True)
def update_slot(slot_id):
    s = db.session.get(InterviewSlot, slot_id)
    if not s:
        return err("Slot not found.", 404)
    data = request.get_json(silent=True) or {}
    if "meeting_link" in data:
        link = (data.get("meeting_link") or "").strip()
        if link and not re.match(r"^https?://", link, re.I):
            return err("Meeting link must start with http:// or https://")
        s.meeting_link = link or None
    if data.get("interviewer_name"):
        s.interviewer_name = data["interviewer_name"].strip()[:100]
    if "interviewer_email" in data:
        e = (data.get("interviewer_email") or "").strip()
        if e and not EMAIL_RE.match(e):
            return err("Interviewer email is not valid.")
        s.interviewer_email = e or None
    db.session.commit()
    return jsonify(slot=s.to_dict())


@bp.delete("/slots/<int:slot_id>")
@auth_required(admin=True)
def delete_slot(slot_id):
    s = db.session.get(InterviewSlot, slot_id)
    if not s:
        return err("Slot not found.", 404)
    if s.is_booked:
        return err("This slot is booked. Cancel the interview first.")
    if Interview.query.filter_by(slot_id=slot_id).first():
        return err("This slot has interview history and can't be deleted.")
    db.session.delete(s)
    db.session.commit()
    return jsonify(ok=True)


# ------------------------------------------------------------------ interviews
@bp.get("/interviews")
@auth_required(admin=True)
def list_interviews():
    status = request.args.get("status")
    q = Interview.query.join(InterviewSlot)
    if status:
        q = q.filter(Interview.status == status)
    rows = q.order_by(InterviewSlot.start_at.desc()).limit(500).all()
    return jsonify(interviews=[i.to_dict(admin=True) for i in rows])


def _candidate_email(iv):
    p = iv.user.profile
    return (p.email if p else None) or iv.user.email


@bp.post("/interviews/<int:iid>/send-mail")
@auth_required(admin=True)
def send_interview_mail(iid):
    iv = db.session.get(Interview, iid)
    if not iv:
        return err("Interview not found.", 404)
    if iv.status not in ("booked", "details_sent"):
        return err("Details can only be sent for upcoming interviews.")
    to = _candidate_email(iv)
    if not to:
        return err("This candidate has no email address on file.")
    data = request.get_json(silent=True) or {}
    note = (data.get("note") or "").strip()[:2000]
    slot, p = iv.slot, iv.user.profile
    app = current_app.config["APP_NAME"]
    name = (p.name if p else None) or iv.user.username
    when = local_time_str(slot.start_at)
    link = slot.meeting_link or "Will be shared before the interview"
    note_block = f"\n{note}\n" if note else ""

    body = f"""Hi {name},

Your {app} interview is confirmed. Here are the details:

  Booking ID     : HR-{iv.id:05d}
  Role           : {(p.target_role if p else None) or '-'}
  Date & time    : {when}
  Duration       : {slot.duration_min} minutes
  Interviewer    : {slot.interviewer_name}
  Meeting link   : {link}
  Attempt        : #{iv.attempt_no}
{note_block}
Before the interview:
  • Join 5 minutes early from a quiet place with a stable internet connection.
  • Keep your camera and microphone on.
  • Keep your resume and a valid photo ID handy.

A calendar invite is attached.

All the best,
{app} Team
"""
    ics = build_ics(f"hr-{iv.id}@{app.lower()}", slot.start_at, slot.duration_min,
                    f"{app} interview – {(p.target_role if p else '') or 'Interview'}",
                    f"Interviewer: {slot.interviewer_name}\nMeeting: {link}", slot.meeting_link)
    attachments = [("interview.ics", ics, "text", "calendar")]
    ok, problem = send_email(to, f"Interview scheduled – {when}", body, attachments)
    if not ok:
        return err(problem, 502)
    if data.get("cc_interviewer") and slot.interviewer_email:
        send_email(slot.interviewer_email, f"[Interviewer] {name} – {when}",
                   body.replace(f"Hi {name},", f"Hi {slot.interviewer_name},\n\nCandidate: {name} ({iv.user.username})"),
                   attachments)
    iv.status, iv.mail_sent_at = "details_sent", utcnow()
    db.session.commit()
    return jsonify(interview=iv.to_dict(admin=True), sent_to=to)


@bp.post("/interviews/<int:iid>/complete")
@auth_required(admin=True)
def complete_interview(iid):
    iv = db.session.get(Interview, iid)
    if not iv:
        return err("Interview not found.", 404)
    if iv.status not in ("booked", "details_sent", "completed"):
        return err("This interview was cancelled.")
    data = request.get_json(silent=True) or {}
    rating = _int(data.get("rating"), 1, 5)
    tech = _int(data.get("technical_rating"), 1, 5) if data.get("technical_rating") else None
    comm = _int(data.get("communication_rating"), 1, 5) if data.get("communication_rating") else None
    feedback = (data.get("feedback") or "").strip()[:4000]
    if not rating:
        return err("Give an overall rating from 1 to 5.")
    if len(feedback) < 10:
        return err("Write some feedback for the candidate (at least 10 characters).")
    iv.rating, iv.technical_rating, iv.communication_rating, iv.feedback = rating, tech, comm, feedback
    first_time = iv.status != "completed"
    iv.status = "completed"
    iv.completed_at = iv.completed_at or utcnow()
    db.session.commit()

    if first_time and data.get("notify", True):
        to = _candidate_email(iv)
        if to:
            app = current_app.config["APP_NAME"]
            send_email(to, f"Your {app} interview result is ready",
                       f"Hi,\n\nYour interview (HR-{iv.id:05d}) has been rated {rating}/5. "
                       f"Sign in to {app} to read the interviewer's feedback.\n\n"
                       f"Want a better rating? You can book another interview from your profile "
                       f"for ₹{current_app.config['RETAKE_INTERVIEW_FEE']}.\n\n— {app} Team")
    return jsonify(interview=iv.to_dict(admin=True))


@bp.post("/interviews/<int:iid>/cancel")
@auth_required(admin=True)
def cancel_interview(iid):
    iv = db.session.get(Interview, iid)
    if not iv:
        return err("Interview not found.", 404)
    if iv.status not in ("booked", "details_sent"):
        return err("Only upcoming interviews can be cancelled.")
    iv.status = "cancelled"
    if iv.slot:
        iv.slot.is_booked = False
    if iv.payment:
        iv.payment.interview_id = None  # candidate can re-book without paying again
    db.session.commit()
    to = _candidate_email(iv)
    if to:
        app = current_app.config["APP_NAME"]
        send_email(to, f"Your {app} interview was cancelled",
                   f"Hi,\n\nYour interview HR-{iv.id:05d} has been cancelled by our team. Your payment is kept – "
                   f"sign in to {app} and book a new slot at no extra cost.\n\n— {app} Team")
    return jsonify(interview=iv.to_dict(admin=True))


# ------------------------------------------------------------------ payments
@bp.get("/payments")
@auth_required(admin=True)
def list_payments():
    rows = Payment.query.filter(Payment.status != "created").order_by(Payment.created_at.desc()).limit(500).all()
    out = []
    for p in rows:
        d = p.to_dict()
        u = db.session.get(User, p.user_id)
        d["username"] = u.username if u else None
        d["name"] = u.profile.name if u and u.profile else None
        out.append(d)
    return jsonify(payments=out)
