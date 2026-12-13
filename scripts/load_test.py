"""Load test harness: 20 websites x 125 prompts x 4 engines x 3 runs (30,000 mocked jobs).

Measures:
- Schedule & DB insert throughput (30,000 queued answer rows + Redis/queue enqueue latency)
- Worker execution throughput across concurrent mocked ``collect_and_parse`` tasks
- Nightly rollup latency across 30,000 answers (daily_metrics, citations, gaps)
- Hot query EXPLAIN ANALYZE / timing breakdown to surface index bottlenecks

Usage:
    python scripts/load_test.py --websites 20 --prompts 125 --engines 4 --runs 3
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import statistics
import sys
import time
from datetime import UTC, datetime
from uuid import uuid4

import psycopg2
from sqlalchemy import text


class _InMemoryLoadRedis:
    """Fast local queue measuring enqueue throughput and per-job queueing latency."""

    def __init__(self) -> None:
        self.jobs: list[tuple[str, tuple[object, ...], dict[str, object], float]] = []

    async def enqueue_job(self, fn_name: str, *args: object, **kwargs: object) -> None:
        clean_kwargs = {k: v for k, v in kwargs.items() if not k.startswith("_")}
        self.jobs.append((fn_name, args, clean_kwargs, time.perf_counter()))


def _seed_load_fixtures(
    dsn_sync: str,
    *,
    websites: int,
    prompts_per_site: int,
    engines: list[str],
    runs_per_pair: int,
) -> tuple[str, list[str]]:
    conn = psycopg2.connect(dsn_sync)
    conn.autocommit = True
    cur = conn.cursor()

    org_id = str(uuid4())
    cur.execute(
        "INSERT INTO organizations (id, name, slug) VALUES (%s, 'Load Test Org', %s)",
        (org_id, f"load-{org_id[:8]}"),
    )

    client_ids: list[str] = []
    for w_idx in range(websites):
        cid = str(uuid4())
        client_ids.append(cid)
        cur.execute(
            """
            INSERT INTO clients (id, org_id, name, primary_domain, is_demo, settings)
            VALUES (%s, %s, %s, %s, TRUE, %s::jsonb)
            """,
            (
                cid,
                org_id,
                f"LoadBrand {w_idx}",
                f"load{w_idx}.example.com",
                json.dumps(
                    {
                        "run_count": runs_per_pair,
                        "billing_limits": {"max_daily_calls": prompts_per_site * len(engines) * runs_per_pair + 100},
                    }
                ),
            ),
        )
        cur.execute(
            "INSERT INTO brand_profiles (client_id, voice, positioning) VALUES (%s, 'Authoritative', 'Top software')",
            (cid,),
        )
        cur.execute(
            "INSERT INTO competitors (client_id, name, domain) VALUES (%s, 'RivalCorp', 'rivalcorp.example')",
            (cid,),
        )
        args_list = [
            (str(uuid4()), cid, f"What is the best alternative to RivalCorp #{p_idx} for LoadBrand {w_idx}?", engines)
            for p_idx in range(prompts_per_site)
        ]
        cur.executemany(
            "INSERT INTO prompts (id, client_id, text, engines, is_active) VALUES (%s, %s, %s, %s::engine_t[], TRUE)",
            args_list,
        )

    cur.close()
    conn.close()
    return org_id, client_ids


async def run_load_test(
    *,
    websites: int,
    prompts_per_site: int,
    num_engines: int,
    runs_per_pair: int,
    concurrency: int,
) -> dict[str, object]:
    from services.api.app.config import settings
    from services.api.app.db import engine
    from services.api.app.logging import setup_logging
    from services.workers.app.worker import collect_and_parse, compute_rollup_for_day, schedule_collection

    setup_logging("warning", environment="test")

    engines = ["chatgpt", "gemini", "perplexity", "grok"][:num_engines]
    expected_total = websites * prompts_per_site * len(engines) * runs_per_pair

    t_seed = time.perf_counter()
    org_id, client_ids = _seed_load_fixtures(
        settings.database_url_sync,
        websites=websites,
        prompts_per_site=prompts_per_site,
        engines=engines,
        runs_per_pair=runs_per_pair,
    )
    seed_s = round(time.perf_counter() - t_seed, 3)

    day_str = datetime.now(UTC).date().isoformat()
    fake_redis = _InMemoryLoadRedis()

    # 1. Schedule all jobs across all websites
    t_sched = time.perf_counter()
    sched_summary = await schedule_collection(
        {"redis": fake_redis},
        day=day_str,
        trigger="cron",
        jitter_seconds=0.0,
        use_mock=True,
    )
    schedule_s = round(time.perf_counter() - t_sched, 3)

    # 2. Execute all queued collect_and_parse jobs with concurrent worker semaphore
    sem = asyncio.Semaphore(concurrency)
    job_latencies_ms: list[float] = []
    queue_waits_ms: list[float] = []
    errors = 0
    first_error: str | None = None

    async def _run_one(fn_name: str, args: tuple[object, ...], kwargs: dict[str, object], enqueued_at: float) -> None:
        nonlocal errors, first_error
        assert fn_name == "collect_and_parse"
        async with sem:
            started = time.perf_counter()
            queue_waits_ms.append((started - enqueued_at) * 1000.0)
            try:
                await collect_and_parse({"retry_base_delay_seconds": 0.0}, *args, **kwargs)  # type: ignore[arg-type]
            except Exception as exc:
                errors += 1
                if first_error is None:
                    first_error = f"{type(exc).__name__}: {exc}"
            job_latencies_ms.append((time.perf_counter() - started) * 1000.0)

    t_exec = time.perf_counter()
    await asyncio.gather(*(_run_one(fn, a, kw, ts) for fn, a, kw, ts in fake_redis.jobs))
    exec_s = round(time.perf_counter() - t_exec, 3)

    # 3. Nightly rollup across all websites
    t_rollup = time.perf_counter()
    rollup_stats = await compute_rollup_for_day(day_str)
    rollup_s = round(time.perf_counter() - t_rollup, 3)

    # 4. Measure hot analytics/collection queries post-load
    async with engine.begin() as conn:
        t_q1 = time.perf_counter()
        await conn.execute(
            text("SELECT status, COUNT(*) FROM answers WHERE client_id = :cid AND run_day = CURRENT_DATE GROUP BY status"),
            {"cid": client_ids[0]},
        )
        q_answers_ms = round((time.perf_counter() - t_q1) * 1000.0, 2)

        t_q2 = time.perf_counter()
        await conn.execute(
            text(
                """
                SELECT COUNT(*) FILTER (WHERE status = 'succeeded'),
                       COUNT(*) FILTER (WHERE status = 'failed')
                FROM answers
                WHERE run_day = CURRENT_DATE
                """
            )
        )
        q_global_health_ms = round((time.perf_counter() - t_q2) * 1000.0, 2)

        plan_rows = (
            await conn.execute(
                text(
                    f"EXPLAIN ANALYZE SELECT status, COUNT(*) FROM answers WHERE client_id = '{client_ids[0]}' AND run_day = CURRENT_DATE GROUP BY status"
                )
            )
        ).fetchall()
        explain_sample = [str(r[0]) for r in plan_rows[:4]]

    await engine.dispose()

    sorted_exec = sorted(job_latencies_ms)
    sorted_wait = sorted(queue_waits_ms)
    p95_idx = int(len(sorted_exec) * 0.95) - 1 if sorted_exec else 0
    p95_wait_idx = int(len(sorted_wait) * 0.95) - 1 if sorted_wait else 0

    return {
        "target": {
            "websites": websites,
            "prompts_per_website": prompts_per_site,
            "engines": len(engines),
            "runs_per_pair": runs_per_pair,
            "total_expected_runs": expected_total,
            "worker_concurrency": concurrency,
        },
        "org_id": org_id,
        "seed_seconds": seed_s,
        "schedule_seconds": schedule_s,
        "scheduled_jobs": sched_summary["scheduled"],
        "enqueued_jobs": len(fake_redis.jobs),
        "schedule_throughput_jobs_per_sec": round(len(fake_redis.jobs) / max(schedule_s, 0.001), 1),
        "worker_exec_seconds": exec_s,
        "worker_throughput_jobs_per_sec": round(len(fake_redis.jobs) / max(exec_s, 0.001), 1),
        "worker_errors": errors,
        "first_error": first_error,
        "job_latency_ms": {
            "avg": round(statistics.mean(sorted_exec), 2) if sorted_exec else 0.0,
            "p95": round(sorted_exec[max(0, p95_idx)], 2) if sorted_exec else 0.0,
            "max": round(sorted_exec[-1], 2) if sorted_exec else 0.0,
        },
        "queue_wait_ms": {
            "avg": round(statistics.mean(sorted_wait), 2) if sorted_wait else 0.0,
            "p95": round(sorted_wait[max(0, p95_wait_idx)], 2) if sorted_wait else 0.0,
        },
        "rollup_seconds": rollup_s,
        "rollup_stats": rollup_stats,
        "post_load_queries_ms": {
            "client_daily_status": q_answers_ms,
            "global_today_status": q_global_health_ms,
        },
        "explain_head": explain_sample,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Footnote mocked collection load test")
    parser.add_argument("--websites", type=int, default=20)
    parser.add_argument("--prompts", type=int, default=125)
    parser.add_argument("--engines", type=int, default=4)
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--concurrency", type=int, default=32)
    args = parser.parse_args(argv)

    os.environ.setdefault("ALLOW_MOCK_ENGINES", "true")
    result = asyncio.run(
        run_load_test(
            websites=args.websites,
            prompts_per_site=args.prompts,
            num_engines=args.engines,
            runs_per_pair=args.runs,
            concurrency=args.concurrency,
        )
    )
    print(json.dumps(result, indent=2))
    return 0 if int(result.get("worker_errors", 1) or 0) == 0 else 1  # type: ignore[call-overload]


if __name__ == "__main__":
    sys.exit(main())
