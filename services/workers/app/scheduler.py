"""Dedicated single-replica scheduler process for daily collection & sync crons.

Separates cron scheduling from horizontally scalable ``worker`` replicas:
- Acquires an atomic Redis slot lock (``SET NX EX``) before enqueuing each
  scheduled job so rolling restarts never double-trigger a batch.
- Enqueues work onto the shared Arq Redis queue for ``WorkerExecutionSettings``
  containers to execute.
- Supports ``python -m services.workers.app.scheduler --healthcheck`` for
  container health probes.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from datetime import UTC, datetime
from typing import Any, ClassVar

import redis.asyncio as aioredis
from arq import cron, run_worker
from arq.connections import RedisSettings
from services.api.app.config import settings
from services.api.app.db import engine
from services.api.app.logging import get_logger, setup_logging
from services.api.app.observability import init_sentry

logger = get_logger(__name__)

_DEFAULT_LOCK_TTL_SECONDS = 3600 * 12
TARGET_WORKER_QUEUE = "arq:queue"


async def enqueue_with_slot_lock(
    redis_conn: Any,
    job_name: str,
    *,
    slot_key: str,
    ttl_seconds: int = _DEFAULT_LOCK_TTL_SECONDS,
) -> dict[str, Any]:
    """Acquire a Redis slot lock and enqueue ``job_name`` if not already dispatched."""
    lock_key = f"footnote:scheduler:slot:{job_name}:{slot_key}"
    acquired = await redis_conn.set(lock_key, "1", ex=ttl_seconds, nx=True)
    if not acquired:
        logger.info("scheduler_slot_already_dispatched", job_name=job_name, slot_key=slot_key)
        return {"status": "skipped_duplicate", "job_name": job_name, "slot_key": slot_key}

    job = await redis_conn.enqueue_job(job_name, _queue_name=TARGET_WORKER_QUEUE)
    job_id = getattr(job, "job_id", None) if job is not None else None
    logger.info("scheduler_job_enqueued", job_name=job_name, slot_key=slot_key, job_id=job_id)
    return {"status": "enqueued", "job_name": job_name, "slot_key": slot_key, "job_id": job_id}


async def dispatch_daily_batch(ctx: dict[str, Any]) -> dict[str, Any]:
    day_slot = datetime.now(UTC).date().isoformat()
    return await enqueue_with_slot_lock(ctx["redis"], "run_daily_batch", slot_key=day_slot)


async def dispatch_nightly_rollup(ctx: dict[str, Any]) -> dict[str, Any]:
    day_slot = datetime.now(UTC).date().isoformat()
    return await enqueue_with_slot_lock(ctx["redis"], "run_nightly_rollup", slot_key=day_slot)


async def dispatch_sync_gsc(ctx: dict[str, Any]) -> dict[str, Any]:
    day_slot = datetime.now(UTC).date().isoformat()
    return await enqueue_with_slot_lock(ctx["redis"], "sync_gsc_data", slot_key=day_slot)


async def dispatch_sync_ga4(ctx: dict[str, Any]) -> dict[str, Any]:
    day_slot = datetime.now(UTC).date().isoformat()
    return await enqueue_with_slot_lock(ctx["redis"], "sync_ga4_data", slot_key=day_slot)


async def dispatch_weekly_digest(ctx: dict[str, Any]) -> dict[str, Any]:
    now = datetime.now(UTC)
    week_slot = f"{now.isocalendar().year}-W{now.isocalendar().week:02d}"
    return await enqueue_with_slot_lock(
        ctx["redis"],
        "send_weekly_digest",
        slot_key=week_slot,
        ttl_seconds=3600 * 24 * 6,
    )


async def scheduler_startup(ctx: dict[str, Any]) -> None:
    setup_logging(settings.log_level, environment=settings.environment)
    settings.assert_production_safe()
    init_sentry(with_fastapi=False)
    logger.info("scheduler_started", environment=settings.environment)


async def scheduler_shutdown(ctx: dict[str, Any]) -> None:
    logger.info("scheduler_shutdown")
    await engine.dispose()


class SchedulerSettings:
    """Dedicated Arq cron scheduler settings (dispatches into shared worker queue)."""

    redis_settings = RedisSettings.from_dsn(settings.redis_url)
    functions: ClassVar[list[Any]] = []
    cron_jobs: ClassVar[list[Any]] = [
        cron(dispatch_daily_batch, hour=0, minute=0, run_at_startup=False),
        cron(dispatch_nightly_rollup, hour=6, minute=0, run_at_startup=False),
        cron(dispatch_sync_gsc, hour=7, minute=0, run_at_startup=False),
        cron(dispatch_sync_ga4, hour=7, minute=15, run_at_startup=False),
        cron(dispatch_weekly_digest, weekday=0, hour=8, minute=0, run_at_startup=False),
    ]
    on_startup = scheduler_startup
    on_shutdown = scheduler_shutdown
    queue_name = "arq:scheduler"
    max_jobs = 4
    job_timeout = 120
    health_check_interval = 30
    handle_signals = True


async def run_healthcheck() -> bool:
    """Verify Redis connectivity for container HEALTHCHECK."""
    client = aioredis.from_url(  # type: ignore[no-untyped-call]
        settings.redis_url,
        socket_connect_timeout=2.0,
        socket_timeout=2.0,
    )
    try:
        return bool(await asyncio.wait_for(client.ping(), timeout=2.5))
    except Exception:
        return False
    finally:
        await client.aclose()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Footnote dedicated collection/sync cron scheduler")
    parser.add_argument("--healthcheck", action="store_true", help="Verify Redis connectivity and exit 0/1")
    args = parser.parse_args(argv)

    if args.healthcheck:
        ok = asyncio.run(run_healthcheck())
        return 0 if ok else 1

    run_worker(SchedulerSettings)  # type: ignore[arg-type]
    return 0


if __name__ == "__main__":
    sys.exit(main())
