"""Real-data preview calculators (`dry_run=true`) for consequential operator actions."""

from __future__ import annotations

import csv
import io
from datetime import UTC, datetime, timedelta
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel
from services.api.app.config import settings
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

ActionKind = Literal["DO", "DRAFT", "MARK"]


class ActionPreviewPayload(BaseModel):
    dry_run: bool = True
    action_key: str
    title: str
    kind: ActionKind
    summary: str
    what_will_happen: list[str]
    what_will_not_change: list[str]
    counts: dict[str, int | float | str] = {}
    estimated_api_calls: int = 0
    estimated_cost_usd: float = 0.0
    cost_is_estimate: bool = True
    estimated_seconds: int = 1
    publishes_externally: bool = False
    publish_target_detail: str | None = None
    reversible: bool = True
    reversibility_note: str = ""
    warnings: list[str] = []
    unavailable_engines: list[str] = []


_CREDIT_ERROR_MARKERS = (
    "credit_balance_exhausted",
    "insufficient_quota",
    "no credits remaining",
    "prepayment credits are depleted",
    "resource_exhausted",
    "http 402",
    "payment required",
    "quota exceeded",
)


def _is_credit_exhausted_error(err: str | None) -> bool:
    low = (err or "").lower()
    return any(marker in low for marker in _CREDIT_ERROR_MARKERS)


async def engine_availability_status(
    db: AsyncSession,
    engines: set[str] | list[str],
    *,
    client_id: UUID | None = None,
) -> tuple[set[str], dict[str, str]]:
    """Classify each requested engine as available or unavailable (missing key / no credits).

    Does NOT infer 'no credits' from stale failed answers alone: relies on explicit
    ``engine_health_probes`` results and automatically recovers whenever a newer
    probe ('ok') OR a newer real non-mock succeeded answer exists after the failed probe.
    """
    live_configured = set(configured_live_engines())
    unavailable: dict[str, str] = {}
    to_check_db: list[str] = []

    for eng in sorted({str(e) for e in engines}):
        if eng not in live_configured:
            unavailable[eng] = "missing key"
        else:
            to_check_db.append(eng)

    if to_check_db:
        probes = (
            await db.execute(
                text(
                    "SELECT DISTINCT ON (engine) engine, status, probed_at "
                    "FROM engine_health_probes "
                    "WHERE engine = ANY(:engines) "
                    "ORDER BY engine, probed_at DESC, id DESC"
                ),
                {"engines": to_check_db},
            )
        ).all()
        probe_by_eng = {str(r.engine): r for r in probes}

        succ_rows = (
            await db.execute(
                text(
                    "SELECT DISTINCT ON (a.engine) a.engine::text AS eng, a.collected_at "
                    "FROM answers a "
                    "WHERE a.engine::text = ANY(:engines) "
                    "  AND a.status = 'succeeded' "
                    "  AND COALESCE(a.model_label, '') NOT LIKE '%-mock' "
                    "  AND COALESCE((a.raw_json->>'mock')::boolean, false) = false "
                    "  AND a.collected_at IS NOT NULL "
                    "ORDER BY a.engine, a.collected_at DESC, a.id DESC"
                ),
                {"engines": to_check_db},
            )
        ).all()
        succ_by_eng = {str(r.eng): r.collected_at for r in succ_rows}

        for eng in to_check_db:
            pr = probe_by_eng.get(eng)
            if pr is None or pr.status != "no_credits":
                continue
            last_succ = succ_by_eng.get(eng)
            if last_succ is not None and pr.probed_at is not None and last_succ > pr.probed_at:
                # Automatically recovered by a newer real succeeded answer
                continue
            unavailable[eng] = "no credits"

        # gemini and google_aio share the same billing account when configured with the same API key
        if (
            settings.gemini_api_key
            and settings.google_aio_api_key == settings.gemini_api_key
            and (unavailable.get("gemini") == "no credits" or unavailable.get("google_aio") == "no credits")
        ):
            for shared_eng in ("gemini", "google_aio"):
                if shared_eng in to_check_db:
                    unavailable[shared_eng] = "no credits"

    available = {str(e) for e in engines if str(e) not in unavailable}
    return available, unavailable


async def preview_engine_check(db: AsyncSession, client_id: UUID) -> ActionPreviewPayload:
    """Dry-run preview for the minimal live 'Engine check' DO action."""
    row = (
        await db.execute(
            text("SELECT name FROM clients WHERE id = :cid"),
            {"cid": str(client_id)},
        )
    ).mappings().first()
    if not row:
        raise ValueError("Client not found")

    configured = configured_live_engines()
    all_engines = ["chatgpt", "gemini", "google_aio", "perplexity", "grok", "claude"]
    missing = [e for e in all_engines if e not in configured]
    prices = settings.engine_price_per_call_usd
    est_cost = round(sum(prices.get(e, settings.engine_price_chatgpt_usd) for e in configured), 4)

    return ActionPreviewPayload(
        dry_run=True,
        action_key="collection.engine_check",
        title=f"Check {len(configured)} configured live engine(s) for {row['name']}",
        kind="DO",
        summary=f"Makes 1 minimal live API call ('Reply with OK.') per configured engine ({len(configured)} total) and updates preview availability.",
        what_will_happen=[
            (
                f"Send 1 minimal live probe call to: {', '.join(configured)}."
                if configured
                else "No configured API keys found; 0 live probe calls will be made."
            ),
            "Record status (ok / no_credits / error), latency, and timestamp in engine_health_probes.",
            "Record an Engine Check receipt in server-side audit history.",
        ],
        what_will_not_change=[
            "Will NOT schedule collection batches, create prompt answers, or alter daily_metrics.",
            "Will NOT fall back to simulated (-mock) responses.",
        ],
        counts={
            "configured_engines": len(configured),
            "probes_to_run": len(configured),
            "missing_key_engines": len(missing),
        },
        estimated_api_calls=len(configured),
        estimated_cost_usd=est_cost,
        estimated_seconds=max(2, len(configured) * 2),
        publishes_externally=False,
        reversible=True,
        reversibility_note="Probe results update availability status cleanly; future runs or checks overwrite state.",
        unavailable_engines=[f"{e}: will not run (missing key)" for e in missing],
        warnings=(
            [f"Will not check (missing key): {', '.join(missing)}."]
            if missing
            else []
        ),
    )


def configured_live_engines() -> list[str]:
    """Return engine names that have non-empty API keys in current runtime settings."""
    mapping = [
        ("chatgpt", "openai_api_key"),
        ("gemini", "gemini_api_key"),
        ("google_aio", "google_aio_api_key"),
        ("perplexity", "perplexity_api_key"),
        ("grok", "xai_api_key"),
        ("claude", "anthropic_api_key"),
    ]
    return [name for name, attr in mapping if getattr(settings, attr, "")]


async def preview_auto_calibrate(
    db: AsyncSession,
    client_id: UUID,
    *,
    target_prompts: int = 25,
    run_audit: bool = True,
    run_mock_baseline: bool = False,
) -> ActionPreviewPayload:
    row = (
        await db.execute(
            text("SELECT name, primary_domain, settings FROM clients WHERE id = :cid"),
            {"cid": str(client_id)},
        )
    ).mappings().first()
    if not row:
        raise ValueError("Client not found")

    profile_row = (
        await db.execute(
            text("SELECT positioning FROM brand_profiles WHERE client_id = :cid"),
            {"cid": str(client_id)},
        )
    ).first()
    memory_count = int(
        (await db.execute(text("SELECT COUNT(*) FROM brand_memory_chunks WHERE client_id = :cid"), {"cid": str(client_id)})).scalar()
        or 0
    )
    personas_count = int(
        (await db.execute(text("SELECT COUNT(*) FROM personas WHERE client_id = :cid"), {"cid": str(client_id)})).scalar()
        or 0
    )
    active_prompts = int(
        (
            await db.execute(
                text("SELECT COUNT(*) FROM prompts WHERE client_id = :cid AND is_active = true"),
                {"cid": str(client_id)},
            )
        ).scalar()
        or 0
    )
    audits_count = int(
        (await db.execute(text("SELECT COUNT(*) FROM audits WHERE client_id = :cid"), {"cid": str(client_id)})).scalar()
        or 0
    )

    to_create_prompts = max(0, min(target_prompts, 40) - active_prompts)
    engines = configured_live_engines() or ["chatgpt", "gemini"]
    baseline_runs = (active_prompts + to_create_prompts) * len(engines) if run_mock_baseline else 0
    has_positioning = bool(profile_row and str(profile_row.positioning or "").strip())

    what: list[str] = [
        f"Fetch homepage HTML for {row['primary_domain']} (metadata & JSON-LD check).",
        "Keep existing brand positioning." if has_positioning else "Seed initial Brand Profile positioning from homepage metadata.",
        f"Keep {memory_count} existing brand memory chunk(s)." if memory_count > 0 else "Index 1 brand memory snippet from homepage content.",
        f"Keep {personas_count} existing buyer persona(s)." if personas_count > 0 else "Create 2 default buyer personas (Decision Maker, Technical Evaluator).",
        (
            f"Create up to {to_create_prompts} new buyer prompt(s) across {', '.join(engines)}."
            if to_create_prompts > 0
            else f"Keep {active_prompts} existing active prompt(s) (already at or above target {target_prompts})."
        ),
    ]
    if run_audit and audits_count == 0:
        what.append(f"Run 1 technical AEO site audit (homepage + up to 20 sitemap URLs) on {row['primary_domain']}.")
    elif run_audit:
        what.append(f"Reuse latest site audit ({audits_count} historical run(s) already recorded).")
    if run_mock_baseline:
        what.append(f"Queue ~{baseline_runs} simulated (-mock) baseline answers ($0 LLM cost).")

    api_calls = 1 + (21 if (run_audit and audits_count == 0) else 0) + (1 if to_create_prompts > 0 and configured_live_engines() else 0)
    est_cost = settings.llm_agent_brief_est_usd if (to_create_prompts > 0 and configured_live_engines()) else 0.0

    return ActionPreviewPayload(
        action_key="website.auto_calibrate",
        title=f"Set up & calibrate {row['name']}",
        kind="DO",
        summary=f"Inspects {row['primary_domain']}, seeds missing brand setup, ensures {target_prompts} tracked prompts, and captures an initial audit.",
        what_will_happen=what,
        what_will_not_change=[
            "Will NOT publish anything to your CMS or external sites.",
            "Will NOT overwrite an existing Brand Profile, existing personas, or existing active prompts.",
            "Will NOT spend live collection LLM credits unless live collection is triggered separately.",
        ],
        counts={
            "prompts_to_create": to_create_prompts,
            "existing_prompts": active_prompts,
            "engines": ", ".join(engines),
            "site_audit_will_run": "yes" if (run_audit and audits_count == 0) else "no (reused)",
            "simulated_baseline_runs": baseline_runs,
        },
        estimated_api_calls=api_calls,
        estimated_cost_usd=round(est_cost, 4),
        estimated_seconds=12 if (run_audit and audits_count == 0) else 4,
        publishes_externally=False,
        reversible=True,
        reversibility_note="Created prompts and personas can be retired or deleted individually.",
    )


async def preview_collection_run(
    db: AsyncSession,
    client_id: UUID,
    *,
    prompt_id: UUID | None = None,
    mock: bool = False,
) -> ActionPreviewPayload:
    row = (
        await db.execute(
            text("SELECT name, primary_domain, settings FROM clients WHERE id = :cid"),
            {"cid": str(client_id)},
        )
    ).mappings().first()
    if not row:
        raise ValueError("Client not found")

    client_settings = row["settings"] or {}
    k_runs = int(client_settings.get("run_count", 3) or 3)
    billing = client_settings.get("billing_limits") or {}
    daily_cap = int(billing.get("max_daily_calls", billing.get("max_runs_per_day", settings.default_daily_call_cap)))

    p_query = "SELECT id, engines FROM prompts WHERE client_id = :cid AND is_active = true"
    params: dict[str, Any] = {"cid": str(client_id)}
    if prompt_id is not None:
        p_query += " AND id = :pid"
        params["pid"] = str(prompt_id)

    prompt_rows = (await db.execute(text(p_query), params)).all()
    if prompt_id is not None and not prompt_rows:
        raise ValueError("Active prompt not found for this website")

    today = datetime.now(UTC).date()
    used_today = int(
        (
            await db.execute(
                text("SELECT COUNT(*) FROM answers WHERE client_id = :cid AND run_day = :day"),
                {"cid": str(client_id), "day": today},
            )
        ).scalar()
        or 0
    )
    existing_pairs = {
        (str(r[0]), str(r[1]))
        for r in (
            await db.execute(
                text(
                    "SELECT prompt_id, engine, COUNT(*) FROM answers "
                    "WHERE client_id = :cid AND run_day = :day GROUP BY 1, 2"
                ),
                {"cid": str(client_id), "day": today},
            )
        ).all()
    }

    requested_engines: set[str] = set()
    for pr in prompt_rows:
        for eng in list(pr.engines or ["chatgpt", "gemini"]):
            requested_engines.add(str(eng))

    unavailable_map: dict[str, str] = {}
    if mock:
        available_engines = set(requested_engines)
    else:
        available_engines, unavailable_map = await engine_availability_status(
            db, requested_engines, client_id=client_id
        )

    engines_set: set[str] = set()
    to_schedule = 0
    already_scheduled = 0
    engine_calls_raw: dict[str, int] = {}
    for pr in prompt_rows:
        p_engines = list(pr.engines or ["chatgpt", "gemini"])
        for eng in p_engines:
            e_str = str(eng)
            if e_str not in available_engines:
                continue
            engines_set.add(e_str)
            if (str(pr.id), e_str) in existing_pairs:
                # manual trigger adds 1 extra fresh run if today's k already exist
                to_schedule += 1
                already_scheduled += k_runs
                engine_calls_raw[e_str] = engine_calls_raw.get(e_str, 0) + 1
            else:
                to_schedule += k_runs
                engine_calls_raw[e_str] = engine_calls_raw.get(e_str, 0) + k_runs

    remaining_cap = max(0, daily_cap - used_today)
    skipped_cap = max(0, to_schedule - remaining_cap)
    effective_runs = min(to_schedule, remaining_cap)

    if mock or effective_runs == 0 or to_schedule == 0:
        est_cost = 0.0
    else:
        scale = effective_runs / to_schedule
        prices = settings.engine_price_per_call_usd
        est_cost = round(
            sum(cnt * scale * prices.get(eng, settings.engine_price_chatgpt_usd) for eng, cnt in engine_calls_raw.items()),
            4,
        )
    warnings: list[str] = []
    unavailable_lines = [
        f"{eng}: will not run ({reason})" for eng, reason in sorted(unavailable_map.items())
    ]
    if unavailable_map and not mock:
        summary_unavail = ", ".join(f"{eng} ({reason})" for eng, reason in sorted(unavailable_map.items()))
        warnings.append(f"Will not run (missing key / no credits): {summary_unavail}.")
    if skipped_cap > 0:
        warnings.append(f"Daily call cap ({daily_cap}/day, {used_today} used today) will skip {skipped_cap} queued run(s).")

    scope_label = "1 prompt" if prompt_id else f"{len(prompt_rows)} active prompt(s)"
    counts: dict[str, int | float | str] = {
        "prompts_targeted": len(prompt_rows),
        "engines": len(engines_set),
        "runs_to_queue": effective_runs,
        "already_ran_today": already_scheduled,
        "skipped_by_cap": skipped_cap,
        "mode": "simulated (-mock)" if mock else "live API",
    }
    if unavailable_map and not mock:
        counts["unavailable_engines"] = ", ".join(f"{eng} ({reason})" for eng, reason in sorted(unavailable_map.items()))

    return ActionPreviewPayload(
        action_key="collection.run",
        title=f"{'Simulate' if mock else 'Run live'} collection on {len(engines_set)} engine(s)",
        kind="DO",
        summary=f"Queues {effective_runs} {'simulated (-mock)' if mock else 'live'} answer run(s) across {scope_label}.",
        what_will_happen=[
            f"Target {scope_label} across available engines: {', '.join(sorted(engines_set)) or 'none'}.",
            f"Enqueue {effective_runs} new run(s) for UTC day {today.isoformat()} ({skipped_cap} skipped by daily cap {daily_cap}).",
            "Analyze brand mentions, competitor mentions, and citations on completed runs.",
        ],
        what_will_not_change=[
            "Will NOT overwrite or delete earlier answer runs from today or prior days.",
            "Will NOT edit prompts, brand profiles, or publish any content.",
        ],
        counts=counts,
        estimated_api_calls=0 if mock else effective_runs,
        estimated_cost_usd=est_cost,
        estimated_seconds=max(3, min(120, effective_runs // 4 + 3)),
        publishes_externally=False,
        reversible=False,
        reversibility_note="Collected answers are stored permanently in audit/collection history.",
        warnings=warnings,
        unavailable_engines=unavailable_lines if not mock else [],
    )


async def preview_audit_start(
    db: AsyncSession,
    client_id: UUID,
    *,
    url: str | None = None,
    rerun_audit_id: UUID | None = None,
) -> ActionPreviewPayload:
    row = (
        await db.execute(
            text("SELECT name, primary_domain FROM clients WHERE id = :cid"),
            {"cid": str(client_id)},
        )
    ).mappings().first()
    if not row:
        raise ValueError("Client not found")

    target = url or f"https://{row['primary_domain']}"
    open_findings = 0
    if rerun_audit_id:
        open_findings = int(
            (
                await db.execute(
                    text("SELECT COUNT(*) FROM audit_findings WHERE audit_id = :aid AND status IN ('open', 'in_progress')"),
                    {"aid": str(rerun_audit_id)},
                )
            ).scalar()
            or 0
        )

    ps_enabled = bool(settings.pagespeed_api_key)
    return ActionPreviewPayload(
        action_key="audit.rerun" if rerun_audit_id else "audit.start",
        title=f"{'Re-run & verify audit' if rerun_audit_id else 'Run live site audit'} for {row['name']}",
        kind="DO",
        summary=f"Crawls {target} (homepage + robots.txt + sitemap + up to 20 pages) and scores AEO readiness.",
        what_will_happen=[
            f"Crawl {target} and fetch up to 20 sitemap URLs.",
            "Evaluate robots.txt AI crawler rules (GPTBot, ClaudeBot, PerplexityBot), /llms.txt, JSON-LD, meta tags, and entity signals.",
            "Run Google PageSpeed Insights mobile check." if ps_enabled else "Skip PageSpeed Insights (PAGESPEED_API_KEY not configured).",
            *(
                [f"Compare against {open_findings} active finding(s) from the previous audit to mark vanished rules as verified fixed."]
                if rerun_audit_id
                else []
            ),
        ],
        what_will_not_change=[
            "Will NOT modify any files or code on your website.",
            "Will NOT trigger LLM answer collection or publish content.",
        ],
        counts={
            "max_pages_crawled": 21,
            "previous_open_findings": open_findings,
            "pagespeed_enabled": "yes" if ps_enabled else "no",
        },
        estimated_api_calls=22 + (1 if ps_enabled else 0),
        estimated_cost_usd=0.0,
        estimated_seconds=15,
        publishes_externally=False,
        reversible=True,
        reversibility_note="Creates a new audit snapshot while preserving all previous audit history.",
    )


async def preview_prompts_import_csv(
    db: AsyncSession,
    client_id: UUID,
    *,
    csv_text: str,
    engines: list[str] | None = None,
) -> ActionPreviewPayload:
    row = (
        await db.execute(
            text(
                """
                SELECT
                    (SELECT COUNT(*) FROM prompts WHERE client_id = :cid AND is_active = true) AS current_count,
                    LEAST(COALESCE((settings->'billing_limits'->>'max_prompts')::int, 125), 125) AS max_prompts
                FROM clients WHERE id = :cid
                """
            ),
            {"cid": str(client_id)},
        )
    ).mappings().first()
    if not row:
        raise ValueError("Client not found")

    remaining = max(0, int(row["max_prompts"]) - int(row["current_count"]))
    seen = {
        str(r[0])
        for r in (
            await db.execute(
                text("SELECT lower(trim(text)) FROM prompts WHERE client_id = :cid AND is_active = true"),
                {"cid": str(client_id)},
            )
        ).all()
    }

    raw_lines = [line for line in csv_text.splitlines() if line.strip()]
    rows_list = list(csv.reader(io.StringIO("\n".join(raw_lines))))
    if rows_list and rows_list[0] and rows_list[0][0].strip().lower() in {"text", "prompt", "query", "prompt_text"}:
        rows_list = rows_list[1:]

    to_create = 0
    dups = 0
    skipped_cap = 0
    sample: list[str] = []
    for cols in rows_list:
        if not cols or not cols[0].strip():
            continue
        p_text = cols[0].strip()
        norm = p_text.lower()
        if norm in seen:
            dups += 1
            continue
        if remaining <= 0:
            skipped_cap += 1
            continue
        seen.add(norm)
        to_create += 1
        remaining -= 1
        if len(sample) < 3:
            sample.append(p_text)

    eng_list = engines or configured_live_engines() or ["chatgpt", "gemini"]
    return ActionPreviewPayload(
        action_key="prompts.import_csv",
        title="Import prompts from CSV",
        kind="DO",
        summary=f"Parsed {len(rows_list)} CSV row(s): {to_create} new prompt(s) will be created, {dups} duplicates skipped, {skipped_cap} skipped by cap.",
        what_will_happen=[
            f"Insert {to_create} active prompt(s) tracked on engines: {', '.join(eng_list)}.",
            *([f"Sample: {'; '.join(sample)}"] if sample else []),
        ],
        what_will_not_change=[
            "Will NOT overwrite existing active prompts.",
            "Will NOT run LLM collections until you trigger Run Collection.",
        ],
        counts={
            "to_create": to_create,
            "duplicates": dups,
            "skipped_cap": skipped_cap,
            "current_active": int(row["current_count"]),
        },
        estimated_api_calls=0,
        estimated_cost_usd=0.0,
        estimated_seconds=1,
        publishes_externally=False,
        reversible=True,
        reversibility_note="Newly imported prompts can be retired at any time.",
    )


async def preview_reparse(
    db: AsyncSession,
    *,
    org_id: UUID | None,
    client_id: UUID | None = None,
    engine: str | None = None,
) -> ActionPreviewPayload:
    where: list[str] = []
    params: dict[str, Any] = {}
    if org_id:
        where.append("c.org_id = :oid")
        params["oid"] = str(org_id)
    if client_id:
        where.append("a.client_id = :cid")
        params["cid"] = str(client_id)
    if engine:
        where.append("a.engine = :engine")
        params["engine"] = engine
    where_sql = ("WHERE " + " AND ".join(where)) if where else ""
    total = int(
        (
            await db.execute(
                text(f"SELECT COUNT(a.id) FROM answers a JOIN clients c ON c.id = a.client_id {where_sql}"),
                params,
            )
        ).scalar()
        or 0
    )
    return ActionPreviewPayload(
        action_key="admin.reparse",
        title="Re-parse stored AI answers",
        kind="DO",
        summary=f"Re-evaluates {total} stored answer record(s) with deterministic Rules v2 using current brand/competitor aliases.",
        what_will_happen=[
            f"Scan {total} historical answer(s) (scope: {engine or 'all engines'}).",
            "Recompute mention/citation extraction flags and record audit_log entry.",
        ],
        what_will_not_change=[
            "Will NOT re-query external LLMs or spend API credits.",
            "Will NOT delete any raw answer text.",
        ],
        counts={"answers_to_reparse": total, "engine_scope": engine or "all"},
        estimated_api_calls=0,
        estimated_cost_usd=0.0,
        estimated_seconds=max(1, total // 200 + 1),
        publishes_externally=False,
        reversible=True,
        reversibility_note="Raw answer text is unchanged; re-parsing can be re-run at any time.",
    )


async def preview_rebaseline(
    db: AsyncSession,
    *,
    engine: str | None = None,
    client_id: UUID | None = None,
    release_id: UUID | None = None,
) -> ActionPreviewPayload:
    resolved_engine = engine
    release_label = None
    if release_id:
        ev = (
            await db.execute(
                text("SELECT CAST(engine AS text) AS engine, model_label FROM model_release_events WHERE id = CAST(:id AS uuid)"),
                {"id": str(release_id)},
            )
        ).mappings().first()
        if not ev:
            raise ValueError("Model release event not found")
        resolved_engine = str(ev["engine"])
        release_label = str(ev["model_label"])

    where = ["is_active = true"]
    params: dict[str, Any] = {}
    if client_id:
        where.append("client_id = :cid")
        params["cid"] = str(client_id)
    if resolved_engine:
        where.append(":eng = ANY(engines)")
        params["eng"] = resolved_engine

    prompt_count = int(
        (await db.execute(text(f"SELECT COUNT(*) FROM prompts WHERE {' AND '.join(where)}"), params)).scalar() or 0
    )
    return ActionPreviewPayload(
        action_key="admin.rebaseline",
        title=f"Re-baseline prompts ({resolved_engine or 'all engines'})",
        kind="DO",
        summary=f"Updates baseline calibration markers on {prompt_count} active prompt(s){f' for {release_label}' if release_label else ''}.",
        what_will_happen=[
            f"Reset calibration baseline timestamp/version for {prompt_count} active prompt(s).",
            "Record audit_log entry for version drift reconciliation.",
        ],
        what_will_not_change=[
            "Will NOT modify prompt texts or delete historical visibility series.",
            "Will NOT trigger paid LLM runs.",
        ],
        counts={"prompts_to_rebaseline": prompt_count, "engine": resolved_engine or "all"},
        estimated_api_calls=0,
        estimated_cost_usd=0.0,
        estimated_seconds=1,
        publishes_externally=False,
        reversible=False,
        reversibility_note="Baseline timestamps update forward-looking drift comparisons.",
    )


async def preview_daemon_trigger(db: AsyncSession, *, tasks: list[str] | None = None) -> ActionPreviewPayload:
    selected = tasks or ["daily_batch", "nightly_rollup", "decay_scan", "model_release_check", "retention_prune"]
    active_prompts = int((await db.execute(text("SELECT COUNT(*) FROM prompts WHERE is_active = true"))).scalar() or 0)
    published_items = int((await db.execute(text("SELECT COUNT(*) FROM content_items WHERE status = 'published'"))).scalar() or 0)
    return ActionPreviewPayload(
        action_key="admin.daemon_trigger",
        title="Run Background Maintenance Cycle",
        kind="DO",
        summary=f"Executes {len(selected)} daemon task(s): {', '.join(selected)}.",
        what_will_happen=[
            f"Selected tasks: {', '.join(selected)}.",
            f"Inspect {active_prompts} active prompt(s) and {published_items} published content item(s).",
            "Record execution summary in audit_log.",
        ],
        what_will_not_change=[
            "Will NOT publish drafts externally or delete active prompts/content.",
        ],
        counts={"tasks_count": len(selected), "active_prompts": active_prompts, "published_items": published_items},
        estimated_api_calls=0,
        estimated_cost_usd=0.0,
        estimated_seconds=5,
        publishes_externally=False,
        reversible=False,
        reversibility_note="Side effects (such as scheduled batch rows or pruned expired logs) are persisted immediately.",
        warnings=["Includes retention pruning if retention_prune is enabled."],
    )


async def preview_maintenance_prune(
    db: AsyncSession,
    *,
    failed_answers_days: int = 30,
    historical_answers_days: int = 365,
    agent_runs_days: int = 90,
    audit_logs_days: int = 180,
    client_id: UUID | None = None,
) -> ActionPreviewPayload:
    now = datetime.now(UTC)
    params: dict[str, Any] = {
        "failed_cutoff": now - timedelta(days=failed_answers_days),
        "answers_cutoff": now - timedelta(days=historical_answers_days),
        "runs_cutoff": now - timedelta(days=agent_runs_days),
        "audit_cutoff": now - timedelta(days=audit_logs_days),
    }
    cf = ""
    if client_id:
        cf = " AND client_id = :cid"
        params["cid"] = str(client_id)

    failed_cnt = int(
        (
            await db.execute(
                text(f"SELECT COUNT(*) FROM answers WHERE status = 'failed' AND (collected_at < :failed_cutoff OR collected_at IS NULL) {cf}"),
                params,
            )
        ).scalar()
        or 0
    )
    hist_cnt = int(
        (await db.execute(text(f"SELECT COUNT(*) FROM answers WHERE collected_at < :answers_cutoff {cf}"), params)).scalar()
        or 0
    )
    runs_cnt = int(
        (await db.execute(text(f"SELECT COUNT(*) FROM agent_runs WHERE started_at < :runs_cutoff {cf}"), params)).scalar()
        or 0
    )
    audit_cnt = (
        0
        if client_id
        else int((await db.execute(text("SELECT COUNT(*) FROM audit_log WHERE at < :audit_cutoff"), params)).scalar() or 0)
    )
    total = failed_cnt + hist_cnt + runs_cnt + audit_cnt
    return ActionPreviewPayload(
        action_key="admin.maintenance_prune",
        title="Prune Expired Database Records",
        kind="DO",
        summary=f"Permanently deletes {total} expired log/run row(s) older than configured retention windows.",
        what_will_happen=[
            f"Delete {failed_cnt} failed answer(s) older than {failed_answers_days}d.",
            f"Delete {hist_cnt} historical answer(s) older than {historical_answers_days}d.",
            f"Delete {runs_cnt} agent run(s) older than {agent_runs_days}d.",
            f"Delete {audit_cnt} audit log row(s) older than {audit_logs_days}d.",
        ],
        what_will_not_change=[
            "Preserves aggregated daily_metrics, prompts, active gaps, brand profiles, and published content items.",
        ],
        counts={
            "total_to_delete": total,
            "failed_answers": failed_cnt,
            "historical_answers": hist_cnt,
            "agent_runs": runs_cnt,
            "audit_logs": audit_cnt,
        },
        estimated_api_calls=0,
        estimated_cost_usd=0.0,
        estimated_seconds=2,
        publishes_externally=False,
        reversible=False,
        reversibility_note="Permanent deletion — cannot be undone.",
        warnings=["Deleted raw rows cannot be recovered."] if total > 0 else [],
    )


async def preview_refresh_scan(db: AsyncSession, client_id: UUID) -> ActionPreviewPayload:
    published_cnt = int(
        (
            await db.execute(
                text("SELECT COUNT(*) FROM content_items WHERE client_id = :cid AND status = 'published'"),
                {"cid": str(client_id)},
            )
        ).scalar()
        or 0
    )
    pending_props = int(
        (
            await db.execute(
                text("SELECT COUNT(*) FROM refresh_proposals WHERE client_id = :cid AND status = 'pending'"),
                {"cid": str(client_id)},
            )
        ).scalar()
        or 0
    )
    return ActionPreviewPayload(
        action_key="refresh.scan",
        title="Scan published content for citation decay",
        kind="DO",
        summary=f"Evaluates {published_cnt} published content item(s) against recent collection telemetry to flag decay.",
        what_will_happen=[
            f"Analyze mention/citation trend changes across {published_cnt} published item(s).",
            "Create pending refresh proposals + approvals for any decaying articles.",
        ],
        what_will_not_change=[
            "Will NOT modify live articles or publish updates automatically (every refresh requires human approval).",
        ],
        counts={"published_items": published_cnt, "existing_pending_proposals": pending_props},
        estimated_api_calls=0,
        estimated_cost_usd=0.0,
        estimated_seconds=2,
        publishes_externally=False,
        reversible=True,
        reversibility_note="Any created refresh proposals can be rejected in the approval queue.",
    )


async def preview_outreach_discover(
    db: AsyncSession,
    client_id: UUID,
    *,
    days: int = 30,
    min_citations: int = 3,
) -> ActionPreviewPayload:
    rows = (
        await db.execute(
            text(
                """
                SELECT d.domain, SUM(dcd.citations) AS total_citations
                FROM domain_citation_daily dcd
                JOIN domains d ON d.id = dcd.domain_id
                WHERE dcd.client_id = :cid
                  AND dcd.day >= (current_date - :days * interval '1 day')
                  AND dcd.is_brand = false
                  AND d.domain_type NOT IN ('owned', 'wiki', 'gov_edu')
                  AND d.id NOT IN (
                      SELECT domain_id FROM outreach_targets
                      WHERE client_id = :cid AND domain_id IS NOT NULL
                  )
                GROUP BY d.id, d.domain
                HAVING SUM(dcd.citations) >= :min_cit
                ORDER BY total_citations DESC
                LIMIT 20
                """
            ),
            {"cid": str(client_id), "days": days, "min_cit": min_citations},
        )
    ).all()
    domains = [str(r[0]) for r in rows[:5]]
    return ActionPreviewPayload(
        action_key="outreach.discover",
        title="Discover cited PR outreach domains",
        kind="DO",
        summary=f"Found {len(rows)} third-party domain(s) cited >= {min_citations} time(s) in the last {days} days where your brand is absent.",
        what_will_happen=[
            f"Create up to {len(rows)} outreach target record(s).",
            *([f"Top candidates: {', '.join(domains)}"] if domains else []),
        ],
        what_will_not_change=[
            "Will NOT draft pitches or send any emails.",
        ],
        counts={"targets_to_create": len(rows), "lookback_days": days, "min_citations": min_citations},
        estimated_api_calls=0,
        estimated_cost_usd=0.0,
        estimated_seconds=1,
        publishes_externally=False,
        reversible=True,
        reversibility_note="Outreach targets remain internal prospects until pitched & approved.",
    )


async def preview_outreach_draft_pitch(
    db: AsyncSession,
    client_id: UUID,
    target_id: UUID,
    *,
    pitch_type: str = "resource_addition",
) -> ActionPreviewPayload:
    row = (
        await db.execute(
            text(
                "SELECT d.domain, ot.contact_email FROM outreach_targets ot "
                "LEFT JOIN domains d ON d.id = ot.domain_id WHERE ot.id = :tid AND ot.client_id = :cid"
            ),
            {"tid": str(target_id), "cid": str(client_id)},
        )
    ).mappings().first()
    if not row:
        raise ValueError("Outreach target not found")

    domain = row["domain"] or "target domain"
    return ActionPreviewPayload(
        action_key="outreach.draft_pitch",
        title=f"Draft {pitch_type.replace('_', ' ')} pitch for {domain}",
        kind="DRAFT",
        summary=f"Generates a gated outreach message for {domain} and places it into pending approval.",
        what_will_happen=[
            f"Create 1 outreach_messages draft ({pitch_type.replace('_', ' ')}).",
            "Create 1 pending human approval gate (status: pending).",
        ],
        what_will_not_change=[
            "Will NOT send any email — sending stays locked until a human approves.",
        ],
        counts={"target_domain": domain, "messages_created": 1},
        estimated_api_calls=0,
        estimated_cost_usd=0.0,
        estimated_seconds=1,
        publishes_externally=False,
        reversible=True,
        reversibility_note="Draft remains internal until approved & explicitly dispatched.",
    )


async def preview_outreach_dispatch(
    db: AsyncSession,
    client_id: UUID,
    message_id: UUID,
) -> ActionPreviewPayload:
    row = (
        await db.execute(
            text(
                """
                SELECT om.subject, om.sent_at, a.status AS approval_status, d.domain, ot.contact_email
                FROM outreach_messages om
                LEFT JOIN approvals a ON a.id = om.approval_id
                LEFT JOIN outreach_targets ot ON ot.id = om.target_id
                LEFT JOIN domains d ON d.id = ot.domain_id
                WHERE om.id = :mid AND om.client_id = :cid
                """
            ),
            {"mid": str(message_id), "cid": str(client_id)},
        )
    ).mappings().first()
    if not row:
        raise ValueError("Outreach message not found")

    warnings: list[str] = []
    if row["approval_status"] != "approved":
        warnings.append(f"Blocked by approval gate: current status is '{row['approval_status'] or 'pending'}'.")
    if row["sent_at"] is not None:
        warnings.append("This message has already been dispatched.")

    recipient = row["contact_email"] or row["domain"] or "target contact"
    return ActionPreviewPayload(
        action_key="outreach.dispatch",
        title=f"Dispatch approved PR pitch to {recipient}",
        kind="DO",
        summary=f"Sends message \"{row['subject'] or 'Outreach Pitch'}\" to {recipient}.",
        what_will_happen=[
            f"Mark outreach message as sent and transition target {row['domain'] or ''} status to contacted.",
        ],
        what_will_not_change=[
            "Will NOT alter website content or visibility prompts.",
        ],
        counts={"recipient": recipient, "approval_status": str(row["approval_status"] or "pending")},
        estimated_api_calls=1,
        estimated_cost_usd=0.0,
        estimated_seconds=1,
        publishes_externally=True,
        publish_target_detail=f"External recipient: {recipient}",
        reversible=False,
        reversibility_note="Dispatched outreach cannot be unsent.",
        warnings=warnings,
    )


async def preview_publish_item(
    db: AsyncSession,
    client_id: UUID,
    item_id: UUID,
    *,
    target_id: UUID | None = None,
    post_status: str = "publish",
) -> ActionPreviewPayload:
    item = (
        await db.execute(
            text(
                """
                SELECT ci.id, ci.current_version_id, ci.publish_target_id, ci.status, cv.title
                FROM content_items ci
                LEFT JOIN content_versions cv ON cv.id = ci.current_version_id
                WHERE ci.id = :iid AND ci.client_id = :cid
                """
            ),
            {"iid": str(item_id), "cid": str(client_id)},
        )
    ).mappings().first()
    if not item:
        raise ValueError("Content item not found")

    appr = None
    if item["current_version_id"]:
        appr = (
            await db.execute(
                text(
                    "SELECT status FROM approvals WHERE client_id = :cid "
                    "AND subject_type IN ('version', 'content_version') AND subject_id = :vid "
                    "ORDER BY requested_at DESC LIMIT 1"
                ),
                {"cid": str(client_id), "vid": str(item["current_version_id"])},
            )
        ).first()
    appr_status = str(appr.status) if appr else "none"

    tid = str(target_id or item["publish_target_id"] or "")
    target_row = None
    if tid:
        target_row = (
            await db.execute(
                text("SELECT name, kind FROM publish_targets WHERE id = :tid AND client_id = :cid"),
                {"tid": tid, "cid": str(client_id)},
            )
        ).mappings().first()
    if not target_row:
        target_row = (
            await db.execute(
                text(
                    "SELECT name, kind FROM publish_targets WHERE client_id = :cid "
                    "ORDER BY is_default DESC, created_at ASC LIMIT 1"
                ),
                {"cid": str(client_id)},
            )
        ).mappings().first()

    target_desc = f"{target_row['name']} ({target_row['kind']})" if target_row else "Footnote Feeds (auto-default)"
    warnings: list[str] = []
    if appr_status != "approved":
        warnings.append(f"Blocked by approval gate: version approval status is '{appr_status}'.")

    return ActionPreviewPayload(
        action_key="content.publish",
        title=f"Publish \"{item['title'] or 'Content Item'}\"",
        kind="DO",
        summary=f"Publishes approved draft via {target_desc} with post status '{post_status}' and verifies live HTTP + JSON-LD.",
        what_will_happen=[
            f"Push article to {target_desc} (mode: {post_status}).",
            "Create a publications audit record and transition content status to published.",
            "Run live HTTP status, canonical tag, and Schema.org JSON-LD verification.",
        ],
        what_will_not_change=[
            "Does NOT alter earlier draft versions (preserved in version history).",
        ],
        counts={"approval_status": appr_status, "post_status": post_status, "target": target_desc},
        estimated_api_calls=2,
        estimated_cost_usd=0.0,
        estimated_seconds=4,
        publishes_externally=post_status == "publish",
        publish_target_detail=target_desc,
        reversible=True,
        reversibility_note="CMS draft/unpublish can still be done directly on the CMS target.",
        warnings=warnings,
    )


async def preview_generate_brief(db: AsyncSession, client_id: UUID, gap_id: UUID) -> ActionPreviewPayload:
    gap = (
        await db.execute(
            text(
                "SELECT g.gap_type, p.text AS prompt_text FROM gaps g "
                "LEFT JOIN prompts p ON p.id = g.prompt_id WHERE g.id = :gid AND g.client_id = :cid"
            ),
            {"gid": str(gap_id), "cid": str(client_id)},
        )
    ).mappings().first()
    if not gap:
        raise ValueError("Gap not found")
    return ActionPreviewPayload(
        action_key="content.generate_brief",
        title="Generate AI content brief from visibility gap",
        kind="DRAFT",
        summary=f"Creates a grounded brief & outline targeting prompt \"{(gap['prompt_text'] or 'gap')[:80]}\".",
        what_will_happen=[
            "Synthesize brief angle, structured outline, and grounded proof-point sources.",
            "Create 1 content_briefs row and open 1 pending approval gate.",
        ],
        what_will_not_change=[
            "Will NOT generate final prose yet or publish anything externally.",
        ],
        counts={"gap_type": str(gap["gap_type"]), "briefs_created": 1},
        estimated_api_calls=1,
        estimated_cost_usd=settings.llm_agent_brief_est_usd if (settings.openai_api_key or settings.gemini_api_key) else 0.0,
        estimated_seconds=4,
        publishes_externally=False,
        reversible=True,
        reversibility_note="Brief sits in pending approval and can be edited or rejected.",
    )


async def preview_generate_draft(
    db: AsyncSession,
    client_id: UUID,
    brief_id: UUID,
    *,
    item_id: UUID | None = None,
) -> ActionPreviewPayload:
    brief = (
        await db.execute(
            text("SELECT title FROM content_briefs WHERE id = :bid AND client_id = :cid"),
            {"bid": str(brief_id), "cid": str(client_id)},
        )
    ).mappings().first()
    if not brief:
        raise ValueError("Brief not found")
    return ActionPreviewPayload(
        action_key="content.generate_draft",
        title=f"Generate 3-pass AI draft for \"{brief['title'] or 'Brief'}\"",
        kind="DRAFT",
        summary="Runs Strategist -> Writer -> Editor passes grounded in Brand Memory to produce a draft version.",
        what_will_happen=[
            "Run 3 LLM drafting/editing passes using Brand Profile & memory chunks.",
            "Extract verifiable claims with sources into a new content_versions row.",
            "Open a pending human approval gate before publishing is allowed.",
        ],
        what_will_not_change=[
            "Will NOT publish to your CMS or alter existing published articles.",
        ],
        counts={"passes": 3, "content_item_mode": "new version" if item_id else "new item + v1"},
        estimated_api_calls=3,
        estimated_cost_usd=settings.llm_agent_draft_est_usd if (settings.openai_api_key or settings.gemini_api_key) else 0.0,
        estimated_seconds=12,
        publishes_externally=False,
        reversible=True,
        reversibility_note="Draft cannot publish without explicit human approval.",
    )


async def preview_research_generate(db: AsyncSession, client_id: UUID, *, limit: int = 20) -> ActionPreviewPayload:
    pending = int(
        (
            await db.execute(
                text("SELECT COUNT(*) FROM prompt_candidates WHERE client_id = :cid AND status = 'pending'"),
                {"cid": str(client_id)},
            )
        ).scalar()
        or 0
    )
    has_llm = bool(settings.openai_api_key or settings.gemini_api_key)
    return ActionPreviewPayload(
        action_key="research.generate",
        title=f"Find up to {limit} candidate buyer prompts",
        kind="DRAFT",
        summary="Proposes new buyer-intent prompt candidates into the pending review queue without tracking them automatically.",
        what_will_happen=[
            f"Analyze brand profile, competitors, personas, and memory chunks to propose up to {limit} prompts.",
            "Add novel suggestions to prompt_candidates (status: pending).",
        ],
        what_will_not_change=[
            "Nothing becomes an active tracked prompt until you explicitly click Accept.",
        ],
        counts={"max_candidates": limit, "current_pending": pending, "generator": "LLM" if has_llm else "templates"},
        estimated_api_calls=1 if has_llm else 0,
        estimated_cost_usd=settings.llm_agent_third_party_est_usd if has_llm else 0.0,
        estimated_seconds=4 if has_llm else 1,
        publishes_externally=False,
        reversible=True,
        reversibility_note="Pending candidates can be rejected without affecting tracked prompts.",
    )


async def preview_generate_memo(db: AsyncSession, client_id: UUID, *, period_days: int = 30) -> ActionPreviewPayload:
    memos_cnt = int(
        (await db.execute(text("SELECT COUNT(*) FROM memos WHERE client_id = :cid"), {"cid": str(client_id)})).scalar()
        or 0
    )
    return ActionPreviewPayload(
        action_key="memos.generate",
        title=f"Generate {period_days}-Day Executive Memo",
        kind="DRAFT",
        summary=f"Synthesizes the last {period_days} days of visibility, won gaps, and published work into a draft executive memo.",
        what_will_happen=[
            f"Aggregate {period_days}-day metrics and synthesize an executive summary.",
            "Create 1 draft memo (status: draft) for internal review before client release.",
        ],
        what_will_not_change=[
            "Will NOT publish to the Client Portal until an operator approves and explicitly publishes it.",
        ],
        counts={"period_days": period_days, "existing_memos": memos_cnt},
        estimated_api_calls=1,
        estimated_cost_usd=settings.llm_agent_memo_est_usd if (settings.openai_api_key or settings.gemini_api_key) else 0.0,
        estimated_seconds=4,
        publishes_externally=False,
        reversible=True,
        reversibility_note="Remains private draft until approved and published.",
    )


async def preview_third_party_draft(db: AsyncSession, client_id: UUID, task_id: UUID) -> ActionPreviewPayload:
    row = (
        await db.execute(
            text("SELECT platform, thread_title FROM third_party_tasks WHERE id = :tid AND client_id = :cid"),
            {"tid": str(task_id), "cid": str(client_id)},
        )
    ).mappings().first()
    if not row:
        raise ValueError("Task not found")
    return ActionPreviewPayload(
        action_key="third_party.draft",
        title=f"Draft value-first {row['platform']} reply",
        kind="DRAFT",
        summary=f"Generates a non-promotional reply draft for \"{row['thread_title'] or 'thread'}\".",
        what_will_happen=[
            "Write grounded draft text into third_party_tasks.draft and move status to drafting.",
        ],
        what_will_not_change=[
            "Will NOT post anything automatically to Reddit, Quora, or Hacker News — a human posts manually.",
        ],
        counts={"platform": str(row["platform"])},
        estimated_api_calls=0,
        estimated_cost_usd=0.0,
        estimated_seconds=1,
        publishes_externally=False,
        reversible=True,
        reversibility_note="Draft text can be edited or regenerated before manual posting.",
    )


async def preview_search_sync(db: AsyncSession, client_id: UUID, *, days: int = 14) -> ActionPreviewPayload:
    import math
    from datetime import UTC, datetime, timedelta

    c_row = (
        await db.execute(
            text("SELECT is_demo FROM clients WHERE id = CAST(:cid AS uuid)"),
            {"cid": str(client_id)},
        )
    ).first()
    is_demo = bool(c_row[0]) if c_row else False

    integ = (
        await db.execute(
            text("""
                SELECT provider, status, auth_mode, account_ref, is_synthetic
                FROM integrations
                WHERE client_id = CAST(:cid AS uuid) AND provider IN ('gsc', 'ga4')
            """),
            {"cid": str(client_id)},
        )
    ).mappings().all()

    real_provs = [
        r for r in integ
        if r["account_ref"]
        and not str(r["account_ref"]).startswith(("demo_", "mock_"))
        and str(r["account_ref"]) != "demo-seeded"
        and str(r["auth_mode"] or "") in ("service_account", "oauth")
        and not bool(r["is_synthetic"])
    ]
    gsc_real = any(r["provider"] == "gsc" for r in real_provs)
    ga4_real = any(r["provider"] == "ga4" for r in real_provs)
    has_real = gsc_real or ga4_real

    today = datetime.now(UTC).date()
    date_from = (today - timedelta(days=max(1, days))).isoformat()
    date_to = (today - timedelta(days=1)).isoformat()

    expected_calls = 0
    if gsc_real:
        expected_calls += 1 + math.ceil(max(1, days) / 14)
    if ga4_real:
        expected_calls += 1

    if has_real:
        modes = sorted({str(r["auth_mode"]) for r in real_provs})
        source_mode = f"Live Google ({', '.join(modes)})"
        summary = (
            f"Fetches live Google Search Console & GA4 telemetry for {date_from} to {date_to} ({days} days) "
            f"with is_synthetic=false."
        )
        warnings: list[str] = []
    elif is_demo:
        source_mode = "Synthetic Demo Seed (is_demo=true)"
        summary = (
            f"No live Google property connected — populates labelled synthetic demo GSC & GA4 rows for "
            f"{date_from} to {date_to} ({days} days)."
        )
        warnings = ["Data will be marked is_synthetic=true (Demo only)."]
    else:
        source_mode = "Not Connected"
        summary = (
            f"No Google Search Console or GA4 property connected for {date_from} to {date_to}. "
            "Connect Google credentials and select a property in Website Setup first."
        )
        warnings = ["Real websites never write synthetic search data. Connect Google in Website Setup first."]

    return ActionPreviewPayload(
        action_key="analytics.search_sync",
        title=f"Sync {days}d Google Search Console & GA4 ({date_from} to {date_to})",
        kind="DO",
        summary=summary,
        what_will_happen=[
            f"Date window: {date_from} to {date_to} ({days} days).",
            f"Expected Google API calls: {expected_calls} (GSC={1 + math.ceil(days / 14) if gsc_real else 0}, GA4={1 if ga4_real else 0}).",
            "Idempotent upsert across gsc_daily, gsc_query_daily (capped per day), and ga4_daily.",
            "Record server-side receipt with row counts and errors (is_synthetic=false)." if has_real or not is_demo else "Write labelled demo rows (is_synthetic=true).",
        ],
        what_will_not_change=[
            "Will NOT modify AI engine answers, prompts, or brand visibility calculations.",
        ],
        counts={
            "days": days,
            "date_from": date_from,
            "date_to": date_to,
            "expected_api_calls": expected_calls,
            "source_mode": source_mode,
        },
        estimated_api_calls=expected_calls,
        estimated_cost_usd=0.0,
        estimated_seconds=max(2, expected_calls),
        publishes_externally=False,
        reversible=True,
        reversibility_note="Data can be re-synced idempotently at any time without duplicate rows.",
        warnings=warnings,
    )


async def preview_ga4_test(
    db: AsyncSession, client_id: UUID, *, property_id: str | None = None
) -> ActionPreviewPayload:
    row = (
        await db.execute(
            text("""
                SELECT account_ref, auth_mode, service_account_email
                FROM integrations
                WHERE client_id = CAST(:cid AS uuid) AND provider = 'ga4'
            """),
            {"cid": str(client_id)},
        )
    ).first()
    target_prop = (property_id or (str(row[0]) if row and row[0] else "")).strip() or "auto-discover"
    auth_mode = str(row[1]) if row and row[1] else "service_account / oauth"
    return ActionPreviewPayload(
        action_key="integrations.test_ga4",
        title="Test GA4 Access & Diagnose Property",
        kind="DO",
        summary=(
            f"Runs up to 2 read-only Google Analytics diagnostic calls ({auth_mode}) "
            f"against '{target_prop}' to check API enablement, property ID format, and Viewer permissions."
        ),
        what_will_happen=[
            "Verify Google credentials / mint read-only access token.",
            "Validate GA4 Property ID format (numeric Property ID vs G- Measurement ID).",
            "Call GA4 Admin API accountSummaries (list properties) and Data API :runReport (1-day probe).",
            "Persist a diagnostic receipt with exact pass/fail checks and remediation links.",
        ],
        what_will_not_change=[
            "Will NOT modify your Google Search Console sync, AI answers, or GA4 property settings.",
            "Will NOT write synthetic or demo data.",
        ],
        counts={"property_id": target_prop, "checks": 4, "auth_mode": auth_mode},
        estimated_api_calls=2,
        estimated_cost_usd=0.0,
        estimated_seconds=2,
        publishes_externally=False,
        reversible=True,
        reversibility_note="Diagnostic probe is strictly read-only and leaves synced telemetry untouched.",
    )
