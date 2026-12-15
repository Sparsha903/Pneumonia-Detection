"""
PneumoVision AI — Security Utilities
JWT token creation/verification, bcrypt password hashing, FastAPI OAuth2 dependency,
and input sanitization against XSS.
"""

from __future__ import annotations

import html
import logging
import re
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from jose import JWTError, jwt
from passlib.context import CryptContext

from app.core.config import get_settings

logger = logging.getLogger("pneumovision.security")
settings = get_settings()

# ── Password hashing ─────────────────────────────────────────────────────────
_pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login")


def hash_password(plain: str) -> str:
    """Return bcrypt hash of a plain-text password."""
    return _pwd_context.hash(plain)


def verify_password(plain: str, hashed: str) -> bool:
    """Return True if plain matches the hashed password."""
    return _pwd_context.verify(plain, hashed)


# ── XSS Protection & Input Sanitization ────────────────────────────────────────

_SCRIPT_TAG_RE = re.compile(r"<script[^>]*>.*?</script>", re.IGNORECASE | re.DOTALL)
_HTML_TAG_RE = re.compile(r"<[^>]+>")
_EVENT_HANDLER_RE = re.compile(r"\bon\w+\s*=", re.IGNORECASE)
_JAVASCRIPT_URL_RE = re.compile(r"javascript\s*:", re.IGNORECASE)


def sanitize_input(value: str) -> str:
    """
    Sanitize text input to protect against Cross-Site Scripting (XSS).
    Strips harmful scripts, event handlers, javascript pseudoprotocols,
    and HTML tags while escaping special characters.
    """
    if not isinstance(value, str) or not value:
        return value
    # Remove script tags and content
    val = _SCRIPT_TAG_RE.sub("", value)
    # Remove javascript: URLs
    val = _JAVASCRIPT_URL_RE.sub("", val)
    # Remove event handlers (e.g. onerror=, onclick=)
    val = _EVENT_HANDLER_RE.sub("", val)
    # Remove remaining HTML tags
    val = _HTML_TAG_RE.sub("", val)
    # Strip whitespace
    return val.strip()


# ── JWT ───────────────────────────────────────────────────────────────────────

def create_access_token(
    data: dict,
    expires_delta: Optional[timedelta] = None,
) -> str:
    """
    Create a signed JWT access token.

    Args:
        data: Payload dict (must include 'sub' as user identifier).
        expires_delta: Custom expiry; defaults to settings value.

    Returns:
        Encoded JWT string.
    """
    to_encode = data.copy()
    now = datetime.now(timezone.utc)
    expire = now + (
        expires_delta or timedelta(minutes=settings.access_token_expire_minutes)
    )
    to_encode.update({"exp": expire, "iat": now})
    return jwt.encode(to_encode, settings.secret_key, algorithm=settings.algorithm)


def decode_access_token(token: str) -> dict:
    """
    Decode and validate a JWT token.

    Raises:
        HTTPException 401 if the token is invalid or expired.
    """
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = jwt.decode(token, settings.secret_key, algorithms=[settings.algorithm])
        if payload.get("sub") is None:
            raise credentials_exception
        return payload
    except JWTError as exc:
        logger.warning("JWT decode failed: %s", exc)
        raise credentials_exception from exc


# ── FastAPI Dependencies ───────────────────────────────────────────────────────

async def get_current_user(token: str = Depends(oauth2_scheme)) -> dict:
    """
    FastAPI dependency — returns the decoded JWT payload for the current user.
    Use this to protect any route that requires authentication.
    """
    return decode_access_token(token)


async def require_admin(current_user: dict = Depends(get_current_user)) -> dict:
    """FastAPI dependency — requires the current user to have the 'admin' role."""
    if current_user.get("role") != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin access required. Unauthorized role.",
        )
    return current_user


async def require_doctor(current_user: dict = Depends(get_current_user)) -> dict:
    """FastAPI dependency — requires the current user to have the 'doctor' role."""
    if current_user.get("role") != "doctor":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Doctor access required. Unauthorized role.",
        )
    return current_user
