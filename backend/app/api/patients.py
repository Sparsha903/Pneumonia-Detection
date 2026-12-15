"""
PneumoVision AI — Patient Management API
Role-based access control: Doctors can only access and modify their own patients;
Administrators maintain comprehensive directory access.
Form inputs are thoroughly sanitized against Cross-Site Scripting (XSS).
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.core.security import get_current_user, sanitize_input
from app.database.connection import get_db
from app.database.models import AuditLogDocument, PatientDocument
from app.schemas.schemas import (
    OKResponse,
    PatientCreate,
    PatientListResponse,
    PatientOut,
    PatientUpdate,
)

logger = logging.getLogger("pneumovision.api.patients")
router = APIRouter(prefix="/patient", tags=["Patient Management"])

_PAT_COUNTER_KEY = "patient_id_counter"


async def _next_patient_id(db) -> str:
    """Generate a sequential patient ID: PAT0001, PAT0002, …"""
    result = await db["counters"].find_one_and_update(
        {"_id": _PAT_COUNTER_KEY},
        {"$inc": {"seq": 1}},
        upsert=True,
        return_document=True,
    )
    seq = result["seq"]
    return f"PAT{seq:04d}"


def _sanitize_patient_payload(data: dict) -> dict:
    """Sanitize all text fields in patient data against XSS."""
    string_keys = ["full_name", "phone", "email", "address", "medical_history"]
    for k in string_keys:
        if k in data and isinstance(data[k], str):
            data[k] = sanitize_input(data[k])
    if "symptoms" in data and isinstance(data["symptoms"], list):
        data["symptoms"] = [sanitize_input(s) for s in data["symptoms"] if isinstance(s, str)]
    return data


def _serialize(doc: dict) -> PatientOut:
    return PatientOut(
        id=str(doc["_id"]),
        patient_id=doc["patient_id"],
        full_name=doc["full_name"],
        age=doc["age"],
        gender=doc["gender"],
        phone=doc["phone"],
        email=doc["email"],
        address=doc.get("address", ""),
        medical_history=doc.get("medical_history", ""),
        symptoms=doc.get("symptoms", []),
        doctor_id=doc["doctor_id"],
        doctor_name=doc["doctor_name"],
        created_at=doc["created_at"],
        updated_at=doc["updated_at"],
    )


@router.post("/create", response_model=PatientOut, status_code=status.HTTP_201_CREATED)
async def create_patient(
    payload: PatientCreate,
    current_user: dict = Depends(get_current_user),
    db=Depends(get_db),
):
    """Register a new patient record with auto-generated sequential ID."""
    clean_email = sanitize_input(str(payload.email)).strip().lower()

    # Prevent duplicate patient records with identical email
    if await db["patients"].find_one({"email": clean_email}):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A patient with this email address already exists.",
        )

    patient_id = await _next_patient_id(db)
    doc = PatientDocument.create(
        patient_id=patient_id,
        full_name=sanitize_input(payload.full_name).strip(),
        age=payload.age,
        gender=payload.gender,
        phone=sanitize_input(payload.phone).strip(),
        email=clean_email,
        doctor_id=current_user["sub"],
        doctor_name=current_user.get("full_name", current_user.get("username", "")),
        symptoms=[sanitize_input(s).strip() for s in payload.symptoms if s.strip()],
        address=sanitize_input(payload.address).strip(),
        medical_history=sanitize_input(payload.medical_history).strip(),
    )
    await db["patients"].insert_one(doc)

    # Audit Trail
    await db[AuditLogDocument.collection].insert_one(
        AuditLogDocument.create(
            user_id=current_user["sub"],
            action="CREATE",
            resource="patient",
            resource_id=patient_id,
        )
    )
    logger.info("Patient registered: %s by %s", patient_id, current_user.get("username"))
    return _serialize(doc)


@router.put("/update/{patient_id}", response_model=PatientOut)
async def update_patient(
    patient_id: str,
    payload: PatientUpdate,
    current_user: dict = Depends(get_current_user),
    db=Depends(get_db),
):
    """
    Update patient record.
    Security: Doctors may only update patients assigned to them.
    """
    patient = await db["patients"].find_one({"patient_id": patient_id})
    if not patient:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Patient '{patient_id}' not found.")

    # Strict ownership check
    if current_user.get("role") != "admin" and patient.get("doctor_id") != current_user["sub"]:
        logger.warning(
            "Unauthorized update attempt on patient %s by user %s",
            patient_id, current_user.get("username")
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied. You may only modify patient files assigned to your care.",
        )

    updates = payload.model_dump(exclude_none=True)
    if not updates:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No updated fields provided.")

    updates = _sanitize_patient_payload(updates)
    updates["updated_at"] = datetime.now(timezone.utc)

    await db["patients"].update_one({"patient_id": patient_id}, {"$set": updates})
    await db[AuditLogDocument.collection].insert_one(
        AuditLogDocument.create(
            user_id=current_user["sub"],
            action="UPDATE",
            resource="patient",
            resource_id=patient_id,
            details={"fields": list(updates.keys())},
        )
    )
    updated = await db["patients"].find_one({"patient_id": patient_id})
    return _serialize(updated)


@router.delete("/delete/{patient_id}", response_model=OKResponse)
async def delete_patient(
    patient_id: str,
    current_user: dict = Depends(get_current_user),
    db=Depends(get_db),
):
    """
    Delete a patient record.
    Security: Doctors may only delete their own patients; admins can delete any.
    """
    patient = await db["patients"].find_one({"patient_id": patient_id})
    if not patient:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Patient '{patient_id}' not found.")

    # Strict ownership check
    if current_user.get("role") != "admin" and patient.get("doctor_id") != current_user["sub"]:
        logger.warning(
            "Unauthorized delete attempt on patient %s by user %s",
            patient_id, current_user.get("username")
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied. You may only delete patient records assigned to you.",
        )

    await db["patients"].delete_one({"patient_id": patient_id})
    await db[AuditLogDocument.collection].insert_one(
        AuditLogDocument.create(
            user_id=current_user["sub"],
            action="DELETE",
            resource="patient",
            resource_id=patient_id,
        )
    )
    logger.info("Patient deleted: %s by %s", patient_id, current_user.get("username"))
    return OKResponse(message=f"Patient {patient_id} deleted successfully.")


@router.get("/list", response_model=PatientListResponse)
async def list_patients(
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=20, ge=1, le=100),
    search: str = Query(default="", max_length=100),
    current_user: dict = Depends(get_current_user),
    db=Depends(get_db),
):
    """
    Paginated patient directory with regex-escaped search.
    Doctors only see their assigned patients; Admins see all.
    """
    query: dict = {}

    # Role-based access control
    if current_user.get("role") != "admin":
        query["doctor_id"] = current_user["sub"]

    # Sanitize and escape search string to prevent ReDoS
    if search:
        clean_search = sanitize_input(search).strip()
        import re
        escaped_search = re.escape(clean_search)
        query["$or"] = [
            {"full_name": {"$regex": escaped_search, "$options": "i"}},
            {"email": {"$regex": escaped_search, "$options": "i"}},
            {"phone": {"$regex": escaped_search, "$options": "i"}},
            {"patient_id": {"$regex": escaped_search, "$options": "i"}},
        ]

    total = await db["patients"].count_documents(query)
    skip = (page - 1) * limit
    cursor = db["patients"].find(query).sort("created_at", -1).skip(skip).limit(limit)
    docs = await cursor.to_list(length=limit)

    return PatientListResponse(
        total=total,
        page=page,
        limit=limit,
        patients=[_serialize(d) for d in docs],
    )


@router.get("/{patient_id}", response_model=dict)
async def get_patient(
    patient_id: str,
    current_user: dict = Depends(get_current_user),
    db=Depends(get_db),
):
    """
    Retrieve single patient profile and clinical prediction history.
    Security: Doctors may only view their assigned patients.
    """
    patient = await db["patients"].find_one({"patient_id": patient_id})
    if not patient:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Patient '{patient_id}' not found.")

    # Strict ownership check
    if current_user.get("role") != "admin" and patient.get("doctor_id") != current_user["sub"]:
        logger.warning(
            "Unauthorized access attempt to patient %s by user %s",
            patient_id, current_user.get("username")
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied. You do not have permission to view this patient record.",
        )

    # Fetch prediction history
    pred_cursor = db["predictions"].find({"patient_id": patient_id}).sort("created_at", -1)
    predictions = await pred_cursor.to_list(length=50)

    for p in predictions:
        p["_id"] = str(p["_id"])
        if "created_at" in p:
            p["created_at"] = p["created_at"].isoformat()

    serialized = _serialize(patient).model_dump()
    serialized["predictions"] = predictions
    serialized["prediction_count"] = len(predictions)
    return serialized
