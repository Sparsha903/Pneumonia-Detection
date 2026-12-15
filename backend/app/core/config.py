"""
PneumoVision AI — Application Configuration
Reads all settings from the .env file using pydantic-settings.

SECURITY: No secrets are hardcoded. All sensitive values MUST be
supplied via environment variables or the .env file.
"""

from functools import lru_cache
from pathlib import Path
import os

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Find .env file in root or parent
env_path = Path(__file__).resolve().parents[2] / ".env"
if not env_path.exists():
    env_path = Path(__file__).resolve().parents[3] / ".env"
if not env_path.exists():
    env_path = Path.cwd() / ".env"


class Settings(BaseSettings):
    """Central configuration loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=str(env_path) if env_path.exists() else None,
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
        protected_namespaces=('settings_',),
    )

    # ── Application ──────────────────────────────────────────────────────────
    app_name: str = "PneumoVision AI"
    app_version: str = "1.0.0"
    debug: bool = False
    host: str = "0.0.0.0"
    port: int = 8000

    # ── MongoDB (NO DEFAULT — must come from .env) ────────────────────────────
    mongodb_uri: str
    mongodb_db_name: str = "pneumovision"

    @field_validator("mongodb_uri")
    @classmethod
    def validate_mongodb_uri(cls, v: str) -> str:
        if not v or "<username>" in v or "<password>" in v:
            raise ValueError(
                "MONGODB_URI is not properly configured. "
                "Ensure .env contains a valid MongoDB Atlas URI."
            )
        return v

    # ── JWT (NO DEFAULT — must come from .env) ────────────────────────────────
    secret_key: str
    algorithm: str = "HS256"
    access_token_expire_minutes: int = 30

    @field_validator("secret_key")
    @classmethod
    def validate_secret_key(cls, v: str) -> str:
        if not v or len(v) < 32 or "generate_with_python" in v:
            raise ValueError(
                "SECRET_KEY is missing, default, or too short (minimum 32 chars). "
                "Generate one using: python3 -c 'import secrets; print(secrets.token_hex(32))'"
            )
        return v

    # ── CORS ──────────────────────────────────────────────────────────────────
    cors_origins: str = "http://localhost:5173,http://localhost:3000"

    @property
    def cors_origins_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    # ── Model ─────────────────────────────────────────────────────────────────
    model_path: str = "../pneumovision_vgg16_final.keras"
    model_version: str = "VGG16 Fine-Tuned v1.0"
    image_size: int = 224

    # ── File Storage ──────────────────────────────────────────────────────────
    max_upload_size_mb: int = 10
    upload_dir: str = "uploads"
    heatmap_dir: str = "heatmaps"
    report_dir: str = "reports"

    @property
    def max_upload_size_bytes(self) -> int:
        return self.max_upload_size_mb * 1024 * 1024

    # ── Model Evaluation Metrics (from evaluation_metrics.csv) ────────────────
    model_accuracy: float = 0.9038
    model_precision: float = 0.9125
    model_recall: float = 0.9359
    model_f1: float = 0.9241
    model_roc_auc: float = 0.9595

    # ── Rate Limiting ─────────────────────────────────────────────────────────
    rate_limit_auth: str = "5/minute"
    rate_limit_predict: str = "30/minute"
    rate_limit_general: str = "60/minute"


@lru_cache
def get_settings() -> Settings:
    """Return cached settings singleton."""
    return Settings()
