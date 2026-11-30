import base64
import hashlib
import hmac
import json
import secrets
from datetime import datetime, timedelta, timezone
from fastapi import Depends, HTTPException, Security, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models.orderflow import User

bearer_scheme = HTTPBearer(auto_error=False)


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 120_000)
    return f"{salt}${digest.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        salt, hex_digest = stored_hash.split("$", 1)
    except ValueError:
        return False
    computed = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 120_000).hex()
    return hmac.compare_digest(computed, hex_digest)


def generate_api_key() -> str:
    return f"of_live_{secrets.token_urlsafe(24)}"


def create_signed_token(user_id: int, role: str, ttl_hours: int = 24) -> str:
    exp = int((datetime.now(timezone.utc) + timedelta(hours=ttl_hours)).timestamp())
    payload = {"sub": user_id, "role": role, "exp": exp}
    payload_b64 = base64.urlsafe_b64encode(json.dumps(payload, separators=(",", ":")).encode("utf-8")).decode("utf-8")
    sig = hmac.new(settings.secret_key.encode("utf-8"), payload_b64.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{payload_b64}.{sig}"


def decode_signed_token(token: str) -> dict:
    try:
        payload_b64, sig = token.split(".", 1)
        expected_sig = hmac.new(
            settings.secret_key.encode("utf-8"), payload_b64.encode("utf-8"), hashlib.sha256
        ).hexdigest()
        if not hmac.compare_digest(sig, expected_sig):
            raise ValueError("Invalid token signature.")
        padded = payload_b64 + "=" * (-len(payload_b64) % 4)
        data = json.loads(base64.urlsafe_b64decode(padded.encode("utf-8")).decode("utf-8"))
        if int(data.get("exp", 0)) < int(datetime.now(timezone.utc).timestamp()):
            raise ValueError("Token expired.")
        return data
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Invalid or expired authentication token: {exc}",
        )


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Security(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    if not credentials or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing Authorization Bearer token or API key.",
        )

    raw_token = credentials.credentials.strip()
    user: User | None = None

    if raw_token.startswith("of_live_"):
        user = db.scalar(select(User).where(User.api_key == raw_token))
    else:
        claims = decode_signed_token(raw_token)
        user_id = claims.get("sub")
        if user_id is not None:
            user = db.get(User, int(user_id))

    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials.")
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="User account is inactive.")
    return user


def compute_webhook_signature(raw_body: bytes, secret: str | None = None) -> str:
    key = (secret or settings.webhook_secret).encode("utf-8")
    return hmac.new(key, raw_body, hashlib.sha256).hexdigest()


def verify_webhook_signature(raw_body: bytes, signature_header: str | None, secret: str | None = None) -> bool:
    if not signature_header:
        return False
    clean_sig = signature_header.removeprefix("sha256=").strip()
    expected = compute_webhook_signature(raw_body, secret)
    return hmac.compare_digest(clean_sig, expected)
