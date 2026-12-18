from datetime import datetime, timezone

from extensions import db


def utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def iso(dt):
    return dt.isoformat(timespec="seconds") + "Z" if dt else None


class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(30), unique=True, nullable=False, index=True)
    email = db.Column(db.String(255), unique=True, index=True)
    phone = db.Column(db.String(20), unique=True, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(10), default="user", nullable=False)  # user | admin
    failed_logins = db.Column(db.Integer, default=0)
    locked_until = db.Column(db.DateTime)
    token_version = db.Column(db.Integer, default=0)  # bump to invalidate all sessions
    created_at = db.Column(db.DateTime, default=utcnow)

    profile = db.relationship("Profile", uselist=False, back_populates="user", cascade="all, delete-orphan")

    def to_dict(self):
        return {"id": self.id, "username": self.username, "email": self.email, "phone": self.phone,
                "role": self.role, "created_at": iso(self.created_at)}


class Otp(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    target = db.Column(db.String(255), index=True, nullable=False)
    purpose = db.Column(db.String(20), nullable=False)  # register | reset
    code_hash = db.Column(db.String(128), nullable=False)
    attempts = db.Column(db.Integer, default=0)
    consumed = db.Column(db.Boolean, default=False)
    expires_at = db.Column(db.DateTime, nullable=False)
    created_at = db.Column(db.DateTime, default=utcnow)


class Profile(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), unique=True, nullable=False)
    user = db.relationship("User", back_populates="profile")

    name = db.Column(db.String(100))
    email = db.Column(db.String(255))
    phone = db.Column(db.String(20))
    qualification = db.Column(db.String(150))
    courses = db.Column(db.JSON, default=list)
    target_role = db.Column(db.String(100))
    skills = db.Column(db.JSON, default=list)
    github_url = db.Column(db.String(255))
    projects = db.Column(db.JSON, default=list)     # [{title, link, description}]
    experience = db.Column(db.JSON, default=list)   # [{title, duration, description}]
    experience_years = db.Column(db.Float, default=0)
    is_fresher = db.Column(db.Boolean, default=True)
    resume_path = db.Column(db.String(255))
    resume_original_name = db.Column(db.String(255))
    updated_at = db.Column(db.DateTime, default=utcnow)

    def missing_fields(self):
        missing = []
        if not self.name:
            missing.append("name")
        if not (self.email or self.phone):
            missing.append("email or phone")
        if not self.qualification:
            missing.append("qualification")
        if not self.target_role:
            missing.append("interview role")
        if not self.skills:
            missing.append("skills")
        return missing

    def to_dict(self):
        return {
            "name": self.name, "email": self.email, "phone": self.phone,
            "qualification": self.qualification, "courses": self.courses or [],
            "target_role": self.target_role, "skills": self.skills or [],
            "github_url": self.github_url, "projects": self.projects or [],
            "experience": self.experience or [], "experience_years": self.experience_years or 0,
            "is_fresher": bool(self.is_fresher),
            "resume_name": self.resume_original_name, "has_resume": bool(self.resume_path),
            "updated_at": iso(self.updated_at),
            "missing": self.missing_fields(), "complete": not self.missing_fields(),
        }


class Document(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), index=True, nullable=False)
    doc_type = db.Column(db.String(60), nullable=False)
    original_name = db.Column(db.String(255), nullable=False)
    stored_path = db.Column(db.String(255), nullable=False)
    size = db.Column(db.Integer, default=0)
    uploaded_at = db.Column(db.DateTime, default=utcnow)

    def to_dict(self):
        return {"id": self.id, "doc_type": self.doc_type, "name": self.original_name,
                "size": self.size, "uploaded_at": iso(self.uploaded_at)}


class QualifyingTest(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), index=True, nullable=False)
    scheduled_at = db.Column(db.DateTime, nullable=False)
    status = db.Column(db.String(20), default="scheduled")  # scheduled | in_progress | submitted | expired
    role = db.Column(db.String(100))
    topics = db.Column(db.JSON, default=list)
    questions = db.Column(db.JSON, default=list)            # includes correct answers – never sent to the client
    answers = db.Column(db.JSON, default=dict)
    duration_min = db.Column(db.Integer, default=30)
    started_at = db.Column(db.DateTime)
    submitted_at = db.Column(db.DateTime)
    score = db.Column(db.Integer)
    total = db.Column(db.Integer)
    percent = db.Column(db.Float)
    passed = db.Column(db.Boolean, default=False)
    breakdown = db.Column(db.JSON, default=dict)
    created_at = db.Column(db.DateTime, default=utcnow)

    def to_dict(self):
        return {
            "id": self.id, "scheduled_at": iso(self.scheduled_at), "status": self.status,
            "role": self.role, "topics": self.topics or [], "question_count": len(self.questions or []),
            "duration_min": self.duration_min, "started_at": iso(self.started_at),
            "submitted_at": iso(self.submitted_at), "score": self.score, "total": self.total,
            "percent": self.percent, "passed": bool(self.passed), "breakdown": self.breakdown or {},
        }


class InterviewSlot(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    start_at = db.Column(db.DateTime, nullable=False, index=True)
    duration_min = db.Column(db.Integer, default=45)
    interviewer_name = db.Column(db.String(100), nullable=False)
    interviewer_email = db.Column(db.String(255))
    meeting_link = db.Column(db.String(500))
    is_booked = db.Column(db.Boolean, default=False, nullable=False)
    created_at = db.Column(db.DateTime, default=utcnow)

    def to_public(self):
        return {"id": self.id, "start_at": iso(self.start_at), "duration_min": self.duration_min,
                "interviewer_name": self.interviewer_name}

    def to_dict(self):
        d = self.to_public()
        d.update(interviewer_email=self.interviewer_email, meeting_link=self.meeting_link, is_booked=self.is_booked)
        return d


class Payment(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), index=True, nullable=False)
    amount = db.Column(db.Integer, nullable=False)  # rupees
    purpose = db.Column(db.String(30), nullable=False)  # first_interview | retake
    status = db.Column(db.String(20), default="created")  # created | paid | failed
    provider = db.Column(db.String(20), default="mock")
    order_id = db.Column(db.String(100))
    provider_payment_id = db.Column(db.String(100))
    interview_id = db.Column(db.Integer, db.ForeignKey("interview.id", use_alter=True))
    created_at = db.Column(db.DateTime, default=utcnow)
    paid_at = db.Column(db.DateTime)

    def to_dict(self):
        return {"id": self.id, "amount": self.amount, "purpose": self.purpose, "status": self.status,
                "provider": self.provider, "order_id": self.order_id,
                "provider_payment_id": self.provider_payment_id, "interview_id": self.interview_id,
                "created_at": iso(self.created_at), "paid_at": iso(self.paid_at)}


class Interview(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), index=True, nullable=False)
    slot_id = db.Column(db.Integer, db.ForeignKey("interview_slot.id"), nullable=False)
    payment_id = db.Column(db.Integer, db.ForeignKey("payment.id"))
    attempt_no = db.Column(db.Integer, default=1)
    status = db.Column(db.String(20), default="booked")  # booked | details_sent | completed | cancelled
    rating = db.Column(db.Integer)
    technical_rating = db.Column(db.Integer)
    communication_rating = db.Column(db.Integer)
    feedback = db.Column(db.Text)
    mail_sent_at = db.Column(db.DateTime)
    created_at = db.Column(db.DateTime, default=utcnow)
    completed_at = db.Column(db.DateTime)

    user = db.relationship("User")
    slot = db.relationship("InterviewSlot")
    payment = db.relationship("Payment", foreign_keys=[payment_id])

    def to_dict(self, admin=False):
        s = self.slot
        d = {
            "id": self.id, "booking_ref": f"HR-{self.id:05d}", "attempt_no": self.attempt_no,
            "status": self.status, "start_at": iso(s.start_at) if s else None,
            "duration_min": s.duration_min if s else None,
            "interviewer_name": s.interviewer_name if s else None,
            "mail_sent_at": iso(self.mail_sent_at), "created_at": iso(self.created_at),
            "completed_at": iso(self.completed_at),
            "amount": self.payment.amount if self.payment else None,
        }
        # meeting link is revealed to the candidate only once the admin has sent the details
        if admin or self.mail_sent_at:
            d["meeting_link"] = s.meeting_link if s else None
        if admin or self.status == "completed":
            d.update(rating=self.rating, technical_rating=self.technical_rating,
                     communication_rating=self.communication_rating, feedback=self.feedback)
        if admin:
            p = self.user.profile if self.user else None
            d.update(user_id=self.user_id, slot_id=self.slot_id, username=self.user.username if self.user else None,
                     candidate_name=p.name if p else None, candidate_email=(p.email if p else None) or self.user.email,
                     role=p.target_role if p else None, interviewer_email=s.interviewer_email if s else None)
        return d
