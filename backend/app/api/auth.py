"""
PneumoVision AI — Authentication API
POST /auth/login  — Login and receive a JWT access token
GET  /auth/me     — Get current user profile
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone

from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm

from app.core.security import (
    create_access_token,
    get_current_user,
    sanitize_input,
    verify_password,
)
from app.database.connection import get_db
from app.database.models import AuditLogDocument
from app.schemas.schemas import TokenResponse, UserOut

logger = logging.getLogger("pneumovision.api.auth")
router = APIRouter(prefix="/auth", tags=["Authentication"])


def _serialize_user(doc: dict) -> UserOut:
    return UserOut(
        id=str(doc["_id"]),
        username=doc["username"],
        email=doc["email"],
        full_name=doc["full_name"],
        role=doc["role"],
        department=doc.get("department", ""),
        phone=doc.get("phone", ""),
        is_active=doc.get("is_active", True),
        created_at=doc.get("created_at", datetime.now(timezone.utc)),
    )


@router.post("/login", response_model=TokenResponse)
async def login(form_data: OAuth2PasswordRequestForm = Depends(), db=Depends(get_db)):
    """
    Authenticate with username + password and receive a JWT access token.
    Sanitizes input and checks account status.
    """
    clean_username = sanitize_input(form_data.username).strip()
    if not clean_username or not form_data.password:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Username and password are required.",
        )

    # Support login with either username or email (case-insensitive)
    user = await db["users"].find_one({
        "$or": [
            {"username": clean_username},
            {"username": clean_username.lower()},
            {"email": clean_username.lower()},
        ]
    })
    if not user or not verify_password(form_data.password, user["hashed_password"]):
        logger.warning("Failed login attempt for username: %s", clean_username)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if not user.get("is_active", True):
        logger.warning("Deactivated user attempted login: %s", clean_username)
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is deactivated. Please contact your hospital administrator.",
        )

    token_data = {
        "sub": str(user["_id"]),
        "username": user["username"],
        "role": user["role"],
        "full_name": user["full_name"],
    }
    token = create_access_token(data=token_data)

    # Update last login
    await db["users"].update_one(
        {"_id": user["_id"]},
        {"$set": {"last_login": datetime.now(timezone.utc)}},
    )

    # Audit log
    await db[AuditLogDocument.collection].insert_one(
        AuditLogDocument.create(
            user_id=str(user["_id"]),
            action="LOGIN",
            resource="auth",
            resource_id=str(user["_id"]),
        )
    )

    logger.info("User authenticated: %s (role: %s)", user["username"], user["role"])
    return TokenResponse(access_token=token, user=_serialize_user(user))


@router.get("/me", response_model=UserOut)
async def get_me(current_user: dict = Depends(get_current_user), db=Depends(get_db)):
    """Return profile of the authenticated user."""
    try:
        oid = ObjectId(current_user["sub"])
    except Exception:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid identity token.")

    user = await db["users"].find_one({"_id": oid})
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User account not found.")
    return _serialize_user(user)
