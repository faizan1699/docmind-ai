"""Root GraphQL schema.

Phase 1 exposes service metadata and dependency health. Document, collection,
conversation, search and AI operations are added in their respective phases.
"""

from __future__ import annotations

import logging

import strawberry

from app.core.config import get_settings
from app.core.database import check_database

logger = logging.getLogger("app.graphql")


@strawberry.type
class ServiceInfo:
    name: str
    version: str
    environment: str
    api_style: str


@strawberry.type
class DependencyHealth:
    name: str
    healthy: bool
    latency_ms: float | None = None


@strawberry.type
class SystemHealth:
    status: str
    version: str
    checks: list[DependencyHealth]


@strawberry.type
class Query:
    @strawberry.field(description="Service name, version and environment.")
    def service_info(self) -> ServiceInfo:
        settings = get_settings()
        return ServiceInfo(
            name=settings.app_name,
            version=settings.app_version,
            environment=settings.environment,
            api_style="graphql+rest",
        )

    @strawberry.field(description="Readiness of backing services (database).")
    async def health(self) -> SystemHealth:
        settings = get_settings()
        checks: list[DependencyHealth] = []

        try:
            latency_ms = await check_database()
            checks.append(
                DependencyHealth(name="database", healthy=True, latency_ms=round(latency_ms, 2))
            )
        except Exception:  # any failure means the DB is unusable
            logger.warning("GraphQL health: database unavailable", exc_info=True)
            checks.append(DependencyHealth(name="database", healthy=False))

        overall_ok = all(check.healthy for check in checks)
        return SystemHealth(
            status="ok" if overall_ok else "degraded",
            version=settings.app_version,
            checks=checks,
        )


schema = strawberry.Schema(query=Query)
