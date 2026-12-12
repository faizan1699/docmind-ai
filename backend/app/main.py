"""FastAPI application entrypoint."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.v1.router import api_router
from app.core.config import get_settings
from app.core.database import dispose_engine
from app.core.logging import configure_logging
from app.core.rate_limit import close_rate_limiter
from app.graphql.router import graphql_router
from app.middleware.error_handler import register_exception_handlers
from app.middleware.request_logging import RequestContextMiddleware
from app.schemas.health import LivenessResponse

logger = logging.getLogger("app")


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    logger.info(
        "Starting %s v%s in %s mode",
        settings.app_name,
        settings.app_version,
        settings.environment,
    )
    try:
        yield
    finally:
        await close_rate_limiter()
        await dispose_engine()
        logger.info("Shutdown complete")


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(
        level="DEBUG" if settings.debug else "INFO",
        json_output=settings.environment in {"staging", "production"},
    )

    app = FastAPI(
        title=settings.app_name,
        description=(
            "API for the DocMind AI document intelligence platform: secure document "
            "ingestion, retrieval-augmented chat with citations, and document analytics."
        ),
        version=settings.app_version,
        docs_url="/docs" if settings.docs_enabled else None,
        redoc_url="/redoc" if settings.docs_enabled else None,
        openapi_url="/openapi.json" if settings.docs_enabled else None,
        lifespan=lifespan,
        openapi_tags=[
            {"name": "system", "description": "Liveness and readiness probes."},
            {
                "name": "auth",
                "description": (
                    "Registration, sign-in, refresh-token rotation and session revocation."
                ),
            },
            {
                "name": "documents",
                "description": "PDF upload and ingestion status polling.",
            },
        ],
    )

    # Added first so CORS wraps request logging and error responses.
    app.add_middleware(RequestContextMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
        expose_headers=["X-Request-ID"],
        max_age=600,
    )

    register_exception_handlers(app)
    app.include_router(api_router, prefix=settings.api_v1_prefix)
    # Hybrid API: GraphQL for data operations, REST for auth/upload/SSE.
    app.include_router(graphql_router)

    @app.get("/health", response_model=LivenessResponse, tags=["system"], summary="Liveness check")
    async def liveness() -> LivenessResponse:
        return LivenessResponse(service=settings.app_name)

    @app.get("/", include_in_schema=False)
    async def root() -> JSONResponse:
        payload: dict[str, str] = {
            "service": settings.app_name,
            "version": settings.app_version,
            "health": f"{settings.api_v1_prefix}/health",
            "graphql": settings.graphql_path,
        }
        if settings.docs_enabled:
            payload["docs"] = "/docs"
        return JSONResponse(payload)

    return app


app = create_app()
