"""Candidate APIs: profile, resume auto-fill, documents, qualifying test, payments, interviews."""
import os
import re
import secrets
import uuid
from datetime import timedelta

from flask import Blueprint, current_app, g, jsonify, request, send_file
from sqlalchemy import update
from werkzeug.utils import secure_filename

from extensions import db
from models import Document, Interview, InterviewSlot, Payment, Profile, QualifyingTest, iso
from services import payments
from services.question_bank import ROLE_TOPICS
from services.resume_parser import parse_resume
from services.test_generator import generate_test, public_questions, score_test
from utils import EMAIL_RE, PASSWORD_RULES, USERNAME_RULES, auth_required, classify_identifier, err, parse_iso, utcnow

bp = Blueprint("user", __name__, url_prefix="/api")

RESUME_EXT = {"pdf", "docx", "txt"}
DOC_EXT = {"pdf", "doc", "docx", "png", "jpg", "jpeg", "txt"}
DOC_TYPES = ["Experience Letter", "Offer / Appointment Letter", "Relieving Letter", "Payslip",
             "Certificate", "Project Document", "ID Proof", "Other"]
QUALIFICATIONS = ["B.Tech", "B.E.", "BCA", "B.Sc", "B.Com", "BBA", "B.A.", "M.Tech", "M.E.", "MCA", "M.Sc",
                  "MBA", "M.Com", "Diploma", "12th / PUC", "Ph.D"]
ACTIVE_INTERVIEW = ("booked", "details_sent")


# ------------------------------------------------------------------ helpers
def _profile():
    p = g.user.profile
    if not p:
        p = Profile(user_id=g.user.id, email=g.user.email, phone=g.user.phone)
        db.session.add(p)
        db.session.commit()
    return p


def _clean_list(value, max_items, max_len):
    if isinstance(value, str):
        value = value.split(",")
    out, seen = [], set()
    for v in value or []:
        s = str(v).strip()[:max_len]
        if s and s.lower() not in seen:
            seen.add(s.lower())
            out.append(s)
    return out[:max_items]


def _clean_entries(value, keys, max_items):
    out = []
    for item in value or []:
        if not isinstance(item, dict):
            continue
        row = {k: str(item.get(k) or "").strip()[:1000 if k == "description" else 255] for k in keys}
        if any(row.values()):
            out.append(row)
    return out[:max_items]


def _save_upload(file, subdir, allowed):
    if not file or not file.filename:
        return None, "Choose a file to upload."
    ext = file.filename.rsplit(".", 1)[-1].lower() if "." in file.filename else ""
    if ext not in allowed:
        return None, f"Allowed file types: {', '.join(sorted(allowed))}."
    rel_dir = os.path.join(subdir, str(g.user.id))
    abs_dir = os.path.join(current_app.config["UPLOAD_DIR"], rel_dir)
    os.makedirs(abs_dir, exist_ok=True)
    rel_path = os.path.join(rel_dir, f"{uuid.uuid4().hex}.{ext}")
    abs_path = os.path.join(current_app.config["UPLOAD_DIR"], rel_path)
    file.save(abs_path)
    original = secure_filename(file.filename) or f"file.{ext}"
    return (rel_path, abs_path, original, os.path.getsize(abs_path)), None


def _abs(rel):
    return os.path.join(current_app.config["UPLOAD_DIR"], rel)


def _refresh_test(t):
    """Lazily expire missed tests and auto-submit timed-out ones."""
    cfg = current_app.config
    now = utcnow()
    changed = False
    if t.status == "scheduled" and now > t.scheduled_at + timedelta(minutes=cfg["TEST_START_WINDOW_MINUTES"]):
        t.status, changed = "expired", True
    elif t.status == "in_progress" and t.started_at and \
            now > t.started_at + timedelta(minutes=t.duration_min, seconds=cfg["TEST_GRACE_SECONDS"]):
        _finalize_test(t)
        changed = True
    return changed


def _finalize_test(t):
    correct, total, pct, breakdown = score_test(t.questions, t.answers)
    t.score, t.total, t.percent, t.breakdown = correct, total, pct, breakdown
    t.passed = pct >= current_app.config["PASS_PERCENT"]
    t.status, t.submitted_at = "submitted", utcnow()


def _user_tests(uid):
    tests = QualifyingTest.query.filter_by(user_id=uid).order_by(QualifyingTest.created_at.desc()).all()
    if any([_refresh_test(t) for t in tests]):
        db.session.commit()
    return tests


def _passed_test(uid):
    return QualifyingTest.query.filter_by(user_id=uid, passed=True).first()


def _active_interview(uid):
    return Interview.query.filter(Interview.user_id == uid, Interview.status.in_(ACTIVE_INTERVIEW)).first()


def _unused_payment(uid):
    return Payment.query.filter_by(user_id=uid, status="paid", interview_id=None).first()


def _fee(uid):
    cfg = current_app.config
    if Payment.query.filter_by(user_id=uid, status="paid").first():
        return cfg["RETAKE_INTERVIEW_FEE"], "retake"
    return cfg["FIRST_INTERVIEW_FEE"], "first_interview"


# ------------------------------------------------------------------ meta (public)
@bp.get("/meta")
def meta():
    c = current_app.config
    return jsonify(app_name=c["APP_NAME"], roles=list(ROLE_TOPICS.keys()), qualifications=QUALIFICATIONS,
                   doc_types=DOC_TYPES, first_fee=c["FIRST_INTERVIEW_FEE"], retake_fee=c["RETAKE_INTERVIEW_FEE"],
                   pass_percent=c["PASS_PERCENT"], test_questions=c["TEST_QUESTION_COUNT"],
                   test_duration=c["TEST_DURATION_MINUTES"], test_window=c["TEST_START_WINDOW_MINUTES"],
                   password_rules=PASSWORD_RULES, username_rules=USERNAME_RULES, mock_payments=payments.is_mock())


# ------------------------------------------------------------------ profile
@bp.get("/profile")
@auth_required()
def get_profile():
    return jsonify(profile=_profile().to_dict(), user=g.user.to_dict())


@bp.put("/profile")
@auth_required()
def update_profile():
    data = request.get_json(silent=True) or {}
    p = _profile()

    def s(key, maxlen):
        v = data.get(key)
        return str(v).strip()[:maxlen] if v is not None else ""

    for key, ml in (("name", 100), ("qualification", 150), ("target_role", 100)):
        if key in data:
            setattr(p, key, s(key, ml) or None)
    if "email" in data:
        e = s("email", 255)
        if e and not EMAIL_RE.match(e):
            return err("Please enter a valid email address.")
        p.email = e.lower() or None
    if "phone" in data:
        ph = s("phone", 20)
        if ph:
            kind, norm = classify_identifier(ph)
            if kind != "phone":
                return err("Please enter a valid 10-digit mobile number.")
            ph = norm
        p.phone = ph or None
    if "github_url" in data:
        gh = s("github_url", 255)
        if gh:
            if not re.match(r"^(https?://)?(www\.)?github\.com/[A-Za-z0-9_\-]+(/[\w.\-]*)*/?$", gh, re.I):
                return err("Please enter a valid GitHub link, e.g. https://github.com/username")
            if not gh.lower().startswith("http"):
                gh = "https://" + gh
        p.github_url = gh or None
    if "skills" in data:
        p.skills = _clean_list(data["skills"], 40, 60)
    if "courses" in data:
        p.courses = _clean_list(data["courses"], 30, 150)
    if "projects" in data:
        p.projects = _clean_entries(data["projects"], ["title", "link", "description"], 20)
    if "experience" in data:
        p.experience = _clean_entries(data["experience"], ["title", "duration", "description"], 20)
    if "is_fresher" in data or "experience_years" in data:
        fresher = bool(data.get("is_fresher", p.is_fresher))
        try:
            years = float(data.get("experience_years", p.experience_years) or 0)
        except (TypeError, ValueError):
            return err("Experience must be a number of years.")
        if not 0 <= years <= 50:
            return err("Experience must be between 0 and 50 years.")
        if fresher:
            years = 0.0
        elif years == 0:
            return err("Enter your years of experience, or choose 'Fresher'.")
        p.is_fresher, p.experience_years = fresher, years
    p.updated_at = utcnow()
    db.session.commit()
    return jsonify(profile=p.to_dict())


@bp.post("/profile/resume")
@auth_required()
def upload_resume():
    saved, problem = _save_upload(request.files.get("file"), "resumes", RESUME_EXT)
    if problem:
        return err(problem)
    rel, abs_path, original, _ = saved
    try:
        parsed = parse_resume(abs_path)
    except Exception as exc:  # noqa: BLE001
        os.remove(abs_path)
        msg = str(exc) if isinstance(exc, ValueError) else "We couldn't read this resume. Try a PDF or DOCX file."
        return err(msg, 422)

    p = _profile()
    if p.resume_path and os.path.exists(_abs(p.resume_path)):
        os.remove(_abs(p.resume_path))
    p.resume_path, p.resume_original_name = rel, original

    # Auto-create/refresh the profile from the resume
    for key in ("name", "email", "phone", "github_url", "qualification", "target_role"):
        if parsed.get(key):
            setattr(p, key, parsed[key])
    p.skills = _clean_list((p.skills or []) + parsed["skills"], 40, 60)
    p.courses = _clean_list((p.courses or []) + parsed["courses"], 30, 150)
    if parsed["projects"]:
        p.projects = parsed["projects"]
    if parsed["experience"]:
        p.experience = parsed["experience"]
    p.experience_years = parsed["experience_years"]
    p.is_fresher = parsed["is_fresher"]
    p.updated_at = utcnow()
    db.session.commit()
    return jsonify(profile=p.to_dict(), parsed=parsed)


@bp.get("/profile/resume")
@auth_required()
def download_resume():
    p = _profile()
    if not p.resume_path or not os.path.exists(_abs(p.resume_path)):
        return err("No resume uploaded.", 404)
    return send_file(_abs(p.resume_path), as_attachment=True, download_name=p.resume_original_name)


# ------------------------------------------------------------------ documents
@bp.get("/documents")
@auth_required()
def list_documents():
    docs = Document.query.filter_by(user_id=g.user.id).order_by(Document.uploaded_at.desc()).all()
    return jsonify(documents=[d.to_dict() for d in docs])


@bp.post("/documents")
@auth_required()
def upload_document():
    doc_type = (request.form.get("doc_type") or "Other").strip()
    if doc_type not in DOC_TYPES:
        doc_type = "Other"
    if Document.query.filter_by(user_id=g.user.id).count() >= 30:
        return err("You can upload up to 30 documents. Delete some first.")
    saved, problem = _save_upload(request.files.get("file"), "documents", DOC_EXT)
    if problem:
        return err(problem)
    rel, _, original, size = saved
    d = Document(user_id=g.user.id, doc_type=doc_type, original_name=original, stored_path=rel, size=size)
    db.session.add(d)
    db.session.commit()
    return jsonify(document=d.to_dict()), 201


@bp.get("/documents/<int:doc_id>")
@auth_required()
def download_document(doc_id):
    d = Document.query.filter_by(id=doc_id, user_id=g.user.id).first()
    if not d or not os.path.exists(_abs(d.stored_path)):
        return err("Document not found.", 404)
    return send_file(_abs(d.stored_path), as_attachment=True, download_name=d.original_name)


@bp.delete("/documents/<int:doc_id>")
@auth_required()
def delete_document(doc_id):
    d = Document.query.filter_by(id=doc_id, user_id=g.user.id).first()
    if not d:
        return err("Document not found.", 404)
    if os.path.exists(_abs(d.stored_path)):
        os.remove(_abs(d.stored_path))
    db.session.delete(d)
    db.session.commit()
    return jsonify(ok=True)


# ------------------------------------------------------------------ qualifying test
@bp.get("/tests")
@auth_required()
def list_tests():
    return jsonify(tests=[t.to_dict() for t in _user_tests(g.user.id)])


@bp.post("/tests/schedule")
@auth_required()
def schedule_test():
    cfg = current_app.config
    p = _profile()
    missing = p.missing_fields()
    if missing:
        return err("Complete your profile first. Missing: " + ", ".join(missing) + ".")
    tests = _user_tests(g.user.id)
    if any(t.passed for t in tests):
        return err("You've already qualified. Go ahead and book your interview.")
    if any(t.status in ("scheduled", "in_progress") for t in tests):
        return err("You already have a test scheduled. Reschedule it instead.")
    when = parse_iso((request.get_json(silent=True) or {}).get("scheduled_at"))
    if not when:
        return err("Pick a date and time for your test.")
    if when < utcnow() - timedelta(minutes=1):
        return err("Pick a time in the future.")
    if when > utcnow() + timedelta(days=60):
        return err("You can schedule up to 60 days ahead.")

    questions, topics = generate_test(p, cfg["TEST_QUESTION_COUNT"])
    if not questions:
        return err("We couldn't build a test for your profile. Add more skills and try again.")
    t = QualifyingTest(user_id=g.user.id, scheduled_at=when, role=p.target_role, topics=topics,
                       questions=questions, answers={}, duration_min=cfg["TEST_DURATION_MINUTES"])
    db.session.add(t)
    db.session.commit()
    return jsonify(test=t.to_dict()), 201


@bp.put("/tests/<int:test_id>")
@auth_required()
def reschedule_test(test_id):
    t = QualifyingTest.query.filter_by(id=test_id, user_id=g.user.id).first()
    if not t:
        return err("Test not found.", 404)
    _refresh_test(t)
    if t.status not in ("scheduled", "expired"):
        return err("Only tests that haven't started can be rescheduled.")
    when = parse_iso((request.get_json(silent=True) or {}).get("scheduled_at"))
    if not when or when < utcnow() - timedelta(minutes=1) or when > utcnow() + timedelta(days=60):
        return err("Pick a valid future date and time (within 60 days).")
    p = _profile()
    t.questions, t.topics = generate_test(p, current_app.config["TEST_QUESTION_COUNT"])  # fresh paper
    t.role, t.scheduled_at, t.status, t.answers = p.target_role, when, "scheduled", {}
    db.session.commit()
    return jsonify(test=t.to_dict())


def _test_payload(t):
    ends = t.started_at + timedelta(minutes=t.duration_min)
    return jsonify(test=t.to_dict(), questions=public_questions(t.questions), answers=t.answers or {},
                   ends_at=iso(ends), server_now=iso(utcnow()))


@bp.post("/tests/<int:test_id>/start")
@auth_required()
def start_test(test_id):
    t = QualifyingTest.query.filter_by(id=test_id, user_id=g.user.id).first()
    if not t:
        return err("Test not found.", 404)
    if _refresh_test(t):
        db.session.commit()
    if t.status == "in_progress":
        return _test_payload(t)
    if t.status == "expired":
        return err("You missed this test window. Please reschedule.")
    if t.status != "scheduled":
        return err("This test has already been submitted.")
    if current_app.config["ENFORCE_TEST_TIME"] and utcnow() < t.scheduled_at:
        return err("Your test opens at the scheduled time.")
    t.status, t.started_at = "in_progress", utcnow()
    db.session.commit()
    return _test_payload(t)


@bp.post("/tests/<int:test_id>/save")
@auth_required()
def save_answers(test_id):
    t = QualifyingTest.query.filter_by(id=test_id, user_id=g.user.id, status="in_progress").first()
    if not t:
        return err("Test not in progress.", 404)
    answers = (request.get_json(silent=True) or {}).get("answers") or {}
    valid_ids = {q["id"] for q in t.questions}
    t.answers = {k: v for k, v in answers.items() if k in valid_ids}
    db.session.commit()
    return jsonify(ok=True)


@bp.post("/tests/<int:test_id>/submit")
@auth_required()
def submit_test(test_id):
    t = QualifyingTest.query.filter_by(id=test_id, user_id=g.user.id).first()
    if not t:
        return err("Test not found.", 404)
    if t.status == "submitted":
        return jsonify(test=t.to_dict())
    if t.status != "in_progress":
        return err("This test hasn't been started.")
    late = utcnow() > t.started_at + timedelta(minutes=t.duration_min, seconds=current_app.config["TEST_GRACE_SECONDS"])
    if not late:  # after the deadline only the autosaved answers count
        answers = (request.get_json(silent=True) or {}).get("answers") or {}
        valid_ids = {q["id"] for q in t.questions}
        t.answers = {k: v for k, v in answers.items() if k in valid_ids}
    _finalize_test(t)
    db.session.commit()
    return jsonify(test=t.to_dict())


# ------------------------------------------------------------------ interviews & payments
@bp.get("/interview/status")
@auth_required()
def interview_status():
    uid = g.user.id
    _user_tests(uid)
    passed = _passed_test(uid)
    fee, purpose = _fee(uid)
    unused = _unused_payment(uid)
    active = _active_interview(uid)
    done = Interview.query.filter_by(user_id=uid, status="completed").all()
    best = max((i.rating or 0 for i in done), default=None)
    return jsonify(
        eligible=bool(passed), passed_percent=passed.percent if passed else None,
        pass_percent=current_app.config["PASS_PERCENT"], fee=fee, purpose=purpose,
        paid_payment=unused.to_dict() if unused else None,
        active_interview=active.to_dict() if active else None,
        completed_count=len(done), best_rating=best, mock_payments=payments.is_mock(),
    )


@bp.get("/slots")
@auth_required()
def available_slots():
    after = utcnow() + timedelta(minutes=30)
    slots = (InterviewSlot.query.filter(InterviewSlot.is_booked.is_(False), InterviewSlot.start_at > after)
             .order_by(InterviewSlot.start_at).limit(500).all())
    return jsonify(slots=[s.to_public() for s in slots])


@bp.post("/payments/order")
@auth_required()
def create_payment_order():
    uid = g.user.id
    if not _passed_test(uid):
        return err(f"Score at least {current_app.config['PASS_PERCENT']:.0f}% in the qualifying test first.")
    if _active_interview(uid):
        return err("You already have an upcoming interview.")
    unused = _unused_payment(uid)
    if unused:
        return jsonify(already_paid=True, payment=unused.to_dict())

    amount, purpose = _fee(uid)
    pay = Payment(user_id=uid, amount=amount, purpose=purpose, status="created")
    if payments.is_mock():
        pay.provider, pay.order_id = "mock", "mock_order_" + secrets.token_hex(6)
    else:
        try:
            pay.provider = "razorpay"
            pay.order_id = payments.create_order(amount * 100, f"u{uid}-{secrets.token_hex(4)}")
        except Exception:  # noqa: BLE001
            current_app.logger.exception("Razorpay order failed")
            return err("Payment service is unavailable right now. Please try again.", 502)
    db.session.add(pay)
    db.session.commit()
    p = _profile()
    return jsonify(payment_id=pay.id, order_id=pay.order_id, amount=amount, purpose=purpose,
                   mock=payments.is_mock(), key_id=current_app.config["RAZORPAY_KEY_ID"] or None,
                   prefill={"name": p.name or "", "email": p.email or g.user.email or "",
                            "contact": p.phone or g.user.phone or ""})


@bp.post("/payments/verify")
@auth_required()
def verify_payment():
    data = request.get_json(silent=True) or {}
    pay = Payment.query.filter_by(id=data.get("payment_id"), user_id=g.user.id).first()
    if not pay:
        return err("Payment not found.", 404)
    if pay.status == "paid":
        return jsonify(payment=pay.to_dict())
    if pay.provider == "mock":
        if not payments.is_mock():
            return err("Mock payments are disabled.", 403)
        pay.provider_payment_id = "mock_pay_" + secrets.token_hex(6)
    else:
        if data.get("razorpay_order_id") != pay.order_id or not payments.verify_signature(
                pay.order_id, data.get("razorpay_payment_id"), data.get("razorpay_signature")):
            pay.status = "failed"
            db.session.commit()
            return err("Payment verification failed. If money was deducted it will be refunded.", 400)
        pay.provider_payment_id = data.get("razorpay_payment_id")
    pay.status, pay.paid_at = "paid", utcnow()
    db.session.commit()
    return jsonify(payment=pay.to_dict())


@bp.post("/interviews/book")
@auth_required()
def book_interview():
    uid = g.user.id
    if not _passed_test(uid):
        return err("Pass the qualifying test first.")
    if _active_interview(uid):
        return err("You already have an upcoming interview.")
    pay = _unused_payment(uid)
    if not pay:
        return err("Please pay the interview fee first.", 402)
    try:
        slot_id = int((request.get_json(silent=True) or {}).get("slot_id"))
    except (TypeError, ValueError):
        return err("Pick an interview slot.")
    slot = db.session.get(InterviewSlot, slot_id)
    if not slot or slot.start_at <= utcnow() + timedelta(minutes=30):
        return err("This slot is no longer available. Pick another.", 409)

    res = db.session.execute(update(InterviewSlot)
                             .where(InterviewSlot.id == slot_id, InterviewSlot.is_booked.is_(False))
                             .values(is_booked=True))
    if res.rowcount != 1:
        db.session.rollback()
        return err("Someone just booked this slot. Pick another.", 409)
    attempt = Interview.query.filter(Interview.user_id == uid, Interview.status != "cancelled").count() + 1
    iv = Interview(user_id=uid, slot_id=slot_id, payment_id=pay.id, attempt_no=attempt, status="booked")
    db.session.add(iv)
    db.session.flush()
    pay.interview_id = iv.id
    db.session.commit()
    return jsonify(interview=iv.to_dict()), 201


@bp.get("/interviews")
@auth_required()
def my_interviews():
    rows = Interview.query.filter_by(user_id=g.user.id).order_by(Interview.created_at.desc()).all()
    return jsonify(interviews=[i.to_dict() for i in rows])


@bp.get("/payments")
@auth_required()
def my_payments():
    rows = Payment.query.filter_by(user_id=g.user.id).order_by(Payment.created_at.desc()).all()
    return jsonify(payments=[p.to_dict() for p in rows if p.status != "created"])
