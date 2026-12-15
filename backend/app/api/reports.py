"""
PneumoVision AI — Reports API
POST /report/generate/{prediction_id}  — Generate a PDF report for a prediction
GET  /report/download/{report_id}      — Download a generated PDF report with ownership validation
GET  /report/list                      — List all reports
"""

from __future__ import annotations

import logging
from pathlib import Path

from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import FileResponse

from app.core.config import get_settings
from app.core.security import get_current_user
from app.database.connection import get_db
from app.database.models import AuditLogDocument, ReportDocument
from app.services.pdf_report import generate_pdf_report

logger = logging.getLogger("pneumovision.api.reports")
router = APIRouter(prefix="/report", tags=["Reports"])
settings = get_settings()


@router.post("/generate/{prediction_id}", response_model=dict)
async def generate_report(
    prediction_id: str,
    current_user: dict = Depends(get_current_user),
    db=Depends(get_db),
):
    """
    Generate a professional hospital PDF report for a prediction.
    Security: Doctors may only generate reports for their assigned cases.
    """
    try:
        oid = ObjectId(prediction_id)
    except Exception:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid prediction ID format.")

    prediction = await db["predictions"].find_one({"_id": oid})
    if not prediction:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Prediction record not found.")

    if current_user.get("role") != "admin" and prediction.get("doctor_id") != current_user["sub"]:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied. You may only generate reports for your assigned patients.",
        )

    patient = await db["patients"].find_one({"patient_id": prediction["patient_id"]})
    if not patient:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Patient profile not found.")

    # Generate PDF
    prediction["_id"] = str(prediction["_id"])
    patient["_id"] = str(patient["_id"])

    pdf_path = generate_pdf_report(patient=patient, prediction_data=prediction)

    # Save report record
    report_doc = ReportDocument.create(
        prediction_id=prediction_id,
        patient_id=prediction["patient_id"],
        doctor_id=current_user["sub"],
        pdf_path=pdf_path,
    )
    await db["reports"].insert_one(report_doc)

    # Mark prediction
    await db["predictions"].update_one(
        {"_id": oid}, {"$set": {"report_generated": True}}
    )

    # Audit log
    await db[AuditLogDocument.collection].insert_one(
        AuditLogDocument.create(
            user_id=current_user["sub"],
            action="GENERATE_REPORT",
            resource="report",
            resource_id=str(report_doc["_id"]),
        )
    )

    logger.info("Report created: %s for patient %s", report_doc["_id"], prediction["patient_id"])
    return {
        "report_id": str(report_doc["_id"]),
        "pdf_path": pdf_path,
        "download_url": f"/report/download/{report_doc['_id']}",
        "patient_id": prediction["patient_id"],
    }


@router.get("/download/{report_id}")
async def download_report(
    report_id: str,
    current_user: dict = Depends(get_current_user),
    db=Depends(get_db),
):
    """
    Stream the PDF report file for download.
    Security: Access control validation and anti-path-traversal verification.
    """
    try:
        oid = ObjectId(report_id)
    except Exception:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid report ID format.")

    report = await db["reports"].find_one({"_id": oid})
    if not report:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Report record not found.")

    if current_user.get("role") != "admin" and report.get("doctor_id") != current_user["sub"]:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied. You do not have permission to download this report.",
        )

    # Path traversal protection
    allowed_dir = Path(settings.report_dir).resolve()
    pdf_file = Path(report["pdf_path"]).resolve()

    if not str(pdf_file).startswith(str(allowed_dir)) or not pdf_file.exists():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Report file not found or inaccessible.")

    return FileResponse(
        path=str(pdf_file),
        media_type="application/pdf",
        filename=pdf_file.name,
        headers={
            "Content-Disposition": f'attachment; filename="{pdf_file.name}"',
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get("/list", response_model=list)
async def list_reports(
    limit: int = Query(default=50, ge=1, le=100),
    current_user: dict = Depends(get_current_user),
    db=Depends(get_db),
):
    """List recent reports (Doctors: own reports, Admin: all)."""
    query = {} if current_user.get("role") == "admin" else {"doctor_id": current_user["sub"]}
    cursor = db["reports"].find(query).sort("created_at", -1).limit(limit)
    docs = await cursor.to_list(length=limit)
    for d in docs:
        d["_id"] = str(d["_id"])
        if "created_at" in d:
            d["created_at"] = d["created_at"].isoformat()
    return docs
