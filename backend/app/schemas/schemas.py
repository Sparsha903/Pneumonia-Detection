"""
PneumoVision AI — Pydantic Schemas
All request/response models for API validation and serialization.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, List, Optional

from pydantic import BaseModel, EmailStr, Field, field_validator


# ── Helpers ───────────────────────────────────────────────────────────────────

class OKResponse(BaseModel):
    message: str
    data: Optional[Any] = None


# ── Auth ──────────────────────────────────────────────────────────────────────

class LoginRequest(BaseModel):
    username: str = Field(..., min_length=3, max_length=50)
    password: str = Field(..., min_length=6)


class RegisterRequest(BaseModel):
    username: str = Field(..., min_length=3, max_length=50)
    email: EmailStr
    password: str = Field(..., min_length=6)
    full_name: str = Field(..., min_length=2, max_length=100)
    role: str = Field(default="doctor", pattern="^(doctor|admin)$")
    department: str = Field(default="", max_length=100)
    phone: str = Field(default="", max_length=20)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: "UserOut"


class UserOut(BaseModel):
    id: str
    username: str
    email: str
    full_name: str
    role: str
    department: str
    phone: str
    is_active: bool
    created_at: datetime


# ── Patient ───────────────────────────────────────────────────────────────────

class PatientCreate(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=100)
    age: int = Field(..., ge=0, le=150)
    gender: str = Field(..., pattern="^(Male|Female|Other)$")
    phone: str = Field(..., min_length=7, max_length=20)
    email: EmailStr
    address: str = Field(default="", max_length=300)
    medical_history: str = Field(default="", max_length=2000)
    symptoms: List[str] = Field(default_factory=list)


class PatientUpdate(BaseModel):
    full_name: Optional[str] = Field(None, min_length=2, max_length=100)
    age: Optional[int] = Field(None, ge=0, le=150)
    gender: Optional[str] = Field(None, pattern="^(Male|Female|Other)$")
    phone: Optional[str] = Field(None, max_length=20)
    email: Optional[EmailStr] = None
    address: Optional[str] = Field(None, max_length=300)
    medical_history: Optional[str] = Field(None, max_length=2000)
    symptoms: Optional[List[str]] = None


class PatientOut(BaseModel):
    id: str
    patient_id: str
    full_name: str
    age: int
    gender: str
    phone: str
    email: str
    address: str
    medical_history: str
    symptoms: List[str]
    doctor_id: str
    doctor_name: str
    created_at: datetime
    updated_at: datetime


class PatientListResponse(BaseModel):
    total: int
    page: int
    limit: int
    patients: List[PatientOut]


# ── Prediction ────────────────────────────────────────────────────────────────

class PredictionOut(BaseModel):
    id: str
    patient_id: str
    prediction: str                   # "NORMAL" | "PNEUMONIA"
    confidence: float
    confidence_pct: str               # "97.83%"
    severity: str                     # "Low" | "Medium" | "High" | "N/A"
    recommendations: List[str]
    heatmap_url: str
    image_url: str
    inference_time: str
    model_version: str
    doctor_notes: str
    created_at: datetime


class PredictionResponse(BaseModel):
    """Matches the JSON structure defined in the project brief."""
    model_config = {"protected_namespaces": ()}

    patient_id: str
    prediction: str
    confidence: float
    severity: str
    heatmap: str
    recommendation: List[str]
    model: str
    inference_time: str
    prediction_id: str
    created_at: str


# ── Dashboard ─────────────────────────────────────────────────────────────────

class DashboardStats(BaseModel):
    total_patients: int
    today_patients: int
    positive_cases: int
    negative_cases: int
    pending_reports: int
    average_confidence: float
    weekly_cases: List[dict]
    monthly_cases: List[dict]
    recent_predictions: List[dict]
    model_metrics: dict


# ── Report ────────────────────────────────────────────────────────────────────

class ReportOut(BaseModel):
    id: str
    prediction_id: str
    patient_id: str
    doctor_id: str
    pdf_path: str
    created_at: datetime
