"""Collection routes: Run now, collection health, per-prompt runs (Milestone 2).

- ``POST /clients/{id}/collection/run`` — manual trigger for one prompt or the
  whole website; schedules queued answer rows (idempotent per day) and fans the
  jobs out in-process, then returns what was scheduled.
- ``GET /clients/{id}/collection/health`` — runs succeeded / runs scheduled for
  a window, per engine, with the failed runs listed (error + attempts).
- ``GET /clients/{id}/prompts/{pid}/answers`` — every run with its raw answer,
  citations and mentions (FR-11).
- ``GET /clients/{id}/prompts/{pid}/series`` — daily runs/mentions for sparklines.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from services.api.app.audit_trail import record_audit_event
from services.api.app.auth import (
    AuthUser,
    MemberRole,
    get_current_user,
    has_client_access,
    require_roles,
)
from services.api.app.db import get_db
from services.api.app.logging import get_logger
from services.api.app.preview import (
    _is_credit_exhausted_error,
    configured_live_engines,
    preview_collection_run,
    preview_engine_check,
)
from services.api.app.schemas import EngineType
from sqlalchemy import bindparam, text
from sqlalchemy.ext.asyncio import AsyncSession

logger = get_logger(__name__)

router = APIRouter(prefix="/clients/{client_id}", tags=["collection"])

_ANSWERS_WINDOW_SQL = "coalesce(a.run_day, (a.collected_at AT TIME ZONE 'UTC')::date)"


def _window_start(days: int) -> date:
    """UTC window start — matches the UTC ``run_day`` the scheduler writes."""
    return datetime.now(UTC).date() - timedelta(days=max(1, days) - 1)


# ───────────── In-process job queue (Redis-less Run now) ─────────────

_queue: Any = None


def _get_queue() -> Any:
    global _queue
    if _queue is None:
        from services.workers.app.runner import InProcessQueue

        _queue = InProcessQueue()
    return _queue


async def _drain_queue() -> None:
    try:
        await _get_queue().drain()
    except Exception:  # individual runs record their own failures
        logger.exception("run_now_job_failed")


# ───────────── Run now ─────────────

class RunNowRequest(BaseModel):
    prompt_id: UUID | None = None
    mock: bool = False


class ScheduledAnswer(BaseModel):
    answer_id: UUID
    prompt_id: UUID
    engine: EngineType
    run_index: int


class RunNowResponse(BaseModel):
    day: str
    trigger: str = "manual"
    scheduled: int
    already_scheduled: int
    enqueued: int
    skipped_cap: int
    answers: list[ScheduledAnswer]


class EngineProbeItem(BaseModel):
    engine: str
    status: str  # ok | no_credits | missing_key | error
    available: bool
    model_label: str | None = None
    error: str | None = None
    latency_ms: int | None = None
    probed_at: str


class EngineCheckResponse(BaseModel):
    checked_at: str
    results: list[EngineProbeItem]
    available_engines: list[str]
    unavailable_engines: list[str]
    estimated_cost_usd: float


@router.post("/collection/engine-check", response_model=EngineCheckResponse)
async def run_engine_check(
    client_id: UUID,
    user: Annotated[AuthUser, Depends(require_roles(MemberRole.OWNER, MemberRole.ADMIN, MemberRole.STRATEGIST))],
    db: Annotated[AsyncSession, Depends(get_db)],
    dry_run: bool = False,
) -> EngineCheckResponse | JSONResponse:
    """Make one minimal live call per configured engine, persist probe status, and record a receipt."""
    if not await has_client_access(user, client_id, db):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")

    if dry_run:
        try:
            preview = await preview_engine_check(db, client_id)
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
        return JSONResponse(status_code=200, content=preview.model_dump())

    import time

    import httpx
    from services.api.app.config import settings
    from services.workers.app.adapters import EngineNotConfiguredError, get_adapter

    client_loc = (
        await db.execute(text("SELECT country FROM clients WHERE id = :cid"), {"cid": str(client_id)})
    ).first()
    probe_geo = (client_loc.country if client_loc and client_loc.country else None) or "US"

    all_engines = ["chatgpt", "gemini", "google_aio", "perplexity", "grok", "claude"]
    configured = set(configured_live_engines())
    prices = settings.engine_price_per_call_usd
    results: list[EngineProbeItem] = []
    est_cost = 0.0

    for eng in all_engines:
        if eng not in configured:
            results.append(
                EngineProbeItem(
                    engine=eng,
                    status="missing_key",
                    available=False,
                    error="API key not configured",
                    probed_at=datetime.now(UTC).isoformat(),
                )
            )
            continue

        t0 = time.monotonic()
        probe_status = "ok"
        model_label: str | None = None
        err_msg: str | None = None
        try:
            adapter = get_adapter(EngineType(eng), allow_mock_fallback=False)
            ans = await adapter.ask("Reply with exactly OK.", geo=probe_geo, run_index=1)
            model_label = ans.model_label
            est_cost += prices.get(eng, settings.engine_price_chatgpt_usd)
        except EngineNotConfiguredError as exc:
            probe_status = "missing_key"
            err_msg = str(exc)[:300]
        except httpx.HTTPStatusError as exc:
            raw_err = f"HTTP {exc.response.status_code}: {exc.response.text[:260]}"
            probe_status = "no_credits" if (_is_credit_exhausted_error(raw_err) or exc.response.status_code == 402) else "error"
            err_msg = raw_err[:300]
        except Exception as exc:
            raw_err = str(exc)
            probe_status = "no_credits" if _is_credit_exhausted_error(raw_err) else "error"
            err_msg = raw_err[:300]

        latency_ms = int((time.monotonic() - t0) * 1000)
        row = (
            await db.execute(
                text(
                    "INSERT INTO engine_health_probes (engine, status, model_label, error, latency_ms) "
                    "VALUES (:eng, :st, :mdl, :err, :lat) RETURNING probed_at"
                ),
                {"eng": eng, "st": probe_status, "mdl": model_label, "err": err_msg, "lat": latency_ms},
            )
        ).first()
        probed_ts = row.probed_at.isoformat() if row and row.probed_at else datetime.now(UTC).isoformat()
        results.append(
            EngineProbeItem(
                engine=eng,
                status=probe_status,
                available=(probe_status == "ok"),
                model_label=model_label,
                error=err_msg,
                latency_ms=latency_ms,
                probed_at=probed_ts,
            )
        )

    avail = [r.engine for r in results if r.available]
    unavail = [f"{r.engine} ({r.status})" for r in results if not r.available]

    await record_audit_event(
        db,
        org_id=user.org_id,
        actor=user.user_id,
        action="collection.engine_check",
        entity="engine_health_probes",
        entity_id=client_id,
        meta={
            "client_id": str(client_id),
            "counts": {
                "probed": len(configured),
                "available": len(avail),
                "unavailable": len(unavail),
            },
            "cost_usd": round(est_cost, 4),
            "results": [r.model_dump() for r in results],
        },
    )
    await db.commit()

    return EngineCheckResponse(
        checked_at=datetime.now(UTC).isoformat(),
        results=results,
        available_engines=avail,
        unavailable_engines=unavail,
        estimated_cost_usd=round(est_cost, 4),
    )


@router.post("/collection/run", response_model=RunNowResponse, status_code=status.HTTP_202_ACCEPTED)
async def run_collection_now(
    client_id: UUID,
    body: RunNowRequest,
    background: BackgroundTasks,
    user: Annotated[AuthUser, Depends(require_roles(MemberRole.OWNER, MemberRole.ADMIN, MemberRole.STRATEGIST))],
    db: Annotated[AsyncSession, Depends(get_db)],
    dry_run: bool = False,
) -> RunNowResponse | JSONResponse:
    """Collect now: one prompt when ``prompt_id`` is given, else the website.

    Today's runs are never overwritten — when the day's k runs already exist,
    one extra run index is scheduled per prompt/engine, so every raw answer
    stays intact (idempotency key: client, prompt, engine, run_index, day).
    """
    if not await has_client_access(user, client_id, db):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")

    client_row = (
        await db.execute(
            text("SELECT is_demo FROM clients WHERE id = :cid"),
            {"cid": str(client_id)},
        )
    ).first()
    if client_row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Website not found")
    if body.mock and not bool(client_row.is_demo):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Simulated (-mock) collection runs are only permitted on demo websites (is_demo=true). Switch to or create a demo website instead.",
        )

    if dry_run:
        try:
            preview = await preview_collection_run(db, client_id, prompt_id=body.prompt_id, mock=body.mock)
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
        payload = preview.model_dump()
        if not body.mock:
            from services.api.app.cost_breaker import evaluate_cost_circuit_breaker

            breaker = await evaluate_cost_circuit_breaker(db, client_id)
            payload["circuit_breaker"] = breaker.to_dict()
            if not breaker.allowed and breaker.reason:
                payload["warnings"] = [*payload.get("warnings", []), breaker.reason]
        return JSONResponse(status_code=200, content=payload)

    if not body.mock:
        from services.api.app.cost_breaker import evaluate_cost_circuit_breaker

        breaker = await evaluate_cost_circuit_breaker(db, client_id)
        if not breaker.allowed:
            await record_audit_event(
                db,
                org_id=user.org_id,
                actor=user.user_id,
                action="collection.circuit_breaker_tripped",
                entity="collection_batch",
                entity_id=client_id,
                meta={"client_id": str(client_id), **breaker.to_dict()},
            )
            await db.commit()
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=breaker.reason or "Monthly cost cap reached",
            )

    if body.prompt_id is not None:
        prompt = (
            await db.execute(
                text("SELECT 1 FROM prompts WHERE id = :pid AND client_id = :cid AND is_active = true"),
                {"pid": str(body.prompt_id), "cid": str(client_id)},
            )
        ).first()
        if prompt is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Active prompt not found for this website")

    from services.workers.app.worker import schedule_collection

    summary = await schedule_collection(
        {"redis": _get_queue()},
        str(client_id),
        prompt_id=str(body.prompt_id) if body.prompt_id else None,
        trigger="manual",
        jitter_seconds=0.0,
        use_mock=body.mock,
    )
    background.add_task(_drain_queue)

    await record_audit_event(
        db,
        org_id=user.org_id,
        actor=user.user_id,
        action="collection.mock_run" if body.mock else "collection.live_run",
        entity="collection_batch",
        entity_id=client_id,
        meta={
            "client_id": str(client_id),
            "counts": {
                "scheduled": int(summary["scheduled"]),
                "already_scheduled": int(summary["already_scheduled"]),
                "skipped_cap": int(summary["skipped_cap"]),
            },
            "mock": bool(body.mock),
            "prompt_id": str(body.prompt_id) if body.prompt_id else None,
        },
    )
    await db.commit()

    return RunNowResponse(
        day=str(summary["day"]),
        scheduled=int(summary["scheduled"]),
        already_scheduled=int(summary["already_scheduled"]),
        enqueued=int(summary["enqueued"]),
        skipped_cap=int(summary["skipped_cap"]),
        answers=[ScheduledAnswer(**a) for a in summary["answers"]],
    )


# ───────────── Collection health ─────────────

class EngineHealth(BaseModel):
    engine: EngineType
    scheduled: int
    succeeded: int
    failed: int
    queued: int


class FailedRun(BaseModel):
    answer_id: UUID
    prompt_id: UUID
    prompt_text: str | None
    engine: EngineType
    run_index: int
    day: str | None
    attempts: int
    error: str | None
    collected_at: str | None


class CollectionHealthResponse(BaseModel):
    client_id: UUID
    days: int
    scheduled: int
    succeeded: int
    failed: int
    queued: int
    running: int
    mock_runs: int
    rate: float | None
    per_engine: list[EngineHealth]
    failures: list[FailedRun]
    last_collection_at: str | None
    # True when runs are being served by the mock adapter (no provider keys).
    mock_mode: bool
    is_demo: bool = False
    configured_engines: list[str] = []


@router.get("/collection/health", response_model=CollectionHealthResponse)
async def collection_health(
    client_id: UUID,
    user: Annotated[AuthUser, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    days: int = 7,
) -> CollectionHealthResponse:
    """Collection health = runs succeeded / runs scheduled, failures listed."""
    if not await has_client_access(user, client_id, db):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")

    days = max(1, min(days, 90))
    start = _window_start(days)
    params = {"cid": str(client_id), "from": start}

    totals = (
        await db.execute(
            text(
                f"""
                SELECT COUNT(*) AS scheduled,
                       COUNT(*) FILTER (WHERE status = 'succeeded') AS succeeded,
                       COUNT(*) FILTER (WHERE status = 'failed') AS failed,
                       COUNT(*) FILTER (WHERE status = 'queued') AS queued,
                       COUNT(*) FILTER (WHERE status = 'running') AS running,
                       COUNT(*) FILTER (WHERE raw_json->>'mock' = 'true') AS mock_runs,
                       MAX(collected_at) AS last_at
                FROM answers a
                WHERE a.client_id = :cid AND {_ANSWERS_WINDOW_SQL} >= :from
                """
            ),
            params,
        )
    ).one()

    per_engine_rows = (
        await db.execute(
            text(
                f"""
                SELECT engine,
                       COUNT(*) AS scheduled,
                       COUNT(*) FILTER (WHERE status = 'succeeded') AS succeeded,
                       COUNT(*) FILTER (WHERE status = 'failed') AS failed,
                       COUNT(*) FILTER (WHERE status IN ('queued', 'running')) AS queued
                FROM answers a
                WHERE a.client_id = :cid AND {_ANSWERS_WINDOW_SQL} >= :from
                GROUP BY engine ORDER BY engine
                """
            ),
            params,
        )
    ).all()

    failure_rows = (
        await db.execute(
            text(
                f"""
                SELECT a.id, a.prompt_id, p.text AS prompt_text, a.engine, a.run_index,
                       a.attempts, a.error, a.status,
                       to_char(a.run_day, 'YYYY-MM-DD') AS day,
                       to_char(a.collected_at AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS"Z"') AS collected_at
                FROM answers a
                LEFT JOIN prompts p ON p.id = a.prompt_id
                WHERE a.client_id = :cid AND a.status = 'failed' AND {_ANSWERS_WINDOW_SQL} >= :from
                ORDER BY a.collected_at DESC NULLS LAST, a.run_day DESC
                LIMIT 50
                """
            ),
            params,
        )
    ).all()

    scheduled = int(totals.scheduled or 0)
    succeeded = int(totals.succeeded or 0)

    from services.api.app.routes.websites import configured_engine_providers

    is_demo_val = bool(
        (
            await db.execute(
                text("SELECT is_demo FROM clients WHERE id = :cid"),
                {"cid": str(client_id)},
            )
        ).scalar()
        or False
    )
    configured = configured_engine_providers()
    return CollectionHealthResponse(
        client_id=client_id,
        days=days,
        scheduled=scheduled,
        succeeded=succeeded,
        failed=int(totals.failed or 0),
        queued=int(totals.queued or 0),
        running=int(totals.running or 0),
        mock_runs=int(totals.mock_runs or 0),
        rate=(succeeded / scheduled if scheduled else None),
        per_engine=[
            EngineHealth(
                engine=EngineType(r.engine),
                scheduled=int(r.scheduled),
                succeeded=int(r.succeeded),
                failed=int(r.failed),
                queued=int(r.queued),
            )
            for r in per_engine_rows
        ],
        failures=[
            FailedRun(
                answer_id=r.id,
                prompt_id=r.prompt_id,
                prompt_text=r.prompt_text,
                engine=EngineType(r.engine),
                run_index=int(r.run_index),
                day=r.day,
                attempts=int(r.attempts or 0),
                error=r.error,
                collected_at=r.collected_at,
            )
            for r in failure_rows
        ],
        last_collection_at=str(totals.last_at) if totals.last_at else None,
        mock_mode=bool(not configured and is_demo_val),
        is_demo=is_demo_val,
        configured_engines=configured,
    )


# ───────────── Prompt runs + series ─────────────

class CitationOut(BaseModel):
    url: str
    title: str | None
    position: int | None
    is_brand_owned: bool
    competitor_id: UUID | None


class MentionOut(BaseModel):
    entity_kind: str
    competitor_id: UUID | None
    recommended: bool | None
    sentiment: str | None
    linked: bool
    excerpt: str | None
    accuracy_status: str = "unverified"
    hallucination_flags: list[dict[str, Any]] = []


class AnswerOut(BaseModel):
    id: UUID
    engine: EngineType
    run_index: int
    status: str
    geo: str | None
    day: str | None
    collected_at: str | None
    latency_ms: int | None
    model_label: str | None
    attempts: int
    error: str | None
    judge_version: str | None
    mock: bool
    raw_text: str | None
    search_queries: list[str] = []
    citations: list[CitationOut]
    mentions: list[MentionOut]


class SeriesPoint(BaseModel):
    day: str
    runs: int
    mentioned: int


async def _require_prompt(db: AsyncSession, client_id: UUID, prompt_id: UUID) -> None:
    row = (
        await db.execute(
            text("SELECT 1 FROM prompts WHERE id = :pid AND client_id = :cid"),
            {"pid": str(prompt_id), "cid": str(client_id)},
        )
    ).first()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Prompt not found")


@router.get("/prompts/{prompt_id}/answers", response_model=list[AnswerOut])
async def list_prompt_answers(
    client_id: UUID,
    prompt_id: UUID,
    user: Annotated[AuthUser, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    days: int = 14,
    limit: int = 100,
) -> list[AnswerOut]:
    """Every run of one prompt with its raw answer, citations and mentions (FR-11)."""
    if not await has_client_access(user, client_id, db):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")
    await _require_prompt(db, client_id, prompt_id)

    days = max(1, min(days, 90))
    limit = max(1, min(limit, 300))
    start = _window_start(days)

    rows = (
        await db.execute(
            text(
                f"""
                SELECT id, engine, run_index, status, geo, raw_text, model_label, latency_ms,
                       error, attempts, judge_version, raw_json,
                       COALESCE(search_queries, '[]'::jsonb) AS search_queries,
                       to_char(run_day, 'YYYY-MM-DD') AS day,
                       to_char(collected_at AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS"Z"') AS collected_at
                FROM answers a
                WHERE a.client_id = :cid AND a.prompt_id = :pid AND {_ANSWERS_WINDOW_SQL} >= :from
                ORDER BY {_ANSWERS_WINDOW_SQL} DESC, a.run_index DESC, a.engine
                LIMIT :lim
                """
            ),
            {"cid": str(client_id), "pid": str(prompt_id), "from": start, "lim": limit},
        )
    ).all()
    if not rows:
        return []

    answer_ids = [str(r.id) for r in rows]
    cite_rows = (
        await db.execute(
            text(
                """
                SELECT answer_id, url, title, position, is_brand_owned, competitor_id
                FROM answer_citations
                WHERE answer_id IN :ids
                """
            ).bindparams(bindparam("ids", expanding=True)),
            {"ids": answer_ids},
        )
    ).all()
    mention_rows = (
        await db.execute(
            text(
                """
                SELECT answer_id, entity_kind, competitor_id, recommended, sentiment, linked, excerpt,
                       COALESCE(accuracy_status, 'unverified') AS accuracy_status,
                       COALESCE(hallucination_flags, '[]'::jsonb) AS hallucination_flags
                FROM brand_mentions
                WHERE answer_id IN :ids
                """
            ).bindparams(bindparam("ids", expanding=True)),
            {"ids": answer_ids},
        )
    ).all()

    cites_by_answer: dict[str, list[CitationOut]] = {aid: [] for aid in answer_ids}
    for c in cite_rows:
        cites_by_answer[str(c.answer_id)].append(
            CitationOut(
                url=c.url,
                title=c.title,
                position=int(c.position) if c.position is not None else None,
                is_brand_owned=bool(c.is_brand_owned),
                competitor_id=c.competitor_id,
            )
        )
    mentions_by_answer: dict[str, list[MentionOut]] = {aid: [] for aid in answer_ids}
    for m in mention_rows:
        mentions_by_answer[str(m.answer_id)].append(
            MentionOut(
                entity_kind=m.entity_kind,
                competitor_id=m.competitor_id,
                recommended=m.recommended,
                sentiment=m.sentiment,
                linked=bool(m.linked),
                excerpt=m.excerpt,
                accuracy_status=str(m.accuracy_status or "unverified"),
                hallucination_flags=list(m.hallucination_flags or []),
            )
        )

    out: list[AnswerOut] = []
    for r in rows:
        aid = str(r.id)
        out.append(
            AnswerOut(
                id=r.id,
                engine=EngineType(r.engine),
                run_index=int(r.run_index),
                status=r.status,
                geo=r.geo,
                day=r.day,
                collected_at=r.collected_at,
                latency_ms=r.latency_ms,
                model_label=r.model_label,
                attempts=int(r.attempts or 0),
                error=r.error,
                judge_version=r.judge_version,
                mock=bool((r.raw_json or {}).get("mock")) if isinstance(r.raw_json, dict) else False,
                raw_text=r.raw_text,
                search_queries=[str(q) for q in (r.search_queries or [])],
                citations=cites_by_answer.get(aid, []),
                mentions=mentions_by_answer.get(aid, []),
            )
        )
    return out


@router.get("/prompts/{prompt_id}/series", response_model=list[SeriesPoint])
async def prompt_series(
    client_id: UUID,
    prompt_id: UUID,
    user: Annotated[AuthUser, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    days: int = 14,
) -> list[SeriesPoint]:
    """Daily succeeded runs and brand-mention counts for one prompt (sparkline)."""
    if not await has_client_access(user, client_id, db):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")
    await _require_prompt(db, client_id, prompt_id)

    days = max(1, min(days, 90))
    start = _window_start(days)
    rows = (
        await db.execute(
            text(
                f"""
                SELECT {_ANSWERS_WINDOW_SQL} AS day,
                       COUNT(*) AS runs,
                       COUNT(*) FILTER (WHERE EXISTS (
                           SELECT 1 FROM brand_mentions bm
                           WHERE bm.answer_id = a.id AND bm.entity_kind = 'brand'
                       )) AS mentioned
                FROM answers a
                WHERE a.client_id = :cid AND a.prompt_id = :pid AND a.status = 'succeeded'
                  AND {_ANSWERS_WINDOW_SQL} >= :from
                GROUP BY 1 ORDER BY 1
                """
            ),
            {"cid": str(client_id), "pid": str(prompt_id), "from": start},
        )
    ).all()
    return [
        SeriesPoint(day=str(r.day), runs=int(r.runs), mentioned=int(r.mentioned))
        for r in rows
    ]
