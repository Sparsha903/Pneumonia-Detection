"""
PneumoVision AI — Admin Management API
Restricted exclusively to hospital administrators.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone

from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException, status

from app.core.security import hash_password, require_admin, sanitize_input
from app.database.connection import get_db
from app.database.models import AuditLogDocument, UserDocument
from app.schemas.schemas import OKResponse, RegisterRequest, UserOut

logger = logging.getLogger("pneumovision.api.admin")
router = APIRouter(prefix="/admin", tags=["Admin Management"])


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


@router.post("/doctors", response_model=UserOut, status_code=status.HTTP_201_CREATED)
async def add_doctor(
    payload: RegisterRequest,
    current_admin: dict = Depends(require_admin),
    db=Depends(get_db),
):
    """Admin-only: register a new physician into the hospital directory."""
    clean_username = sanitize_input(payload.username).strip()
    clean_name = sanitize_input(payload.full_name).strip()
    clean_department = sanitize_input(payload.department).strip() or "Radiology"
    clean_phone = sanitize_input(payload.phone).strip()

    if await db["users"].find_one({"email": str(payload.email)}):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email is already registered.")
    if await db["users"].find_one({"username": clean_username}):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Username is already in use.")

    doc = UserDocument.create(
        username=clean_username,
        email=str(payload.email),
        hashed_password=hash_password(payload.password),
        full_name=clean_name,
        role="doctor",
        department=clean_department,
        phone=clean_phone,
    )
    await db["users"].insert_one(doc)

    await db[AuditLogDocument.collection].insert_one(
        AuditLogDocument.create(
            user_id=current_admin["sub"],
            action="ADD_DOCTOR",
            resource="users",
            resource_id=str(doc["_id"]),
            details={"doctor_username": clean_username},
        )
    )

    logger.info("Admin %s created physician account: %s", current_admin.get("username"), clean_username)
    return _serialize_user(doc)


@router.get("/doctors", response_model=list[UserOut])
async def list_doctors(
    current_admin: dict = Depends(require_admin),
    db=Depends(get_db),
):
    """Admin-only: view all physician accounts."""
    cursor = db["users"].find({"role": "doctor"}).sort("created_at", -1)
    doctors = await cursor.to_list(length=200)
    return [_serialize_user(d) for d in doctors]


@router.delete("/doctors/{user_id}", response_model=OKResponse)
async def deactivate_doctor(
    user_id: str,
    current_admin: dict = Depends(require_admin),
    db=Depends(get_db),
):
    """Admin-only: revoke physician access (deactivate account)."""
    try:
        oid = ObjectId(user_id)
    except Exception:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid doctor ID format.")

    result = await db["users"].update_one(
        {"_id": oid, "role": "doctor"},
        {"$set": {"is_active": False, "updated_at": datetime.now(timezone.utc)}}
    )
    if result.matched_count == 0:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Physician account not found.")

    await db[AuditLogDocument.collection].insert_one(
        AuditLogDocument.create(
            user_id=current_admin["sub"],
            action="DEACTIVATE_DOCTOR",
            resource="users",
            resource_id=user_id,
        )
    )
    logger.info("Admin %s deactivated physician: %s", current_admin.get("username"), user_id)
    return OKResponse(message="Physician account deactivated successfully.")


@router.put("/doctors/{user_id}/reactivate", response_model=OKResponse)
async def reactivate_doctor(
    user_id: str,
    current_admin: dict = Depends(require_admin),
    db=Depends(get_db),
):
    """Admin-only: restore physician access (reactivate account)."""
    try:
        oid = ObjectId(user_id)
    except Exception:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid doctor ID format.")

    result = await db["users"].update_one(
        {"_id": oid, "role": "doctor"},
        {"$set": {"is_active": True, "updated_at": datetime.now(timezone.utc)}}
    )
    if result.matched_count == 0:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Physician account not found.")

    logger.info("Admin %s reactivated physician: %s", current_admin.get("username"), user_id)
    return OKResponse(message="Physician account reactivated successfully.")


@router.get("/stats")
async def admin_stats(
    current_admin: dict = Depends(require_admin),
    db=Depends(get_db),
):
    """Admin-only: system-wide clinical and operational statistics."""
    total_doctors = await db["users"].count_documents({"role": "doctor"})
    active_doctors = await db["users"].count_documents({"role": "doctor", "is_active": True})
    total_patients = await db["patients"].count_documents({})
    total_predictions = await db["predictions"].count_documents({})
    pneumonia_cases = await db["predictions"].count_documents({"prediction": "PNEUMONIA"})
    normal_cases = await db["predictions"].count_documents({"prediction": "NORMAL"})

    return {
        "total_doctors": total_doctors,
        "active_doctors": active_doctors,
        "inactive_doctors": total_doctors - active_doctors,
        "total_patients": total_patients,
        "total_predictions": total_predictions,
        "pneumonia_cases": pneumonia_cases,
        "normal_cases": normal_cases,
    }
