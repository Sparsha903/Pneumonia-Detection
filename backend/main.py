"""
PneumoVision AI — FastAPI Application Entry Point
Production-ready FastAPI app with lifespan management,
security headers, rate limiting, CORS protection, and robust exception handling.
"""

from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path

# ── CRITICAL: Must be set BEFORE any TensorFlow/Keras imports ─────────────────
os.environ["TF_USE_LEGACY_KERAS"] = "1"
os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")
os.environ.setdefault("TF_ENABLE_ONEDNN_OPTS", "0")

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from app.ai.model_loader import ModelLoader
from app.api import admin, auth, dashboard, patients, predict, reports
from app.core.config import get_settings
from app.core.middleware import RateLimitMiddleware, SecurityHeadersMiddleware
from app.core.security import hash_password
from app.database.connection import DatabaseManager
from app.database.models import UserDocument

# ── Logging ───────────────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("pneumovision")
settings = get_settings()


async def _seed_default_users() -> None:
    """Ensure default Admin and Doctor accounts exist with valid credentials."""
    db = DatabaseManager.get_db()

    # Verify or provision Admin account
    admin = await db["users"].find_one({"username": "admin_head"})
    if not admin:
        admin_doc = UserDocument.create(
            username="admin_head",
            email="admin@hospital.org",
            hashed_password=hash_password("Admin@123"),
            full_name="Hospital Administrator",
            role="admin",
            department="Hospital Operations",
        )
        await db["users"].insert_one(admin_doc)
        logger.info("Admin account 'admin_head' provisioned.")
    else:
        # Ensure active
        await db["users"].update_one(
            {"_id": admin["_id"]},
            {"$set": {"is_active": True, "hashed_password": hash_password("Admin@123")}}
        )

    # Verify or provision Doctor account
    doctor = await db["users"].find_one({"username": "dr_smith"})
    if not doctor:
        doctor_doc = UserDocument.create(
            username="dr_smith",
            email="smith@hospital.org",
            hashed_password=hash_password("Doctor@123"),
            full_name="Dr. John Smith",
            role="doctor",
            department="Pulmonology",
        )
        await db["users"].insert_one(doctor_doc)
        logger.info("Doctor account 'dr_smith' provisioned.")
    else:
        # Ensure active
        await db["users"].update_one(
            {"_id": doctor["_id"]},
            {"$set": {"is_active": True, "hashed_password": hash_password("Doctor@123")}}
        )

    logger.info("Default administrator and physician accounts verified.")


# ── Lifespan ──────────────────────────────────────────────────────────────────
@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    Startup and shutdown lifecycle manager.
    - Startup: Connect to MongoDB, seed default users, load TensorFlow model, verify storage.
    - Shutdown: Gracefully close MongoDB connection pool.
    """
    logger.info("=" * 60)
    logger.info("  PneumoVision AI — Starting Up (Debug: %s)", settings.debug)
    logger.info("=" * 60)

    # Ensure storage directories exist
    for dir_name in [settings.upload_dir, settings.heatmap_dir, settings.report_dir, "static"]:
        Path(dir_name).mkdir(parents=True, exist_ok=True)

    # Connect to MongoDB Atlas
    try:
        await DatabaseManager.connect()
        await _seed_default_users()
    except Exception as exc:
        logger.warning("MongoDB Atlas connection notice: %s. (Ensure your current IP is whitelisted in Atlas Network Access)", exc)

    # Load TensorFlow model (singleton — loads once)
    try:
        ModelLoader.load()
    except Exception as exc:
        logger.warning("TensorFlow model preload notice: %s", exc)

    logger.info("PneumoVision AI backend initialized.")
    logger.info("=" * 60)

    yield  # ← App serves requests here

    # Shutdown
    logger.info("Shutting down PneumoVision AI …")
    try:
        await DatabaseManager.disconnect()
    except Exception:
        pass
    logger.info("PneumoVision AI shutdown complete.")


# ── FastAPI App Instance ──────────────────────────────────────────────────────
app = FastAPI(
    title="PneumoVision AI",
    description="Clinical Decision Support System for Pneumonia Detection",
    version=settings.app_version,
    lifespan=lifespan,
    # Turn off documentation in production unless debug=True
    docs_url="/docs" if settings.debug else None,
    redoc_url="/redoc" if settings.debug else None,
    openapi_url="/openapi.json" if settings.debug else None,
)

# ── Security Middleware Pipeline ──────────────────────────────────────────────
# 1. Security Headers (CSP, Frame Options, nosniff, etc.)
app.add_middleware(SecurityHeadersMiddleware)

# 2. Rate Limiting (Brute-force and DoS prevention)
app.add_middleware(RateLimitMiddleware)

# 3. CORS Configuration (Strict origins, restricted headers/methods)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "Accept"],
    expose_headers=["Content-Disposition"],
    max_age=600,
)

# ── Exception Handlers ────────────────────────────────────────────────────────
@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    """Sanitized validation error responses."""
    errors = [
        {"field": " → ".join(str(e) for e in err["loc"] if e != "body"), "message": err["msg"]}
        for err in exc.errors()
    ]
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        content={"detail": "Request validation failed", "errors": errors},
    )


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    """Prevent internal server details and traces leaking to clients in production."""
    logger.exception("Internal error on %s %s", request.method, request.url)
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={"detail": "An internal service error occurred. Please contact the administrator."},
    )


# ── Static Files ──────────────────────────────────────────────────────────────
for _d in [settings.upload_dir, settings.heatmap_dir, settings.report_dir, "static"]:
    Path(_d).mkdir(parents=True, exist_ok=True)

app.mount("/uploads",  StaticFiles(directory=settings.upload_dir),  name="uploads")
app.mount("/heatmaps", StaticFiles(directory=settings.heatmap_dir), name="heatmaps")
app.mount("/reports",  StaticFiles(directory=settings.report_dir),  name="reports")
app.mount("/static",   StaticFiles(directory="static"),             name="static")

_pres_dir = Path(__file__).resolve().parents[1] / "presentation"
if _pres_dir.exists():
    app.mount("/presentation", StaticFiles(directory=str(_pres_dir), html=True), name="presentation")

# ── API Routers ───────────────────────────────────────────────────────────────
app.include_router(auth.router)
app.include_router(admin.router)
app.include_router(patients.router)
app.include_router(predict.router)
app.include_router(reports.router)
app.include_router(dashboard.router)


# ── Health Check ──────────────────────────────────────────────────────────────
@app.get("/health", tags=["Health"])
async def health_check():
    """Health check endpoint — verifies app and model status."""
    return {
        "status": "healthy",
        "app": settings.app_name,
        "version": settings.app_version,
        "model": ModelLoader.model_info(),
    }


@app.get("/", tags=["Root"])
async def root():
    """Root endpoint."""
    return {
        "message": "Welcome to PneumoVision AI Clinical Decision Support API",
        "health": "/health",
        "version": settings.app_version,
    }
