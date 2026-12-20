"""Opt-in, email-delivered, short-lived password recovery for non-admin local accounts."""
import hashlib
import hmac
import json
import os
import urllib.request
from itsdangerous import URLSafeTimedSerializer, BadData

TTL_SECONDS = 900
ALLOWED_ROLES = {"USER", "GUIDE", "PARTNER"}

def enabled():
    return (os.getenv("HDVIA_PASSWORD_RESET_ENABLED") == "1"
            and bool(os.getenv("HDVIA_RESEND_API_KEY"))
            and bool(os.getenv("HDVIA_RESET_FROM_EMAIL")))

def eligible(row):
    return bool(row and row["status"] == "ACTIVE" and row["role"] in ALLOWED_ROLES
                and row["password_hash"] and not row["email"].endswith(".local"))

def _fingerprint(secret, row):
    material = json.dumps([row["id"], row["email"], row["session_version"], row["password_hash"]])
    return hmac.new(secret.encode() if isinstance(secret, str) else secret,
                    material.encode(), hashlib.sha256).hexdigest()

def issue(secret, row):
    if not eligible(row):
        raise ValueError("Account not eligible")
    return URLSafeTimedSerializer(secret, salt="hdvia-password-recovery-v1").dumps(
        {"uid": row["id"], "proof": _fingerprint(secret, row)})

def valid(secret, row, token):
    if not eligible(row) or not isinstance(token, str) or not 0 < len(token) <= 1024:
        return False
    try:
        value = URLSafeTimedSerializer(secret, salt="hdvia-password-recovery-v1").loads(token, max_age=TTL_SECONDS)
        return (isinstance(value, dict) and value.get("uid") == row["id"]
                and isinstance(value.get("proof"), str)
                and hmac.compare_digest(value["proof"], _fingerprint(secret, row)))
    except (BadData, ValueError, TypeError):
        return False

def deliver(email, token):
    """No token in URL/logs. The user pastes the code into the same-origin form."""
    if not enabled():
        return False
    body = json.dumps({
        "from": os.environ["HDVIA_RESET_FROM_EMAIL"], "to": [email],
        "subject": "Mã khôi phục mật khẩu HDVIA",
        "text": "Mã có hiệu lực 15 phút, dùng một lần. Mở www.hdvia.vn/quen-mat-khau và nhập mã. Nếu bạn không yêu cầu, hãy bỏ qua email.\\n\\n" + token,
    }, ensure_ascii=False).encode()
    req = urllib.request.Request("https://api.resend.com/emails", data=body, method="POST",
          headers={"Authorization": "Bearer " + os.environ["HDVIA_RESEND_API_KEY"],
                   "Content-Type": "application/json", "User-Agent": "HDVIA-password-recovery/1"})
    try:
        # Do not allow a redirect to carry the delivery API credential elsewhere.
        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *args, **kwargs):
                return None
        with urllib.request.build_opener(NoRedirect).open(req, timeout=5) as response:
            return 200 <= response.status < 300
    except Exception:
        return False
