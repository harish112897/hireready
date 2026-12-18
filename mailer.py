"""Email + SMS delivery.

- If SMTP_HOST is configured, emails are sent via SMTP (Gmail, SES, SendGrid SMTP, etc.).
- Otherwise each email is written as an .eml file to backend/outbox/ so you can open it locally.
- SMS is a stub that logs the message: plug in MSG91 / Twilio / AWS SNS in send_sms().
"""
import os
import smtplib
import ssl
import uuid
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage

from flask import current_app


def send_email(to, subject, body, attachments=None):
    """attachments: list of (filename, bytes|str, maintype, subtype). Returns (ok, error_message)."""
    cfg = current_app.config
    msg = EmailMessage()
    msg["From"] = cfg["MAIL_FROM"]
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(body)
    for filename, data, maintype, subtype in attachments or []:
        if isinstance(data, str):
            data = data.encode()
        msg.add_attachment(data, maintype=maintype, subtype=subtype, filename=filename)

    if not cfg["SMTP_HOST"]:
        os.makedirs(cfg["OUTBOX_DIR"], exist_ok=True)
        name = f"{datetime.now():%Y%m%d-%H%M%S}-{uuid.uuid4().hex[:6]}.eml"
        with open(os.path.join(cfg["OUTBOX_DIR"], name), "wb") as fh:
            fh.write(bytes(msg))
        current_app.logger.info("[MAIL→outbox] to=%s subject=%s file=%s", to, subject, name)
        return True, None

    try:
        if cfg["SMTP_USE_SSL"]:
            server = smtplib.SMTP_SSL(cfg["SMTP_HOST"], cfg["SMTP_PORT"], timeout=20,
                                      context=ssl.create_default_context())
        else:
            server = smtplib.SMTP(cfg["SMTP_HOST"], cfg["SMTP_PORT"], timeout=20)
            server.starttls(context=ssl.create_default_context())
        with server:
            if cfg["SMTP_USER"]:
                server.login(cfg["SMTP_USER"], cfg["SMTP_PASS"])
            server.send_message(msg)
        return True, None
    except Exception as exc:  # noqa: BLE001
        current_app.logger.exception("SMTP send failed")
        return False, f"Email could not be sent: {exc}"


def send_sms(phone, text):
    # TODO: integrate an SMS provider (MSG91 / Twilio / AWS SNS) here.
    current_app.logger.info("[SMS] to=%s text=%s", phone, text)
    return True, None


def build_ics(uid, start_utc, duration_min, summary, description, location):
    fmt = "%Y%m%dT%H%M%SZ"
    end = start_utc + timedelta(minutes=duration_min)
    desc = description.replace("\\", "\\\\").replace("\n", "\\n").replace(",", "\\,").replace(";", "\\;")
    return "\r\n".join([
        "BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//HireReady//Interview//EN", "METHOD:REQUEST",
        "BEGIN:VEVENT", f"UID:{uid}", f"DTSTAMP:{datetime.now(timezone.utc).strftime(fmt)}",
        f"DTSTART:{start_utc.strftime(fmt)}", f"DTEND:{end.strftime(fmt)}",
        f"SUMMARY:{summary}", f"DESCRIPTION:{desc}", f"LOCATION:{location or ''}",
        "END:VEVENT", "END:VCALENDAR", "",
    ])
