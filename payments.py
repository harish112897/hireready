"""Razorpay integration (Orders API + signature verification).

Without RAZORPAY_KEY_ID / RAZORPAY_KEY_SECRET the app runs in mock mode: the UI asks the user to
confirm a simulated payment. Never enable mock mode in production.
"""
import hashlib
import hmac

import requests
from flask import current_app

RAZORPAY_ORDERS_URL = "https://api.razorpay.com/v1/orders"


def is_mock():
    cfg = current_app.config
    return not (cfg["RAZORPAY_KEY_ID"] and cfg["RAZORPAY_KEY_SECRET"])


def create_order(amount_paise, receipt):
    cfg = current_app.config
    resp = requests.post(
        RAZORPAY_ORDERS_URL,
        auth=(cfg["RAZORPAY_KEY_ID"], cfg["RAZORPAY_KEY_SECRET"]),
        json={"amount": amount_paise, "currency": "INR", "receipt": receipt},
        timeout=15,
    )
    resp.raise_for_status()
    return resp.json()["id"]


def verify_signature(order_id, payment_id, signature):
    if not (order_id and payment_id and signature):
        return False
    secret = current_app.config["RAZORPAY_KEY_SECRET"].encode()
    expected = hmac.new(secret, f"{order_id}|{payment_id}".encode(), hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature)
