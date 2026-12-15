"""
PneumoVision AI — Prediction API
POST /predict  — Upload chest X-ray, validate, run AI pipeline, save result
GET  /predict/history  — List prediction records with ownership filtering
GET  /predict/{id}     — Retrieve individual prediction details
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone

from bson import ObjectId
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status

from app.ai.predict import run_prediction_pipeline
from app.ai.utils import build_heatmap_url, build_image_url
from app.core.config import get_settings
from app.core.security import get_current_user, sanitize_input
from app.database.connection import get_db
from app.database.models import AuditLogDocument, PredictionDocument
from app.schemas.schemas import PredictionResponse

logger = logging.getLogger("pneumovision.api.predict")
router = APIRouter(prefix="/predict", tags=["AI Prediction"])
settings = get_settings()

ALLOWED_CONTENT_TYPES = {"image/jpeg", "image/jpg", "image/png", "image/webp"}
MAGIC_HEADERS = [
    b"\xff\xd8\xff",       # JPEG
    b"\x89PNG\r\n\x1a\n",  # PNG
    b"RIFF",               # WebP (starts with RIFF....WEBP)
]


def _validate_image_file(file: UploadFile, header_bytes: bytes) -> None:
    """Verify MIME type and binary magic bytes to prevent arbitrary file upload."""
    if file.content_type not in ALLOWED_CONTENT_TYPES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid file type '{file.content_type}'. Supported formats: JPEG, PNG, WebP.",
        )
    # Magic bytes check
    is_valid_magic = any(header_bytes.startswith(magic) for magic in MAGIC_HEADERS)
    if not is_valid_magic:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="File content does not match a valid medical image format (corrupt or spoofed file).",
        )


@router.post("", response_model=PredictionResponse, status_code=status.HTTP_200_OK)
async def predict(
    file: UploadFile = File(..., description="Chest X-Ray image (JPEG/PNG/WebP)"),
    patient_id: str = Form(..., description="Patient ID (e.g. PAT0001)"),
    doctor_notes: str = Form(default="", description="Optional doctor notes"),
    current_user: dict = Depends(get_current_user),
    db=Depends(get_db),
):
    """
    Run AI pneumonia inference with Grad-CAM localization on an uploaded chest X-ray.
    Security: Doctors may only run inferences on their assigned patients.
    """
    clean_patient_id = sanitize_input(patient_id).strip()
    clean_notes = sanitize_input(doctor_notes).strip()

    # Verify patient existence and ownership
    patient = await db["patients"].find_one({"patient_id": clean_patient_id})
    if not patient:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Patient '{clean_patient_id}' not found in the directory.",
        )

    if current_user.get("role") != "admin" and patient.get("doctor_id") != current_user["sub"]:
        logger.warning(
            "Unauthorized inference attempt on patient %s by user %s",
            clean_patient_id, current_user.get("username")
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied. You may only run diagnostic AI on patients assigned to you.",
        )

    # Read and inspect file bytes
    image_bytes = await file.read()
    if not image_bytes:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Uploaded file is empty.")

    if len(image_bytes) > settings.max_upload_size_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"File exceeds maximum allowed upload size of {settings.max_upload_size_mb} MB.",
        )

    _validate_image_file(file, image_bytes[:16])

    # ── Execute AI inference pipeline ─────────────────────────────────────────
    try:
        result = await run_prediction_pipeline(
            image_bytes=image_bytes,
            patient_id=clean_patient_id,
        )
    except ValueError as exc:
        logger.error("Preprocessing error on patient %s: %s", clean_patient_id, exc)
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=f"Image processing error: {exc}") from exc
    except Exception as exc:
        logger.exception("AI prediction pipeline failure: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="AI inference engine failed. Please try again or notify IT support.",
        ) from exc

    # ── Store prediction record ───────────────────────────────────────────────
    pred_doc = PredictionDocument.create(
        patient_id=clean_patient_id,
        prediction=result["prediction"],
        confidence=result["confidence"],
        severity=result["severity"],
        recommendations=result["recommendations"],
        heatmap_path=result["heatmap_path"],
        image_path=result["image_path"],
        inference_time=result["inference_time"],
        model_version=result["model_version"],
        doctor_id=current_user["sub"],
        doctor_notes=clean_notes,
    )
    await db["predictions"].insert_one(pred_doc)

    # Audit Trail
    await db[AuditLogDocument.collection].insert_one(
        AuditLogDocument.create(
            user_id=current_user["sub"],
            action="PREDICT",
            resource="prediction",
            resource_id=str(pred_doc["_id"]),
            details={"patient_id": clean_patient_id, "result": result["prediction"]},
        )
    )

    logger.info(
        "Prediction recorded: %s → %s (%.2f%%) | ID: %s",
        clean_patient_id, result["prediction"], result["confidence"] * 100, pred_doc["_id"]
    )

    return PredictionResponse(
        patient_id=clean_patient_id,
        prediction=result["prediction"],
        confidence=round(result["confidence"] * 100, 2),
        severity=result["severity"],
        heatmap=build_heatmap_url(result["heatmap_path"]),
        recommendation=result["recommendations"],
        model=result["model_version"],
        inference_time=result["inference_time"],
        prediction_id=str(pred_doc["_id"]),
        created_at=datetime.now(timezone.utc).isoformat(),
    )


@router.get("/history", response_model=list)
async def prediction_history(
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=50, ge=1, le=100),
    current_user: dict = Depends(get_current_user),
    db=Depends(get_db),
):
    """Return paginated predictions (Doctors: own predictions, Admin: all)."""
    query = {} if current_user.get("role") == "admin" else {"doctor_id": current_user["sub"]}
    skip = (page - 1) * limit
    cursor = db["predictions"].find(query).sort("created_at", -1).skip(skip).limit(limit)
    docs = await cursor.to_list(length=limit)
    for d in docs:
        d["_id"] = str(d["_id"])
        if "created_at" in d:
            d["created_at"] = d["created_at"].isoformat()
        d["heatmap_url"] = build_heatmap_url(d.get("heatmap_path", ""))
        d["image_url"] = build_image_url(d.get("image_path", ""))
    return docs


@router.get("/{prediction_id}", response_model=dict)
async def get_prediction(
    prediction_id: str,
    current_user: dict = Depends(get_current_user),
    db=Depends(get_db),
):
    """Retrieve single prediction document with ownership verification."""
    try:
        oid = ObjectId(prediction_id)
    except Exception:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid prediction ID format.")

    doc = await db["predictions"].find_one({"_id": oid})
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Prediction record not found.")

    if current_user.get("role") != "admin" and doc.get("doctor_id") != current_user["sub"]:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied. You do not have permission to view this prediction.",
        )

    doc["_id"] = str(doc["_id"])
    if "created_at" in doc:
        doc["created_at"] = doc["created_at"].isoformat()
    doc["heatmap_url"] = build_heatmap_url(doc.get("heatmap_path", ""))
    doc["image_url"] = build_image_url(doc.get("image_path", ""))
    return doc
