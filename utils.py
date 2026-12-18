import functools
import hashlib
import hmac
import re
from datetime import datetime, timedelta, timezone

import jwt
from flask import current_app, g, jsonify, request

from extensions import db
from models import User, utcnow

EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$")
PHONE_DIGITS_RE = re.compile(r"^(?:91)?([6-9]\d{9})$")
USERNAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_\-]{2,29}$")

# Small sample of the most common passwords. LinkedIn rejects common passwords; extend this list
# (or load a full breached-password list) in production.
COMMON_PASSWORDS = {
    "123456", "1234567", "12345678", "123456789", "1234567890", "password", "password1", "password123",
    "qwerty", "qwerty123", "abc123", "111111", "000000", "123123", "iloveyou", "admin", "admin123",
    "welcome", "welcome1", "letmein", "monkey", "dragon", "football", "baseball", "sunshine", "princess",
    "linkedin", "passw0rd", "p@ssw0rd", "qwertyuiop", "1q2w3e4r", "zaq12wsx", "india123", "654321",
}

PASSWORD_RULES = [
    "Password must be 6 characters or more (max 128).",
    "Can't be a commonly used password.",
    "Can't contain your username or email name.",
    "Can't be the same as your current password (on reset).",
]
USERNAME_RULES = "3–30 characters; start with a letter; letters, numbers, '_' and '-' only."


def err(message, code=400, **extra):
    return jsonify({"error": message, **extra}), code


def classify_identifier(value):
    """Return ('email'|'phone'|None, normalized_value)."""
    v = (value or "").strip()
    if not v:
        return None, None
    if "@" in v:
        return ("email", v.lower()) if EMAIL_RE.match(v) else (None, None)
    digits = re.sub(r"\D", "", v)
    m = PHONE_DIGITS_RE.match(digits)
    if m and re.fullmatch(r"[\d\s\-+()]+", v):
        return "phone", "+91" + m.group(1)
    return None, None


def validate_username(username):
    if not username or not USERNAME_RE.match(username):
        return "Username must be " + USERNAME_RULES
    return None


def validate_password(password, username=None, email=None):
    if not password or len(password) < 6:
        return "Password must be 6 characters or more."
    if len(password) > 128:
        return "Password must be 128 characters or less."
    low = password.lower()
    if low in COMMON_PASSWORDS:
        return "Please choose a stronger password. This one is too common."
    if username and len(username) >= 3 and username.lower() in low:
        return "Password can't contain your username."
    if email and "@" in email:
        local = email.split("@")[0].lower()
        if len(local) >= 3 and local in low:
            return "Password can't contain your email name."
    return None


def hash_code(code):
    return hmac.new(current_app.config["SECRET_KEY"].encode(), code.encode(), hashlib.sha256).hexdigest()


def make_token(user):
    payload = {
        "sub": str(user.id), "role": user.role, "tv": user.token_version,
        "exp": datetime.now(timezone.utc) + timedelta(hours=current_app.config["JWT_EXP_HOURS"]),
    }
    return jwt.encode(payload, current_app.config["SECRET_KEY"], algorithm="HS256")


def auth_required(admin=False):
    def deco(fn):
        @functools.wraps(fn)
        def wrapper(*args, **kwargs):
            header = request.headers.get("Authorization", "")
            if not header.startswith("Bearer "):
                return err("Please sign in.", 401)
            try:
                payload = jwt.decode(header[7:], current_app.config["SECRET_KEY"], algorithms=["HS256"])
                user = db.session.get(User, int(payload["sub"]))
            except (jwt.PyJWTError, KeyError, ValueError):
                return err("Your session has expired. Please sign in again.", 401)
            if not user or payload.get("tv") != user.token_version:
                return err("Your session has expired. Please sign in again.", 401)
            if admin and user.role != "admin":
                return err("Admin access required.", 403)
            g.user = user
            return fn(*args, **kwargs)
        return wrapper
    return deco


def parse_iso(value):
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo:
        dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt


def local_time_str(dt):
    """Format a naive-UTC datetime in the display timezone (IST by default)."""
    from zoneinfo import ZoneInfo
    tz_name = current_app.config["DISPLAY_TZ"]
    local = dt.replace(tzinfo=timezone.utc).astimezone(ZoneInfo(tz_name))
    abbr = "IST" if tz_name == "Asia/Kolkata" else local.tzname()
    return local.strftime("%A, %d %B %Y, %I:%M %p ") + abbr


__all__ = ["err", "classify_identifier", "validate_username", "validate_password", "hash_code",
           "make_token", "auth_required", "parse_iso", "local_time_str", "utcnow",
           "PASSWORD_RULES", "USERNAME_RULES", "EMAIL_RE"]
