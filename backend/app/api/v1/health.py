"""System health endpoints.

``GET /health`` is a dependency-free liveness probe for orchestrators.
``GET /api/v1/health`` is a readiness probe that verifies the database.
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Response, status

from app.core.config import get_settings
from app.core.database import check_database
from app.schemas.health import HealthCheck, HealthResponse

router = APIRouter(tags=["system"])
logger = logging.getLogger("app.health")


@router.get(
    "/health",
    response_model=HealthResponse,
    responses={503: {"description": "One or more dependencies are unavailable."}},
    summary="Readiness check",
)
async def health(response: Response) -> HealthResponse:
    settings = get_settings()
    checks: dict[str, HealthCheck] = {}

    try:
        latency_ms = await check_database()
        checks["database"] = HealthCheck(status="ok", latency_ms=round(latency_ms, 2))
    except Exception:
        logger.warning("Database health check failed", exc_info=True)
        checks["database"] = HealthCheck(status="error", detail="database unavailable")

    overall_ok = all(check.status == "ok" for check in checks.values())
    if not overall_ok:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE

    return HealthResponse(
        status="ok" if overall_ok else "degraded",
        service=settings.app_name,
        version=settings.app_version,
        environment=settings.environment,
        checks=checks,
    )
