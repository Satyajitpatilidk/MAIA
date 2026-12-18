# --- app/core/security.py: password hashing and login tokens (module: core) ---
"""Passwords are hashed with scrypt from Python's standard library (no compiled
extra packages needed on Windows). Login tokens are signed JWTs (PyJWT)."""
import base64
import hashlib
import hmac
import os
import uuid
from datetime import datetime, timedelta, timezone

import jwt

from app.core.config import get_settings

# SECURITY: scrypt cost settings (memory use is about 128 * N * r bytes = 16 MB)
_N, _R, _P = 2**14, 8, 5


def hash_password(password: str) -> str:
    """Hash a password with a random salt; returns a self-describing string."""
    # SECURITY: a fresh random salt per password
    salt = os.urandom(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=_N, r=_R, p=_P, dklen=32)
    b64 = lambda raw: base64.b64encode(raw).decode()
    return f"scrypt${_N}${_R}${_P}${b64(salt)}${b64(digest)}"


def verify_password(password: str, stored: str) -> bool:
    """Check a password against a stored hash in constant time."""
    try:
        scheme, n, r, p, salt_b64, digest_b64 = stored.split("$")
        if scheme != "scrypt":
            return False
        salt = base64.b64decode(salt_b64)
        expected = base64.b64decode(digest_b64)
        actual = hashlib.scrypt(
            password.encode(), salt=salt, n=int(n), r=int(r), p=int(p), dklen=len(expected)
        )
    except (ValueError, TypeError):
        return False
    # SECURITY: constant-time comparison avoids timing leaks
    return hmac.compare_digest(actual, expected)


def password_session_tag(password_hash: str, signing_key: str) -> str:
    """Bind a session to the current password without exposing its stored hash."""
    return hmac.new(
        signing_key.encode(), b"misa-password-session:" + password_hash.encode(), hashlib.sha256
    ).hexdigest()


def create_access_token(user_id: uuid.UUID, password_hash: str, session_id: uuid.UUID) -> str:
    settings = get_settings()
    now = datetime.now(timezone.utc)
    return jwt.encode(
        {
            "sub": str(user_id),
            "sid": str(session_id),
            "iat": now,
            "exp": now + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES),
            "password_session": password_session_tag(password_hash, settings.JWT_SECRET_KEY),
        },
        settings.JWT_SECRET_KEY,
        algorithm=settings.JWT_ALGORITHM,
    )


def decode_access_token(token: str) -> tuple[uuid.UUID, str, uuid.UUID] | None:
    settings = get_settings()
    try:
        data = jwt.decode(
            token,
            settings.JWT_SECRET_KEY,
            algorithms=[settings.JWT_ALGORITHM],
            options={"require": ["sub", "exp", "password_session"]},
        )
        tag = data["password_session"]
        if not isinstance(tag, str) or not tag.isascii() or len(tag) != 64:
            return None
        return uuid.UUID(data["sub"]), tag, uuid.UUID(data["sid"])
    except (jwt.PyJWTError, KeyError, ValueError, TypeError, AttributeError):
        return None
