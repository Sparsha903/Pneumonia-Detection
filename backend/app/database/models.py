"""
PneumoVision AI — Database Document Models (Typed Dicts / dataclasses)
These define the shape of documents stored in MongoDB collections.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Optional

from bson import ObjectId


def utcnow() -> datetime:
    """Return timezone-aware current UTC datetime."""
    return datetime.now(timezone.utc)


# ── User ──────────────────────────────────────────────────────────────────────

class UserDocument:
    """Represents a document in the `users` collection."""
    collection = "users"

    @staticmethod
    def create(
        username: str,
        email: str,
        hashed_password: str,
        full_name: str,
        role: str = "doctor",
        department: str = "",
        phone: str = "",
    ) -> dict[str, Any]:
        return {
            "_id": ObjectId(),
            "username": username,
            "email": email,
            "hashed_password": hashed_password,
            "full_name": full_name,
            "role": role,              # "doctor" | "admin"
            "department": department,
            "phone": phone,
            "is_active": True,
            "created_at": utcnow(),
            "updated_at": utcnow(),
            "last_login": None,
        }


# ── Patient ───────────────────────────────────────────────────────────────────

class PatientDocument:
    """Represents a document in the `patients` collection."""
    collection = "patients"

    @staticmethod
    def create(
        patient_id: str,
        full_name: str,
        age: int,
        gender: str,
        phone: str,
        email: str,
        doctor_id: str,
        doctor_name: str,
        symptoms: list[str],
        address: str = "",
        medical_history: str = "",
    ) -> dict[str, Any]:
        return {
            "_id": ObjectId(),
            "patient_id": patient_id,
            "full_name": full_name,
            "age": age,
            "gender": gender,          # "Male" | "Female" | "Other"
            "phone": phone,
            "email": email,
            "address": address,
            "medical_history": medical_history,
            "symptoms": symptoms,
            "doctor_id": doctor_id,
            "doctor_name": doctor_name,
            "created_at": utcnow(),
            "updated_at": utcnow(),
        }


# ── Prediction ────────────────────────────────────────────────────────────────

class PredictionDocument:
    """Represents a document in the `predictions` collection."""
    collection = "predictions"

    @staticmethod
    def create(
        patient_id: str,
        prediction: str,
        confidence: float,
        severity: str,
        recommendations: list[str],
        heatmap_path: str,
        image_path: str,
        inference_time: str,
        model_version: str,
        doctor_id: str,
        doctor_notes: str = "",
    ) -> dict[str, Any]:
        return {
            "_id": ObjectId(),
            "patient_id": patient_id,
            "prediction": prediction,          # "NORMAL" | "PNEUMONIA"
            "confidence": round(confidence, 4),
            "severity": severity,              # "Low" | "Medium" | "High" | "N/A"
            "recommendations": recommendations,
            "heatmap_path": heatmap_path,
            "image_path": image_path,
            "inference_time": inference_time,
            "model_version": model_version,
            "doctor_id": doctor_id,
            "doctor_notes": doctor_notes,
            "report_generated": False,
            "created_at": utcnow(),
        }


# ── Report ────────────────────────────────────────────────────────────────────

class ReportDocument:
    """Represents a document in the `reports` collection."""
    collection = "reports"

    @staticmethod
    def create(
        prediction_id: str,
        patient_id: str,
        doctor_id: str,
        pdf_path: str,
    ) -> dict[str, Any]:
        return {
            "_id": ObjectId(),
            "prediction_id": prediction_id,
            "patient_id": patient_id,
            "doctor_id": doctor_id,
            "pdf_path": pdf_path,
            "created_at": utcnow(),
        }


# ── Audit Log ─────────────────────────────────────────────────────────────────

class AuditLogDocument:
    """Represents a document in the `audit_logs` collection."""
    collection = "audit_logs"

    @staticmethod
    def create(
        user_id: str,
        action: str,
        resource: str,
        resource_id: str,
        ip_address: str = "",
        details: Optional[dict] = None,
    ) -> dict[str, Any]:
        return {
            "_id": ObjectId(),
            "user_id": user_id,
            "action": action,          # "CREATE" | "UPDATE" | "DELETE" | "VIEW" | "PREDICT" | "LOGIN"
            "resource": resource,      # "patient" | "prediction" | "report" | "auth" | "users"
            "resource_id": resource_id,
            "ip_address": ip_address,
            "details": details or {},
            "timestamp": utcnow(),
        }
