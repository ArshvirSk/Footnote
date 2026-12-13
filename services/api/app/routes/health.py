"""Health and readiness check endpoints — no auth required."""

from __future__ import annotations

import asyncio

import redis.asyncio as aioredis
from fastapi import APIRouter, status
from fastapi.responses import JSONResponse
from services.api.app.config import settings
from services.api.app.db import engine
from services.api.app.logging import get_logger
from services.api.app.schemas import HealthResponse, ReadyResponse
from sqlalchemy import text

logger = get_logger(__name__)

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse)
async def health_check() -> HealthResponse:
    """Basic liveness probe."""
    return HealthResponse(
        status="ok",
        environment=settings.environment,
        version="0.1.0",
    )


async def _check_database() -> bool:
    try:
        async def _probe() -> None:
            async with engine.connect() as conn:
                await conn.execute(text("SELECT 1"))

        await asyncio.wait_for(_probe(), timeout=2.5)
        return True
    except Exception:
        logger.warning("readiness_db_check_failed")
        return False


async def _check_redis() -> bool:
    client = aioredis.from_url(  # type: ignore[no-untyped-call]
        settings.redis_url,
        socket_connect_timeout=2.0,
        socket_timeout=2.0,
    )
    try:
        pong = await asyncio.wait_for(client.ping(), timeout=2.5)
        return bool(pong)
    except Exception:
        logger.warning("readiness_redis_check_failed")
        return False
    finally:
        await client.aclose()


@router.get(
    "/ready",
    response_model=ReadyResponse,
    responses={503: {"model": ReadyResponse}},
)
async def readiness_check() -> JSONResponse:
    """Dependency readiness probe (Postgres + Redis); returns 503 if degraded."""
    db_ok, redis_ok = await asyncio.gather(_check_database(), _check_redis())
    all_ok = db_ok and redis_ok
    payload = ReadyResponse(
        status="ready" if all_ok else "not_ready",
        database="ok" if db_ok else "unavailable",
        redis="ok" if redis_ok else "unavailable",
        environment=settings.environment,
        version="0.1.0",
    )
    return JSONResponse(
        status_code=status.HTTP_200_OK if all_ok else status.HTTP_503_SERVICE_UNAVAILABLE,
        content=payload.model_dump(),
    )
