"""
PneumoVision AI — Security Middleware
Rate limiting, HTTP security headers, and request auditing.
"""

from __future__ import annotations

import logging
import time
from collections import defaultdict
from typing import Dict, List, Tuple

from fastapi import FastAPI, Request, Response, status
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

logger = logging.getLogger("pneumovision.security.middleware")


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """
    Applies production security headers to all HTTP responses:
    - Content-Security-Policy
    - X-Content-Type-Options: nosniff
    - X-Frame-Options: DENY (anti-clickjacking)
    - X-XSS-Protection
    - Referrer-Policy
    - Permissions-Policy
    - Cache-Control on sensitive endpoints
    """

    async def dispatch(self, request: Request, call_next):
        response: Response = await call_next(request)

        # Anti MIME-sniffing
        response.headers["X-Content-Type-Options"] = "nosniff"

        # Anti Clickjacking
        response.headers["X-Frame-Options"] = "DENY"

        # Legacy XSS filter for older browsers
        response.headers["X-XSS-Protection"] = "1; mode=block"

        # Strict Referrer Policy
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"

        # Restrict hardware API access
        response.headers["Permissions-Policy"] = (
            "camera=(), microphone=(), geolocation=(), payment=()"
        )

        # Content Security Policy (strict script/style/object protection)
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; "
            "img-src 'self' data: blob: http: https:; "
            "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
            "font-src 'self' https://fonts.gstatic.com; "
            "script-src 'self' 'unsafe-inline'; "
            "connect-src 'self' http://localhost:* ws://localhost:*; "
            "object-src 'none'; "
            "frame-ancestors 'none';"
        )

        # Prevent browser caching of sensitive clinical data and tokens
        if any(request.url.path.startswith(p) for p in ("/auth", "/patient", "/predict", "/admin", "/report", "/dashboard")):
            response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
            response.headers["Pragma"] = "no-cache"
            response.headers["Expires"] = "0"

        return response


class RateLimitMiddleware(BaseHTTPMiddleware):
    """
    Sliding-window IP-based rate limiting to prevent brute force and DDoS:
    - /auth/* (login): 5 requests / min
    - /predict (GPU/model inference): 30 requests / min
    - All other endpoints: 100 requests / min
    """

    def __init__(self, app: FastAPI, **kwargs):
        super().__init__(app, **kwargs)
        self._history: Dict[str, Dict[str, List[float]]] = defaultdict(
            lambda: defaultdict(list)
        )

    def _get_route_limit(self, path: str) -> Tuple[str, int]:
        if path.startswith("/auth"):
            return "auth", 5
        if path.startswith("/predict"):
            return "predict", 30
        return "general", 100

    def _get_client_ip(self, request: Request) -> str:
        forwarded = request.headers.get("X-Forwarded-For")
        if forwarded:
            return forwarded.split(",")[0].strip()
        return request.client.host if request.client else "127.0.0.1"

    async def dispatch(self, request: Request, call_next):
        path = request.url.path

        # Bypass rate limiting for static assets and health checks
        if path in ("/health", "/", "/docs", "/redoc", "/openapi.json"):
            return await call_next(request)
        if any(path.startswith(prefix) for prefix in ("/uploads", "/heatmaps", "/reports", "/static")):
            return await call_next(request)

        # Do not rate limit CORS preflight requests
        if request.method == "OPTIONS":
            return await call_next(request)

        client_ip = self._get_client_ip(request)
        category, max_requests = self._get_route_limit(path)
        now = time.time()
        window = 60.0  # 1 minute

        req_list = self._history[client_ip][category]
        # Prune older than 60s
        self._history[client_ip][category] = [t for t in req_list if now - t < window]

        if len(self._history[client_ip][category]) >= max_requests:
            logger.warning(
                "Rate limit exceeded: %s from IP %s on category '%s' (%d/%d)",
                path, client_ip, category, len(self._history[client_ip][category]), max_requests
            )
            return JSONResponse(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                content={
                    "detail": f"Too many requests. Limit is {max_requests} requests per minute for this endpoint.",
                },
                headers={"Retry-After": "60"},
            )

        self._history[client_ip][category].append(now)
        return await call_next(request)
