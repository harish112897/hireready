"""Registration (email/mobile + OTP), login, forgot/reset password."""
import secrets
from datetime import timedelta

from flask import Blueprint, current_app, g, jsonify, request
from werkzeug.security import check_password_hash, generate_password_hash

from extensions import db
from models import Otp, Profile, User
from services.mailer import send_email, send_sms
from utils import (auth_required, classify_identifier, err, hash_code, make_token, utcnow,
                   validate_password, validate_username)

bp = Blueprint("auth", __name__, url_prefix="/api/auth")


def _find_user_by_contact(kind, value):
    return User.query.filter_by(**{kind: value}).first()


def _issue_otp(kind, target, purpose):
    cfg = current_app.config
    last = Otp.query.filter_by(target=target, purpose=purpose).order_by(Otp.created_at.desc()).first()
    if last and (utcnow() - last.created_at).total_seconds() < cfg["OTP_RESEND_SECONDS"]:
        wait = int(cfg["OTP_RESEND_SECONDS"] - (utcnow() - last.created_at).total_seconds())
        return None, f"Please wait {wait}s before requesting another code."
    code = f"{secrets.randbelow(10 ** 6):06d}"
    Otp.query.filter_by(target=target, purpose=purpose, consumed=False).update({"consumed": True})
    db.session.add(Otp(target=target, purpose=purpose, code_hash=hash_code(code),
                       expires_at=utcnow() + timedelta(minutes=cfg["OTP_TTL_MINUTES"])))
    db.session.commit()

    app = cfg["APP_NAME"]
    action = "verify your account" if purpose == "register" else "reset your password"
    text = f"{code} is your {app} code to {action}. It expires in {cfg['OTP_TTL_MINUTES']} minutes. Don't share it with anyone."
    if kind == "email":
        ok, e = send_email(target, f"{code} is your {app} verification code", f"Hi,\n\n{text}\n\n— {app} Team")
    else:
        ok, e = send_sms(target, text)
    if not ok:
        return None, e
    return code, None


def _check_otp(target, purpose, code):
    cfg = current_app.config
    otp = (Otp.query.filter_by(target=target, purpose=purpose, consumed=False)
           .order_by(Otp.created_at.desc()).first())
    if not otp or otp.expires_at < utcnow():
        return "This code has expired. Request a new one."
    if otp.attempts >= cfg["OTP_MAX_ATTEMPTS"]:
        return "Too many incorrect attempts. Request a new code."
    if not code or otp.code_hash != hash_code(str(code).strip()):
        otp.attempts += 1
        db.session.commit()
        return "That code didn't work. Check it and try again."
    otp.consumed = True
    return None


def _otp_response(kind, code, message):
    body = {"message": message, "channel": kind}
    if current_app.config["DEV_MODE"]:
        body["dev_otp"] = code  # NEVER enable DEV_MODE in production
    return jsonify(body)


# ------------------------------------------------------------------ registration
@bp.get("/username-available")
def username_available():
    u = (request.args.get("username") or "").strip()
    problem = validate_username(u)
    if problem:
        return jsonify(available=False, reason=problem)
    taken = User.query.filter(db.func.lower(User.username) == u.lower()).first() is not None
    return jsonify(available=not taken, reason="That username is taken." if taken else None)


@bp.post("/register/start")
def register_start():
    data = request.get_json(silent=True) or {}
    kind, target = classify_identifier(data.get("identifier"))
    if not kind:
        return err("Please enter a valid email address or 10-digit mobile number.")
    if _find_user_by_contact(kind, target):
        return err(f"Someone's already using that {'email' if kind == 'email' else 'phone number'}. Sign in instead.", 409)
    code, problem = _issue_otp(kind, target, "register")
    if problem:
        return err(problem, 429)
    where = "email" if kind == "email" else "phone"
    return _otp_response(kind, code, f"We sent a 6-digit code to your {where} {target}.")


@bp.post("/register/complete")
def register_complete():
    data = request.get_json(silent=True) or {}
    kind, target = classify_identifier(data.get("identifier"))
    username = (data.get("username") or "").strip()
    password = data.get("password") or ""
    if not kind:
        return err("Please enter a valid email address or mobile number.")
    problem = validate_username(username)
    if problem:
        return err(problem)
    if User.query.filter(db.func.lower(User.username) == username.lower()).first():
        return err("That username is taken. Try another.", 409)
    problem = validate_password(password, username, target if kind == "email" else None)
    if problem:
        return err(problem)
    if _find_user_by_contact(kind, target):
        return err("An account with this contact already exists. Sign in instead.", 409)
    problem = _check_otp(target, "register", data.get("otp"))
    if problem:
        return err(problem)

    user = User(username=username, password_hash=generate_password_hash(password), **{kind: target})
    db.session.add(user)
    db.session.flush()
    db.session.add(Profile(user_id=user.id, **{kind: target}))
    db.session.commit()
    return jsonify(token=make_token(user), user=user.to_dict()), 201


# ------------------------------------------------------------------ login
@bp.post("/login")
def login():
    cfg = current_app.config
    data = request.get_json(silent=True) or {}
    ident = (data.get("identifier") or "").strip()
    password = data.get("password") or ""
    if not ident or not password:
        return err("Please enter your username (or email/phone) and password.")

    kind, norm = classify_identifier(ident)
    user = _find_user_by_contact(kind, norm) if kind else None
    if not user:
        user = User.query.filter(db.func.lower(User.username) == ident.lower()).first()

    if user and user.locked_until and user.locked_until > utcnow():
        mins = int((user.locked_until - utcnow()).total_seconds() // 60) + 1
        return err(f"Too many failed attempts. Try again in {mins} minute(s) or reset your password.", 423)
    if not user or not check_password_hash(user.password_hash, password):
        if user:
            user.failed_logins = (user.failed_logins or 0) + 1
            if user.failed_logins >= cfg["LOGIN_MAX_FAILS"]:
                user.locked_until = utcnow() + timedelta(minutes=cfg["LOGIN_LOCK_MINUTES"])
                user.failed_logins = 0
            db.session.commit()
        return err("Wrong username or password. Try again or reset your password.", 401)

    user.failed_logins, user.locked_until = 0, None
    db.session.commit()
    return jsonify(token=make_token(user), user=user.to_dict())


@bp.get("/me")
@auth_required()
def me():
    return jsonify(user=g.user.to_dict())


# ------------------------------------------------------------------ forgot / reset
@bp.post("/forgot/start")
def forgot_start():
    data = request.get_json(silent=True) or {}
    kind, target = classify_identifier(data.get("identifier"))
    if not kind:
        return err("Please enter the email address or mobile number on your account.")
    generic = "If an account exists for that contact, we've sent a 6-digit code to it."
    user = _find_user_by_contact(kind, target)
    if not user:  # don't reveal which contacts are registered
        return jsonify(message=generic, channel=kind)
    code, problem = _issue_otp(kind, target, "reset")
    if problem:
        return err(problem, 429)
    return _otp_response(kind, code, generic)


@bp.post("/forgot/reset")
def forgot_reset():
    data = request.get_json(silent=True) or {}
    kind, target = classify_identifier(data.get("identifier"))
    password = data.get("new_password") or ""
    user = _find_user_by_contact(kind, target) if kind else None
    if not user:
        return err("This code has expired. Request a new one.")
    problem = validate_password(password, user.username, user.email)
    if problem:
        return err(problem)
    if check_password_hash(user.password_hash, password):
        return err("Your new password can't be the same as your current password.")
    problem = _check_otp(target, "reset", data.get("otp"))
    if problem:
        return err(problem)
    user.password_hash = generate_password_hash(password)
    user.token_version = (user.token_version or 0) + 1  # sign out everywhere
    user.failed_logins, user.locked_until = 0, None
    db.session.commit()
    return jsonify(message="Your password has been changed. Sign in with your new password.")


@bp.post("/change-password")
@auth_required()
def change_password():
    data = request.get_json(silent=True) or {}
    user = g.user
    if not check_password_hash(user.password_hash, data.get("current_password") or ""):
        return err("Your current password is incorrect.")
    new = data.get("new_password") or ""
    problem = validate_password(new, user.username, user.email)
    if problem:
        return err(problem)
    if check_password_hash(user.password_hash, new):
        return err("Your new password can't be the same as your current password.")
    user.password_hash = generate_password_hash(new)
    user.token_version = (user.token_version or 0) + 1
    db.session.commit()
    return jsonify(message="Password changed.", token=make_token(user))
