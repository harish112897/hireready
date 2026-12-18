import os

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

try:  # optional .env support
    from dotenv import load_dotenv
    load_dotenv(os.path.join(BASE_DIR, ".env"))
except ImportError:
    pass


def _bool(name, default):
    return os.getenv(name, "1" if default else "0").strip().lower() in ("1", "true", "yes", "on")


class Config:
    APP_NAME = os.getenv("APP_NAME", "HireReady")
    SECRET_KEY = os.getenv("SECRET_KEY", "dev-only-secret-change-me-in-production-0123456789")
    SQLALCHEMY_DATABASE_URI = os.getenv("DATABASE_URL", "sqlite:///" + os.path.join(BASE_DIR, "hireready.db"))
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    UPLOAD_DIR = os.getenv("UPLOAD_DIR", os.path.join(BASE_DIR, "uploads"))
    OUTBOX_DIR = os.path.join(BASE_DIR, "outbox")          # emails are written here when SMTP is not configured
    MAX_CONTENT_LENGTH = 10 * 1024 * 1024                 # 10 MB per upload

    JWT_EXP_HOURS = int(os.getenv("JWT_EXP_HOURS", "12"))

    # DEV_MODE: OTPs are returned in API responses so you can test without SMTP/SMS.
    DEV_MODE = _bool("DEV_MODE", True)

    # OTP / login rules
    OTP_TTL_MINUTES = 10
    OTP_MAX_ATTEMPTS = 5
    OTP_RESEND_SECONDS = 60
    LOGIN_MAX_FAILS = 5
    LOGIN_LOCK_MINUTES = 15

    # Email (SMTP). Leave SMTP_HOST empty to write emails to backend/outbox/ instead.
    SMTP_HOST = os.getenv("SMTP_HOST", "")
    SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
    SMTP_USER = os.getenv("SMTP_USER", "")
    SMTP_PASS = os.getenv("SMTP_PASS", "")
    SMTP_USE_SSL = _bool("SMTP_USE_SSL", False)
    MAIL_FROM = os.getenv("MAIL_FROM", "HireReady <no-reply@hireready.local>")
    DISPLAY_TZ = os.getenv("DISPLAY_TZ", "Asia/Kolkata")

    # Payments (Razorpay). Without keys the app runs in mock payment mode.
    RAZORPAY_KEY_ID = os.getenv("RAZORPAY_KEY_ID", "")
    RAZORPAY_KEY_SECRET = os.getenv("RAZORPAY_KEY_SECRET", "")
    FIRST_INTERVIEW_FEE = int(os.getenv("FIRST_INTERVIEW_FEE", "300"))
    RETAKE_INTERVIEW_FEE = int(os.getenv("RETAKE_INTERVIEW_FEE", "200"))

    # Qualifying test
    PASS_PERCENT = float(os.getenv("PASS_PERCENT", "75"))
    TEST_QUESTION_COUNT = int(os.getenv("TEST_QUESTION_COUNT", "20"))
    TEST_DURATION_MINUTES = int(os.getenv("TEST_DURATION_MINUTES", "30"))
    TEST_START_WINDOW_MINUTES = int(os.getenv("TEST_START_WINDOW_MINUTES", "60"))  # how long after the slot the test can still be started
    TEST_GRACE_SECONDS = 60
    ENFORCE_TEST_TIME = _bool("ENFORCE_TEST_TIME", True)  # set 0 to allow starting before the scheduled time (testing)

    # Seed admin (created on first run)
    ADMIN_USERNAME = os.getenv("ADMIN_USERNAME", "admin")
    ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "Admin@12345")
    ADMIN_EMAIL = os.getenv("ADMIN_EMAIL", "admin@hireready.local")
