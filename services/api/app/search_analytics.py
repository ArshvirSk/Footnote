"""Search Analytics & AI Referral Attribution Engine for Google Search Console and GA4.

Implements real Search Console & GA4 telemetry sync, idempotent upserts,
quota-aware backfill + incremental sync, editable AI referral rules backed by
the ``ai_referral_daily`` Postgres view, and strict demo-only synthetic guards.
"""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field
from services.api.app.config import settings
from services.api.app.google_client import (
    TESTING_MODE_EXPIRE_NOTE,
    GoogleAPIClient,
    GoogleCredentialProvider,
    GoogleIntegrationError,
    GooglePermissionDeniedError,
    GoogleReconnectRequiredError,
    classify_ga4_error,
    validate_ga4_property_id_format,
)
from services.api.app.logging import get_logger
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

logger = get_logger(__name__)

# Default regex patterns identifying generative AI referrals (mirrors 0017 migration seeds)
AI_REFERRAL_SOURCES: dict[str, str] = {
    "chatgpt": r"(chatgpt\.com|chat\.openai\.com|ios\.chatgpt\.com|android\.chatgpt\.com)",
    "perplexity": r"(perplexity\.ai|pplx\.ai)",
    "gemini": r"(gemini\.google\.com|bard\.google\.com)",
    "claude": r"(claude\.ai)",
    "grok": r"(grok\.com|x\.ai)",
    "copilot": r"(copilot\.microsoft\.com|bing\.com/chat)",
    "you": r"(you\.com)",
}

AI_REFERRAL_COMPILED = {
    engine: re.compile(pattern, re.IGNORECASE)
    for engine, pattern in AI_REFERRAL_SOURCES.items()
}

UNDERCOUNT_DISCLOSURE = (
    "AI referral traffic is significantly undercounted (typically 40-70%) because mobile in-app browsers, "
    "privacy-preserving redirects, and cross-origin transitions strip HTTP referrer headers, and many users "
    "copy/type answers directly without clicking tracked links."
)


def classify_ai_referrer(
    source_domain: str,
    rules: dict[str, str] | list[tuple[str, str]] | None = None,
) -> str | None:
    """Classify incoming referrer source into a normalized AI engine name."""
    clean_source = source_domain.strip().lower()
    if not clean_source:
        return None
    if rules is None:
        for engine_name, regex in AI_REFERRAL_COMPILED.items():
            if regex.search(clean_source):
                return engine_name
        return None
    pairs = list(rules.items()) if isinstance(rules, dict) else list(rules)
    for engine_name, pattern in pairs:
        try:
            if re.search(pattern, clean_source, re.IGNORECASE):
                return engine_name
        except re.error:
            continue
    return None


class SearchSummary(BaseModel):
    client_id: str
    days: int
    date_from: str = ""
    date_to: str = ""
    # Connection state
    connected: bool = False
    gsc_connected: bool = False
    ga4_connected: bool = False
    # GSC metrics
    total_clicks: int = 0
    total_impressions: int = 0
    average_ctr: float = 0.0
    average_position: float = 0.0
    total_aio_impressions: int = 0
    # GA4 metrics
    total_sessions: int = 0
    total_ai_sessions: int = 0
    ai_session_share_pct: float = 0.0
    ai_engaged_sessions: int = 0
    ai_conversions: int = 0
    estimated_referral_value_usd: float = 0.0
    # Metadata & disclaimer
    is_synthetic: bool = False
    data_source: str = "not_connected"  # "live_google" | "demo_seed" | "not_connected"
    attribution_disclaimer: str = UNDERCOUNT_DISCLOSURE


class SearchTimeseriesPoint(BaseModel):
    day: str
    clicks: int = 0
    impressions: int = 0
    aio_impressions: int = 0
    ai_sessions: int = 0
    total_sessions: int = 0
    published_count: int = 0
    published_titles: list[str] = Field(default_factory=list)


class AIReferrerBreakdown(BaseModel):
    source: str
    engine: str
    sessions: int = 0
    engaged_sessions: int = 0
    conversions: int = 0
    share_of_ai_pct: float = 0.0


class TopSearchQuery(BaseModel):
    query: str
    page: str | None = None
    clicks: int = 0
    impressions: int = 0
    position: float = 0.0
    is_tracked_prompt: bool = False
    prompt_id: str | None = None


class AIReferralRuleItem(BaseModel):
    id: str
    client_id: str | None = None
    engine: str
    pattern: str
    is_enabled: bool = True
    is_override: bool = False


async def _get_client_demo_and_integration_state(
    db: AsyncSession, client_id: UUID
) -> tuple[bool, bool, bool, bool]:
    """Return ``(is_demo, gsc_connected, ga4_connected, has_real_data)``."""
    c_row = (
        await db.execute(
            text("SELECT is_demo FROM clients WHERE id = CAST(:cid AS uuid)"),
            {"cid": str(client_id)},
        )
    ).first()
    is_demo = bool(c_row[0]) if c_row else False

    integ_rows = (
        await db.execute(
            text("""
                SELECT provider, account_ref, status, auth_mode, is_synthetic
                FROM integrations
                WHERE client_id = CAST(:cid AS uuid) AND provider IN ('gsc', 'ga4')
            """),
            {"cid": str(client_id)},
        )
    ).fetchall()

    gsc_real = False
    ga4_real = False
    for r in integ_rows:
        prov = str(r[0])
        acc = str(r[1] or "")
        st = str(r[2] or "")
        amode = str(r[3] or "oauth")
        is_syn = bool(r[4])
        is_valid_real = (
            st == "active"
            and bool(acc)
            and not acc.startswith("demo_")
            and not acc.startswith("mock_")
            and acc != "demo-seeded"
            and amode in ("service_account", "oauth")
            and not is_syn
        )
        if prov == "gsc" and is_valid_real:
            gsc_real = True
        elif prov == "ga4" and is_valid_real:
            ga4_real = True

    real_rows = (
        await db.execute(
            text("""
                SELECT
                    EXISTS (SELECT 1 FROM gsc_daily WHERE client_id = CAST(:cid AS uuid) AND is_synthetic = false)
                    OR EXISTS (SELECT 1 FROM ga4_daily WHERE client_id = CAST(:cid AS uuid) AND is_synthetic = false)
            """),
            {"cid": str(client_id)},
        )
    ).scalar()

    return is_demo, gsc_real, ga4_real, bool(real_rows)


async def archive_synthetic_search_rows(
    db: AsyncSession,
    client_id: UUID,
    *,
    reason: str = "Soft-archived synthetic search telemetry on non-demo website",
) -> dict[str, Any]:
    """Soft-archive any synthetic search rows on a non-demo client and emit a receipt."""
    c_row = (
        await db.execute(
            text("SELECT is_demo, org_id FROM clients WHERE id = CAST(:cid AS uuid)"),
            {"cid": str(client_id)},
        )
    ).first()
    if c_row is None or bool(c_row[0]):
        return {
            "archived_gsc_daily": 0,
            "archived_gsc_query_daily": 0,
            "archived_ga4_daily": 0,
            "disabled_demo_integrations": 0,
            "receipt_id": None,
        }

    cid_str = str(client_id)
    now_ts = datetime.now(UTC)

    gsc_res = await db.execute(
        text("""
            WITH moved AS (
                DELETE FROM gsc_daily
                WHERE client_id = CAST(:cid AS uuid) AND is_synthetic = true
                RETURNING *
            )
            INSERT INTO archived_synthetic_gsc_daily
            SELECT m.*, :ts, :reason FROM moved m
        """),
        {"cid": cid_str, "ts": now_ts, "reason": reason},
    )
    archived_gsc = int(getattr(gsc_res, "rowcount", 0) or 0)

    q_res = await db.execute(
        text("""
            WITH moved AS (
                DELETE FROM gsc_query_daily
                WHERE client_id = CAST(:cid AS uuid) AND is_synthetic = true
                RETURNING *
            )
            INSERT INTO archived_synthetic_gsc_query_daily
            SELECT m.*, :ts, :reason FROM moved m
        """),
        {"cid": cid_str, "ts": now_ts, "reason": reason},
    )
    archived_q = int(getattr(q_res, "rowcount", 0) or 0)

    ga4_res = await db.execute(
        text("""
            WITH moved AS (
                DELETE FROM ga4_daily
                WHERE client_id = CAST(:cid AS uuid) AND is_synthetic = true
                RETURNING *
            )
            INSERT INTO archived_synthetic_ga4_daily
            SELECT m.*, :ts, :reason FROM moved m
        """),
        {"cid": cid_str, "ts": now_ts, "reason": reason},
    )
    archived_ga4 = int(getattr(ga4_res, "rowcount", 0) or 0)

    int_res = await db.execute(
        text("""
            UPDATE integrations
            SET status = 'disconnected',
                auth_status = 'disconnected',
                sync_status = 'idle',
                sync_error = NULL,
                account_ref = NULL,
                account_label = NULL,
                tokens_enc = NULL,
                is_synthetic = false
            WHERE client_id = CAST(:cid AS uuid)
              AND provider IN ('gsc', 'ga4')
              AND (
                is_synthetic = true
                OR auth_mode = 'demo'
                OR COALESCE(account_ref, '') LIKE 'demo_%'
                OR COALESCE(account_ref, '') LIKE 'mock_%'
                OR COALESCE(account_ref, '') = 'demo-seeded'
              )
        """),
        {"cid": cid_str},
    )
    disabled_int = int(getattr(int_res, "rowcount", 0) or 0)

    receipt_id: str | None = None
    if archived_gsc or archived_q or archived_ga4 or disabled_int:
        summary = {
            "reason": reason,
            "archived_gsc_daily": archived_gsc,
            "archived_gsc_query_daily": archived_q,
            "archived_ga4_daily": archived_ga4,
            "disabled_demo_integrations": disabled_int,
        }
        rec_row = (
            await db.execute(
                text("""
                    INSERT INTO archived_synthetic_search_receipts (
                        client_id, archived_gsc_daily, archived_gsc_query_daily,
                        archived_ga4_daily, disabled_demo_integrations, summary
                    )
                    VALUES (CAST(:cid AS uuid), :g, :q, :ga, :di, CAST(:sum AS jsonb))
                    RETURNING id::text
                """),
                {
                    "cid": cid_str,
                    "g": archived_gsc,
                    "q": archived_q,
                    "ga": archived_ga4,
                    "di": disabled_int,
                    "sum": json.dumps(summary),
                },
            )
        ).first()
        receipt_id = str(rec_row[0]) if rec_row else None

        await db.execute(
            text("""
                INSERT INTO audit_log (org_id, action, entity, entity_id, meta)
                VALUES (CAST(:oid AS uuid), 'search.synthetic_archived', 'client', CAST(:cid AS uuid), CAST(:det AS jsonb))
            """),
            {"oid": str(c_row[1]), "cid": cid_str, "det": json.dumps({**summary, "receipt_id": receipt_id})},
        )

    return {
        "archived_gsc_daily": archived_gsc,
        "archived_gsc_query_daily": archived_q,
        "archived_ga4_daily": archived_ga4,
        "disabled_demo_integrations": disabled_int,
        "receipt_id": receipt_id,
    }


async def list_ai_referral_rules(db: AsyncSession, client_id: UUID) -> list[AIReferralRuleItem]:
    """List effective AI referral detection rules (client overrides + global defaults)."""
    rows = (
        await db.execute(
            text("""
                SELECT DISTINCT ON (engine)
                    id::text, client_id::text, engine, pattern, is_enabled,
                    (client_id IS NOT NULL) AS is_override
                FROM ai_referral_rules
                WHERE client_id = CAST(:cid AS uuid) OR client_id IS NULL
                ORDER BY engine ASC, (client_id IS NOT NULL) DESC
            """),
            {"cid": str(client_id)},
        )
    ).fetchall()
    return [
        AIReferralRuleItem(
            id=str(r[0]),
            client_id=str(r[1]) if r[1] else None,
            engine=str(r[2]),
            pattern=str(r[3]),
            is_enabled=bool(r[4]),
            is_override=bool(r[5]),
        )
        for r in rows
    ]


async def upsert_ai_referral_rule(
    db: AsyncSession,
    client_id: UUID,
    *,
    engine: str,
    pattern: str,
    is_enabled: bool = True,
) -> AIReferralRuleItem:
    """Create or update a client-specific AI referral regex rule after syntax checks."""
    clean_engine = re.sub(r"[^a-z0-9_-]", "", engine.strip().lower())
    clean_pattern = pattern.strip()
    if not clean_engine or not clean_pattern:
        raise ValueError("Engine name and regex pattern are required.")
    try:
        re.compile(clean_pattern, re.IGNORECASE)
        await db.execute(text("SELECT '' ~* :pat"), {"pat": clean_pattern})
    except Exception as exc:
        raise ValueError(f"Invalid regular expression: {exc}") from exc

    row = (
        await db.execute(
            text("""
                INSERT INTO ai_referral_rules (client_id, engine, pattern, is_enabled, updated_at)
                VALUES (CAST(:cid AS uuid), :eng, :pat, :en, now())
                ON CONFLICT (client_id, engine) WHERE client_id IS NOT NULL
                DO UPDATE SET
                    pattern = EXCLUDED.pattern,
                    is_enabled = EXCLUDED.is_enabled,
                    updated_at = now()
                RETURNING id::text, client_id::text, engine, pattern, is_enabled
            """),
            {"cid": str(client_id), "eng": clean_engine, "pat": clean_pattern, "en": is_enabled},
        )
    ).first()
    if not row:
        raise RuntimeError("Failed to save AI referral rule.")
    return AIReferralRuleItem(
        id=str(row[0]),
        client_id=str(row[1]),
        engine=str(row[2]),
        pattern=str(row[3]),
        is_enabled=bool(row[4]),
        is_override=True,
    )


async def delete_ai_referral_rule(db: AsyncSession, client_id: UUID, rule_id: UUID) -> bool:
    """Remove a client-specific AI referral override (falling back to global default if any)."""
    res = await db.execute(
        text("""
            DELETE FROM ai_referral_rules
            WHERE id = CAST(:rid AS uuid) AND client_id = CAST(:cid AS uuid)
        """),
        {"rid": str(rule_id), "cid": str(client_id)},
    )
    return int(getattr(res, "rowcount", 0) or 0) > 0


async def get_search_summary(
    db: AsyncSession,
    client_id: UUID,
    days: int = 30,
) -> SearchSummary:
    """Compute GSC + GA4 + AI referral summary metrics strictly separating real vs demo."""
    end_day = datetime.now(UTC).date() - timedelta(days=1)
    start_day = datetime.now(UTC).date() - timedelta(days=days)
    is_demo, gsc_conn, ga4_conn, has_real = await _get_client_demo_and_integration_state(db, client_id)

    # On non-demo clients, strictly read non-synthetic rows only
    synthetic_filter = "" if is_demo else "AND is_synthetic = false"

    gsc_stmt = text(f"""
        SELECT
            COALESCE(SUM(clicks), 0) AS total_clicks,
            COALESCE(SUM(impressions), 0) AS total_impressions,
            COALESCE(AVG(ctr), 0.0) AS avg_ctr,
            COALESCE(AVG(position), 0.0) AS avg_pos,
            COALESCE(SUM(aio_impressions), 0) AS total_aio
        FROM gsc_daily
        WHERE client_id = CAST(:cid AS uuid)
          AND day >= :start_day
          {synthetic_filter}
    """)
    gsc_res = (await db.execute(gsc_stmt, {"cid": str(client_id), "start_day": start_day})).fetchone()

    total_clicks = int(gsc_res[0]) if gsc_res else 0
    total_impressions = int(gsc_res[1]) if gsc_res else 0
    avg_ctr = float(gsc_res[2]) if gsc_res else 0.0
    avg_pos = float(gsc_res[3]) if gsc_res else 0.0
    total_aio = int(gsc_res[4]) if gsc_res else 0

    ga4_total_row = (
        await db.execute(
            text(f"""
                SELECT COALESCE(SUM(sessions), 0)
                FROM ga4_daily
                WHERE client_id = CAST(:cid AS uuid) AND day >= :start_day
                {synthetic_filter}
            """),
            {"cid": str(client_id), "start_day": start_day},
        )
    ).scalar()
    total_sessions = int(ga4_total_row or 0)

    ai_row = (
        await db.execute(
            text(f"""
                SELECT
                    COALESCE(SUM(sessions), 0),
                    COALESCE(SUM(engaged_sessions), 0),
                    COALESCE(SUM(conversions), 0)
                FROM ai_referral_daily
                WHERE client_id = CAST(:cid AS uuid) AND day >= :start_day
                {synthetic_filter}
            """),
            {"cid": str(client_id), "start_day": start_day},
        )
    ).first()
    total_ai_sessions = int(ai_row[0]) if ai_row else 0
    ai_engaged = int(ai_row[1]) if ai_row else 0
    ai_conversions = int(ai_row[2]) if ai_row else 0

    ai_share_pct = round((total_ai_sessions / total_sessions) * 100.0, 2) if total_sessions > 0 else 0.0
    connected = gsc_conn or ga4_conn or has_real

    if connected:
        data_source = "live_google"
        is_synthetic = False
    elif is_demo and (total_clicks > 0 or total_sessions > 0 or total_impressions > 0):
        data_source = "demo_seed"
        is_synthetic = True
    else:
        data_source = "not_connected"
        is_synthetic = is_demo

    estimated_val = round(total_ai_sessions * 3.50 + ai_conversions * 45.0, 2) if is_synthetic else 0.0

    return SearchSummary(
        client_id=str(client_id),
        days=days,
        date_from=start_day.isoformat(),
        date_to=end_day.isoformat(),
        connected=connected,
        gsc_connected=gsc_conn,
        ga4_connected=ga4_conn,
        total_clicks=total_clicks,
        total_impressions=total_impressions,
        average_ctr=round(avg_ctr, 4),
        average_position=round(avg_pos, 1),
        total_aio_impressions=total_aio,
        total_sessions=total_sessions,
        total_ai_sessions=total_ai_sessions,
        ai_session_share_pct=ai_share_pct,
        ai_engaged_sessions=ai_engaged,
        ai_conversions=ai_conversions,
        estimated_referral_value_usd=estimated_val,
        is_synthetic=is_synthetic,
        data_source=data_source,
        attribution_disclaimer=UNDERCOUNT_DISCLOSURE,
    )


async def get_search_timeseries(
    db: AsyncSession,
    client_id: UUID,
    days: int = 30,
) -> list[SearchTimeseriesPoint]:
    """Retrieve daily time-series combining GSC metrics, GA4 AI sessions, and publish markers."""
    start_day = (datetime.now(UTC) - timedelta(days=days)).date()
    is_demo, gsc_conn, ga4_conn, has_real = await _get_client_demo_and_integration_state(db, client_id)

    if not is_demo and not (gsc_conn or ga4_conn or has_real):
        return []

    synthetic_filter = "" if is_demo else "AND is_synthetic = false"

    stmt = text(f"""
        WITH days_series AS (
            SELECT generate_series(
                CAST(:start_day AS date),
                CURRENT_DATE - INTERVAL '1 day',
                '1 day'::interval
            )::date AS day
        ),
        gsc AS (
            SELECT day, clicks, impressions, aio_impressions
            FROM gsc_daily
            WHERE client_id = CAST(:cid AS uuid) AND day >= :start_day {synthetic_filter}
        ),
        ga4_all AS (
            SELECT day, SUM(sessions) AS total_sessions
            FROM ga4_daily
            WHERE client_id = CAST(:cid AS uuid) AND day >= :start_day {synthetic_filter}
            GROUP BY day
        ),
        ga4_ai AS (
            SELECT day, SUM(sessions) AS ai_sessions
            FROM ai_referral_daily
            WHERE client_id = CAST(:cid AS uuid) AND day >= :start_day {synthetic_filter}
            GROUP BY day
        ),
        pubs AS (
            SELECT
                (ci.published_at AT TIME ZONE 'UTC')::date AS day,
                COUNT(*) AS published_count,
                array_agg(COALESCE(cv.title, ci.slug, 'Published Article')) AS published_titles
            FROM content_items ci
            LEFT JOIN content_versions cv ON cv.id = ci.current_version_id
            WHERE ci.client_id = CAST(:cid AS uuid)
              AND ci.status = 'published'
              AND ci.published_at IS NOT NULL
              AND (ci.published_at AT TIME ZONE 'UTC')::date >= :start_day
            GROUP BY (ci.published_at AT TIME ZONE 'UTC')::date
        )
        SELECT
            d.day::text,
            COALESCE(g.clicks, 0) AS clicks,
            COALESCE(g.impressions, 0) AS impressions,
            COALESCE(g.aio_impressions, 0) AS aio_impressions,
            COALESCE(ai.ai_sessions, 0) AS ai_sessions,
            COALESCE(ga.total_sessions, 0) AS total_sessions,
            COALESCE(p.published_count, 0) AS published_count,
            COALESCE(p.published_titles, ARRAY[]::text[]) AS published_titles
        FROM days_series d
        LEFT JOIN gsc g ON d.day = g.day
        LEFT JOIN ga4_all ga ON d.day = ga.day
        LEFT JOIN ga4_ai ai ON d.day = ai.day
        LEFT JOIN pubs p ON d.day = p.day
        ORDER BY d.day ASC
    """)
    rows = (await db.execute(stmt, {"cid": str(client_id), "start_day": start_day})).fetchall()

    return [
        SearchTimeseriesPoint(
            day=str(r[0]),
            clicks=int(r[1]),
            impressions=int(r[2]),
            aio_impressions=int(r[3]),
            ai_sessions=int(r[4]),
            total_sessions=int(r[5]),
            published_count=int(r[6]),
            published_titles=[str(t) for t in (r[7] or [])],
        )
        for r in rows
    ]


async def get_ai_referral_breakdown(
    db: AsyncSession,
    client_id: UUID,
    days: int = 30,
) -> list[AIReferrerBreakdown]:
    """Breakdown of incoming AI traffic from ``ai_referral_daily`` view."""
    start_day = (datetime.now(UTC) - timedelta(days=days)).date()
    is_demo, _, _, _ = await _get_client_demo_and_integration_state(db, client_id)
    synthetic_filter = "" if is_demo else "AND is_synthetic = false"

    stmt = text(f"""
        SELECT
            source,
            engine,
            SUM(sessions) AS sessions,
            SUM(engaged_sessions) AS engaged,
            SUM(conversions) AS convs
        FROM ai_referral_daily
        WHERE client_id = CAST(:cid AS uuid)
          AND day >= :start_day
          {synthetic_filter}
        GROUP BY source, engine
        ORDER BY sessions DESC, source ASC
    """)
    rows = (await db.execute(stmt, {"cid": str(client_id), "start_day": start_day})).fetchall()

    total_ai_sess = sum(int(r[2]) for r in rows)
    return [
        AIReferrerBreakdown(
            source=str(r[0]),
            engine=str(r[1]),
            sessions=int(r[2]),
            engaged_sessions=int(r[3]),
            conversions=int(r[4]),
            share_of_ai_pct=round((int(r[2]) / total_ai_sess) * 100.0, 1) if total_ai_sess > 0 else 0.0,
        )
        for r in rows
    ]


async def get_top_search_queries(
    db: AsyncSession,
    client_id: UUID,
    days: int = 30,
    limit: int = 25,
) -> list[TopSearchQuery]:
    """Retrieve top organic queries with active prompt set correlation."""
    start_day = (datetime.now(UTC) - timedelta(days=days)).date()
    is_demo, _, _, _ = await _get_client_demo_and_integration_state(db, client_id)
    synthetic_filter = "" if is_demo else "AND is_synthetic = false"

    stmt = text(f"""
        WITH q_agg AS (
            SELECT
                query,
                MAX(page) AS page,
                SUM(clicks) AS clicks,
                SUM(impressions) AS impressions,
                AVG(position) AS position
            FROM gsc_query_daily
            WHERE client_id = CAST(:cid AS uuid)
              AND day >= :start_day
              {synthetic_filter}
            GROUP BY query
            ORDER BY clicks DESC, impressions DESC
            LIMIT :lim
        )
        SELECT
            q.query,
            q.page,
            q.clicks,
            q.impressions,
            q.position,
            p.id AS prompt_id
        FROM q_agg q
        LEFT JOIN prompts p
          ON p.client_id = CAST(:cid AS uuid)
         AND LOWER(TRIM(p.text)) = LOWER(TRIM(q.query))
         AND p.retired_at IS NULL
        ORDER BY q.clicks DESC, q.impressions DESC
    """)
    rows = (
        await db.execute(
            stmt,
            {"cid": str(client_id), "start_day": start_day, "lim": limit},
        )
    ).fetchall()

    return [
        TopSearchQuery(
            query=str(r[0]),
            page=str(r[1]) if r[1] else None,
            clicks=int(r[2]),
            impressions=int(r[3]),
            position=round(float(r[4]), 1),
            is_tracked_prompt=r[5] is not None,
            prompt_id=str(r[5]) if r[5] else None,
        )
        for r in rows
    ]


async def seed_demo_client_search_data(
    db: AsyncSession,
    client_id: UUID,
    days: int = 14,
) -> dict[str, Any]:
    """Populate synthetic demo GSC/GA4 telemetry strictly on ``is_demo = true`` websites."""
    c_row = (
        await db.execute(
            text("SELECT is_demo, org_id FROM clients WHERE id = CAST(:cid AS uuid)"),
            {"cid": str(client_id)},
        )
    ).first()
    if c_row is None:
        raise ValueError("Website not found.")
    if not bool(c_row[0]):
        raise ValueError(
            "Synthetic GSC/GA4 telemetry is strictly allowed only on demo websites (is_demo=true)."
        )

    today = datetime.now(UTC).date()
    prompts_res = await db.execute(
        text("SELECT text FROM prompts WHERE client_id = CAST(:cid AS uuid) LIMIT 10"),
        {"cid": str(client_id)},
    )
    prompt_texts = [r[0] for r in prompts_res.fetchall()] or [
        "Best enterprise AI SEO platform",
        "How to rank in ChatGPT answers",
        "Perplexity AI citation optimization",
        "AEO agency comparison 2026",
    ]

    for d in range(1, days + 1):
        target_day = today - timedelta(days=d)
        clicks = 40 + (d * 7) % 65
        impressions = clicks * 14 + 180
        aio_impressions = int(impressions * 0.28)
        ctr = round(clicks / impressions, 4)
        pos = round(8.5 - (d % 4) * 0.6, 1)

        await db.execute(
            text("""
                INSERT INTO gsc_daily (client_id, day, clicks, impressions, ctr, position, aio_impressions, is_synthetic)
                VALUES (CAST(:cid AS uuid), :day, :clicks, :impr, :ctr, :pos, :aio, true)
                ON CONFLICT (client_id, day) DO UPDATE SET
                    clicks = EXCLUDED.clicks,
                    impressions = EXCLUDED.impressions,
                    aio_impressions = EXCLUDED.aio_impressions,
                    is_synthetic = true
            """),
            {"cid": str(client_id), "day": target_day, "clicks": clicks, "impr": impressions, "ctr": ctr, "pos": pos, "aio": aio_impressions},
        )

        for p_idx, q_text in enumerate(prompt_texts[:4]):
            q_clicks = max(1, clicks // (p_idx + 2))
            q_impr = q_clicks * 12 + 50
            await db.execute(
                text("""
                    INSERT INTO gsc_query_daily (client_id, day, query, page, clicks, impressions, position, is_synthetic)
                    VALUES (CAST(:cid AS uuid), :day, :q, '/blog/ai-search-guide', :clicks, :impr, 6.2, true)
                    ON CONFLICT (client_id, day, query, page) DO UPDATE SET
                        clicks = EXCLUDED.clicks,
                        impressions = EXCLUDED.impressions,
                        is_synthetic = true
                """),
                {"cid": str(client_id), "day": target_day, "q": q_text, "clicks": q_clicks, "impr": q_impr},
            )

    ai_sources = [
        ("chatgpt.com", 25, 18, 2),
        ("perplexity.ai", 15, 12, 1),
        ("gemini.google.com", 8, 6, 0),
        ("claude.ai", 6, 5, 0),
        ("google.com", 80, 50, 4),
        ("direct", 40, 20, 1),
    ]
    for d in range(1, days + 1):
        target_day = today - timedelta(days=d)
        for src, sess, eng, conv in ai_sources:
            await db.execute(
                text("""
                    INSERT INTO ga4_daily (client_id, day, source, medium, sessions, engaged_sessions, conversions, is_synthetic)
                    VALUES (CAST(:cid AS uuid), :day, :src, 'referral', :sess, :eng, :conv, true)
                    ON CONFLICT (client_id, day, source, medium) DO UPDATE SET
                        sessions = EXCLUDED.sessions,
                        engaged_sessions = EXCLUDED.engaged_sessions,
                        conversions = EXCLUDED.conversions,
                        is_synthetic = true
                """),
                {"cid": str(client_id), "day": target_day, "src": src, "sess": sess, "eng": eng, "conv": conv},
            )

    now_ts = datetime.now(UTC)
    await db.execute(
        text("""
            UPDATE integrations
            SET status = 'active',
                auth_mode = 'demo',
                auth_status = 'connected',
                sync_status = 'completed',
                last_synced_at = :now_ts,
                sync_error = NULL,
                is_synthetic = true
            WHERE client_id = CAST(:cid AS uuid) AND provider IN ('gsc', 'ga4')
        """),
        {"cid": str(client_id), "now_ts": now_ts},
    )

    gsc_queries_per_day = min(4, len(prompt_texts))
    gsc_rows_synced = days * (1 + gsc_queries_per_day)
    ga4_rows_synced = days * len(ai_sources)
    date_from = (today - timedelta(days=days)).isoformat()
    date_to = (today - timedelta(days=1)).isoformat()

    return {
        "status": "completed",
        "client_id": str(client_id),
        "synced_days": days,
        "date_from": date_from,
        "date_to": date_to,
        "gsc_daily_rows": days,
        "gsc_query_rows": days * gsc_queries_per_day,
        "ga4_rows": ga4_rows_synced,
        "gsc_rows_synced": gsc_rows_synced,
        "ga4_rows_synced": ga4_rows_synced,
        "total_rows_synced": gsc_rows_synced + ga4_rows_synced,
        "api_calls_made": 0,
        "is_synthetic": True,
        "data_source": "demo_seed",
        "errors": [],
        "last_synced_at": now_ts.isoformat(),
    }


async def sync_client_google_data(
    db: AsyncSession,
    client_id: UUID,
    *,
    days: int = 14,
    providers: tuple[str, ...] = ("gsc", "ga4"),
    cred_provider: GoogleCredentialProvider | None = None,
    api_client: GoogleAPIClient | None = None,
    actor_user_id: UUID | None = None,
) -> dict[str, Any]:
    """Pull real GSC Search Analytics & GA4 runReport rows with idempotent upserts."""
    c_row = (
        await db.execute(
            text("SELECT is_demo, org_id FROM clients WHERE id = CAST(:cid AS uuid)"),
            {"cid": str(client_id)},
        )
    ).first()
    if c_row is None:
        raise ValueError("Website not found.")
    is_demo, org_id = bool(c_row[0]), str(c_row[1])

    # Never allow mixed synthetic + real rows on a real site
    archived = {"archived_gsc_daily": 0, "archived_gsc_query_daily": 0, "archived_ga4_daily": 0}
    if not is_demo:
        archived = await archive_synthetic_search_rows(
            db, client_id, reason="Cleaned synthetic search rows before real Google sync"
        )

    rows = (
        await db.execute(
            text("""
                SELECT provider, account_ref, auth_mode, is_synthetic
                FROM integrations
                WHERE client_id = CAST(:cid AS uuid)
                  AND provider = ANY(:provs)
                  AND auth_mode IN ('service_account', 'oauth')
                  AND COALESCE(account_ref, '') <> ''
                  AND account_ref NOT LIKE 'demo_%'
                  AND account_ref NOT LIKE 'mock_%'
                  AND account_ref <> 'demo-seeded'
                  AND is_synthetic = false
            """),
            {"cid": str(client_id), "provs": list(providers)},
        )
    ).fetchall()

    if not rows:
        raise GoogleIntegrationError(
            "No connected Google Search Console or GA4 properties found. "
            "Connect credentials and select a property in Website Setup first."
        )

    end_day = datetime.now(UTC).date() - timedelta(days=1)
    start_day = datetime.now(UTC).date() - timedelta(days=max(1, days))
    cp = cred_provider or GoogleCredentialProvider()
    client_api = api_client or GoogleAPIClient()
    calls_before = client_api.api_calls_made

    gsc_daily_count = 0
    gsc_query_count = 0
    ga4_count = 0
    errors: list[str] = []

    for r in rows:
        prov = str(r[0])
        account_ref = str(r[1])
        await db.execute(
            text("""
                UPDATE integrations
                SET sync_status = 'syncing', sync_error = NULL
                WHERE client_id = CAST(:cid AS uuid) AND provider = :prov
            """),
            {"cid": str(client_id), "prov": prov},
        )
        try:
            creds = await cp.get_credentials(db, client_id=client_id, provider=prov)

            if prov == "gsc":
                daily_rows = await client_api.fetch_gsc_daily(
                    creds.access_token, site_url=account_ref, start_date=start_day, end_date=end_day
                )
                for dr in daily_rows:
                    await db.execute(
                        text("""
                            INSERT INTO gsc_daily (client_id, day, clicks, impressions, ctr, position, aio_impressions, is_synthetic)
                            VALUES (CAST(:cid AS uuid), :day, :clicks, :impr, :ctr, :pos, 0, false)
                            ON CONFLICT (client_id, day) DO UPDATE SET
                                clicks = EXCLUDED.clicks,
                                impressions = EXCLUDED.impressions,
                                ctr = EXCLUDED.ctr,
                                position = EXCLUDED.position,
                                is_synthetic = false
                        """),
                        {
                            "cid": str(client_id),
                            "day": dr["day"],
                            "clicks": dr["clicks"],
                            "impr": dr["impressions"],
                            "ctr": dr["ctr"],
                            "pos": dr["position"],
                        },
                    )
                    gsc_daily_count += 1

                q_rows = await client_api.fetch_gsc_queries(
                    creds.access_token,
                    site_url=account_ref,
                    start_date=start_day,
                    end_date=end_day,
                    row_cap_per_day=settings.gsc_query_daily_row_cap,
                )
                for qr in q_rows:
                    await db.execute(
                        text("""
                            INSERT INTO gsc_query_daily (client_id, day, query, page, clicks, impressions, position, is_synthetic)
                            VALUES (CAST(:cid AS uuid), :day, :query, :page, :clicks, :impr, :pos, false)
                            ON CONFLICT (client_id, day, query, page) DO UPDATE SET
                                clicks = EXCLUDED.clicks,
                                impressions = EXCLUDED.impressions,
                                position = EXCLUDED.position,
                                is_synthetic = false
                        """),
                        {
                            "cid": str(client_id),
                            "day": qr["day"],
                            "query": qr["query"],
                            "page": qr["page"],
                            "clicks": qr["clicks"],
                            "impr": qr["impressions"],
                            "pos": qr["position"],
                        },
                    )
                    gsc_query_count += 1

            elif prov == "ga4":
                ga_rows = await client_api.fetch_ga4_report(
                    creds.access_token,
                    property_id=account_ref,
                    start_date=start_day,
                    end_date=end_day,
                )
                for gr in ga_rows:
                    await db.execute(
                        text("""
                            INSERT INTO ga4_daily (client_id, day, source, medium, sessions, engaged_sessions, conversions, is_synthetic)
                            VALUES (CAST(:cid AS uuid), :day, :src, :med, :sess, :eng, :conv, false)
                            ON CONFLICT (client_id, day, source, medium) DO UPDATE SET
                                sessions = EXCLUDED.sessions,
                                engaged_sessions = EXCLUDED.engaged_sessions,
                                conversions = EXCLUDED.conversions,
                                is_synthetic = false
                        """),
                        {
                            "cid": str(client_id),
                            "day": gr["day"],
                            "src": gr["source"],
                            "med": gr["medium"],
                            "sess": gr["sessions"],
                            "eng": gr["engaged_sessions"],
                            "conv": gr["conversions"],
                        },
                    )
                    ga4_count += 1

            now_ts = datetime.now(UTC)
            await db.execute(
                text("""
                    UPDATE integrations
                    SET status = 'active',
                        auth_status = 'connected',
                        sync_status = 'completed',
                        last_synced_at = :now_ts,
                        sync_error = NULL,
                        is_synthetic = false,
                        config = COALESCE(config, '{}'::jsonb) - 'ga4_diagnostic'
                    WHERE client_id = CAST(:cid AS uuid) AND provider = :prov
                """),
                {"cid": str(client_id), "prov": prov, "now_ts": now_ts},
            )
        except GoogleReconnectRequiredError as exc:
            msg = str(exc) or f"OAuth reconnect required for {prov.upper()}. {TESTING_MODE_EXPIRE_NOTE}"
            errors.append(f"{prov.upper()}: {msg}")
            await cp._mark_reconnect_required(db, client_id=client_id, provider=prov, reason=msg)
            if prov == "ga4":
                diag = classify_ga4_error(exc, property_id=account_ref)
                await db.execute(
                    text(
                        "UPDATE integrations SET config = jsonb_set(COALESCE(config, '{}'::jsonb), '{ga4_diagnostic}', CAST(:diag AS jsonb), true) "
                        "WHERE client_id = CAST(:cid AS uuid) AND provider = 'ga4'"
                    ),
                    {"cid": str(client_id), "diag": json.dumps(diag)},
                )
        except GooglePermissionDeniedError as exc:
            msg = str(exc)
            errors.append(f"{prov.upper()}: {msg}")
            await cp.mark_permission_denied(db, client_id=client_id, provider=prov, reason=msg)
            if prov == "ga4":
                sa_row = (
                    await db.execute(
                        text("SELECT service_account_email, auth_mode FROM integrations WHERE client_id = CAST(:cid AS uuid) AND provider = 'ga4'"),
                        {"cid": str(client_id)},
                    )
                ).first()
                diag = classify_ga4_error(
                    exc,
                    property_id=account_ref,
                    service_account_email=str(sa_row[0]) if sa_row and sa_row[0] else None,
                    auth_mode=str(sa_row[1]) if sa_row and sa_row[1] else None,
                )
                await db.execute(
                    text(
                        "UPDATE integrations SET config = jsonb_set(COALESCE(config, '{}'::jsonb), '{ga4_diagnostic}', CAST(:diag AS jsonb), true) "
                        "WHERE client_id = CAST(:cid AS uuid) AND provider = 'ga4'"
                    ),
                    {"cid": str(client_id), "diag": json.dumps(diag)},
                )
        except GoogleIntegrationError as exc:
            msg = str(exc)
            errors.append(f"{prov.upper()}: {msg}")
            diag_json = None
            if prov == "ga4":
                sa_row = (
                    await db.execute(
                        text("SELECT service_account_email, auth_mode FROM integrations WHERE client_id = CAST(:cid AS uuid) AND provider = 'ga4'"),
                        {"cid": str(client_id)},
                    )
                ).first()
                diag = classify_ga4_error(
                    exc,
                    property_id=account_ref,
                    service_account_email=str(sa_row[0]) if sa_row and sa_row[0] else None,
                    auth_mode=str(sa_row[1]) if sa_row and sa_row[1] else None,
                )
                diag_json = json.dumps(diag)
            await db.execute(
                text("""
                    UPDATE integrations
                    SET status = 'error',
                        sync_status = 'error',
                        sync_error = :msg,
                        config = CASE
                            WHEN CAST(:diag AS jsonb) IS NOT NULL
                            THEN jsonb_set(COALESCE(config, '{}'::jsonb), '{ga4_diagnostic}', CAST(:diag AS jsonb), true)
                            ELSE config
                        END
                    WHERE client_id = CAST(:cid AS uuid) AND provider = :prov
                """),
                {"cid": str(client_id), "prov": prov, "msg": msg[:500], "diag": diag_json},
            )

    api_calls_made = client_api.api_calls_made - calls_before
    gsc_total = gsc_daily_count + gsc_query_count
    total_synced = gsc_total + ga4_count
    status_val = "partial_error" if (errors and total_synced > 0) else ("error" if errors else "completed")
    now_iso = datetime.now(UTC).isoformat()

    receipt_details = {
        "date_from": start_day.isoformat(),
        "date_to": end_day.isoformat(),
        "synced_days": days,
        "gsc_daily_rows": gsc_daily_count,
        "gsc_query_rows": gsc_query_count,
        "gsc_rows_synced": gsc_total,
        "ga4_rows": ga4_count,
        "ga4_rows_synced": ga4_count,
        "total_rows_synced": total_synced,
        "api_calls_made": api_calls_made,
        "is_synthetic": False,
        "data_source": "live_google",
        "archived_synthetic": archived,
        "errors": errors,
    }
    await db.execute(
        text("""
            INSERT INTO audit_log (org_id, actor, action, entity, entity_id, meta)
            VALUES (
                CAST(:oid AS uuid),
                CAST(:actor AS uuid),
                'search.sync',
                'client',
                CAST(:cid AS uuid),
                CAST(:det AS jsonb)
            )
        """),
        {
            "oid": org_id,
            "actor": str(actor_user_id) if actor_user_id else None,
            "cid": str(client_id),
            "det": json.dumps(receipt_details),
        },
    )

    logger.info(
        "google_search_synced",
        client_id=str(client_id),
        status=status_val,
        gsc_rows=gsc_total,
        ga4_rows=ga4_count,
        api_calls=api_calls_made,
        errors=len(errors),
    )

    return {
        "status": status_val,
        "client_id": str(client_id),
        "last_synced_at": now_iso,
        **receipt_details,
    }


async def run_ga4_diagnostics(
    db: AsyncSession,
    client_id: UUID,
    *,
    property_id: str | None = None,
    cred_provider: GoogleCredentialProvider | None = None,
    api_client: GoogleAPIClient | None = None,
    actor_user_id: UUID | None = None,
) -> dict[str, Any]:
    """Run read-only GA4 diagnostic checks and emit an actionable diagnosis & server receipt."""
    c_row = (
        await db.execute(
            text("SELECT org_id FROM clients WHERE id = CAST(:cid AS uuid)"),
            {"cid": str(client_id)},
        )
    ).first()
    if c_row is None:
        raise ValueError("Website not found.")
    org_id = str(c_row[0])

    int_row = (
        await db.execute(
            text("""
                SELECT account_ref, auth_mode, service_account_email, is_synthetic
                FROM integrations
                WHERE client_id = CAST(:cid AS uuid) AND provider = 'ga4'
            """),
            {"cid": str(client_id)},
        )
    ).first()

    raw_prop = (property_id or (str(int_row[0]) if int_row and int_row[0] else "")).strip()
    if raw_prop.startswith(("demo_", "mock_")) or raw_prop == "demo-seeded" or (int_row and bool(int_row[3])):
        raw_prop = ""
    stored_sa_email = str(int_row[2]) if int_row and int_row[2] else None
    stored_auth_mode = str(int_row[1]) if int_row and int_row[1] else None

    cp = cred_provider or GoogleCredentialProvider()
    client_api = api_client or GoogleAPIClient()
    calls_before = client_api.api_calls_made

    checks: list[dict[str, str]] = [
        {"key": "credentials", "label": "Google credentials & token", "status": "skipped", "detail": "Not run"},
        {"key": "id_format", "label": "Numeric GA4 Property ID format", "status": "skipped", "detail": "Not run"},
        {"key": "admin_api", "label": "GA4 Admin API & property discovery", "status": "skipped", "detail": "Not run"},
        {"key": "data_api", "label": "GA4 Data API (:runReport) & Viewer permission", "status": "skipped", "detail": "Not run"},
    ]
    diagnosis: dict[str, Any] | None = None
    creds = None
    sa_email: str | None = stored_sa_email
    auth_mode: str | None = stored_auth_mode
    normalized_prop = raw_prop

    # 1. Credential check
    try:
        creds = await cp.get_credentials(db, client_id=client_id, provider="ga4")
        sa_email = creds.service_account_email or stored_sa_email
        auth_mode = creds.auth_mode
        checks[0] = {
            "key": "credentials",
            "label": "Google credentials & token",
            "status": "passed",
            "detail": f"Token ready via {auth_mode}" + (f" ({sa_email})" if sa_email else ""),
        }
    except Exception as exc:
        sa_email = stored_sa_email
        auth_mode = stored_auth_mode
        diagnosis = classify_ga4_error(exc, property_id=raw_prop or None, service_account_email=sa_email, auth_mode=auth_mode)
        checks[0] = {"key": "credentials", "label": "Google credentials & token", "status": "failed", "detail": str(exc)}

    # 2. ID format check (when a property_id is provided or stored)
    if diagnosis is None:
        if raw_prop:
            valid_fmt, normalized_prop, fmt_diag = validate_ga4_property_id_format(raw_prop)
            if not valid_fmt and fmt_diag is not None:
                fmt_diag["service_account_email"] = sa_email
                diagnosis = fmt_diag
                checks[1] = {
                    "key": "id_format",
                    "label": "Numeric GA4 Property ID format",
                    "status": "failed",
                    "detail": str(fmt_diag["reason"]),
                }
            else:
                checks[1] = {
                    "key": "id_format",
                    "label": "Numeric GA4 Property ID format",
                    "status": "passed",
                    "detail": f"Valid numeric GA4 Property ID: {normalized_prop}",
                }
        else:
            checks[1] = {
                "key": "id_format",
                "label": "Numeric GA4 Property ID format",
                "status": "passed",
                "detail": "No property selected yet; checking Admin API discovery.",
            }

    # 3. GA4 Admin API check
    accessible_props: list[dict[str, str]] = []
    if diagnosis is None and creds is not None:
        try:
            accessible_props = await client_api.list_ga4_properties(creds.access_token)
            if not accessible_props and not normalized_prop:
                diagnosis = {
                    "code": "no_ga4_property_found",
                    "title": "No GA4 property found (Universal Analytics sunset)",
                    "reason": (
                        "GA4 Admin API succeeded but returned 0 GA4 properties. Legacy Universal Analytics (UA-) "
                        "properties are sunset, or Viewer access has not been granted/propagated yet."
                    ),
                    "fix_steps": [
                        "Verify you have a GA4 property (numeric ID, not a sunset UA- property).",
                        f"Grant Viewer access to {sa_email or 'your Google account'} under GA4 Admin -> Property Access Management.",
                    ],
                    "action_url": None,
                    "secondary_url": None,
                    "service_account_email": sa_email,
                }
                checks[2] = {
                    "key": "admin_api",
                    "label": "GA4 Admin API & property discovery",
                    "status": "failed",
                    "detail": "0 GA4 properties accessible.",
                }
            else:
                checks[2] = {
                    "key": "admin_api",
                    "label": "GA4 Admin API & property discovery",
                    "status": "passed",
                    "detail": f"Admin API reachable; {len(accessible_props)} GA4 property(ies) visible.",
                }
                if not normalized_prop and accessible_props:
                    normalized_prop = accessible_props[0]["property_id"]
        except Exception as exc:
            diagnosis = classify_ga4_error(exc, property_id=normalized_prop or None, service_account_email=sa_email, auth_mode=auth_mode)
            checks[2] = {"key": "admin_api", "label": "GA4 Admin API & property discovery", "status": "failed", "detail": str(exc)}

    # 4. GA4 Data API (:runReport) check
    if diagnosis is None and creds is not None and normalized_prop:
        check_day = datetime.now(UTC).date() - timedelta(days=1)
        try:
            rows = await client_api.fetch_ga4_report(
                creds.access_token,
                property_id=normalized_prop,
                start_date=check_day,
                end_date=check_day,
            )
            checks[3] = {
                "key": "data_api",
                "label": "GA4 Data API (:runReport) & Viewer permission",
                "status": "passed",
                "detail": f":runReport succeeded on {normalized_prop} ({len(rows)} row(s) returned for {check_day.isoformat()}).",
            }
        except Exception as exc:
            diagnosis = classify_ga4_error(exc, property_id=normalized_prop, service_account_email=sa_email, auth_mode=auth_mode)
            checks[3] = {
                "key": "data_api",
                "label": "GA4 Data API (:runReport) & Viewer permission",
                "status": "failed",
                "detail": str(exc),
            }

    overall_passed = diagnosis is None
    api_calls_made = client_api.api_calls_made - calls_before
    now_iso = datetime.now(UTC).isoformat()

    # Persist diagnostic status on GA4 integration row if present
    if int_row is not None:
        if overall_passed:
            await db.execute(
                text("""
                    UPDATE integrations
                    SET config = COALESCE(config, '{}'::jsonb) - 'ga4_diagnostic',
                        sync_error = NULL
                    WHERE client_id = CAST(:cid AS uuid) AND provider = 'ga4'
                """),
                {"cid": str(client_id)},
            )
        else:
            await db.execute(
                text("""
                    UPDATE integrations
                    SET sync_error = :reason,
                        auth_status = CASE WHEN :code IN ('permission_denied', 'reconnect_required') THEN :code ELSE auth_status END,
                        config = jsonb_set(COALESCE(config, '{}'::jsonb), '{ga4_diagnostic}', CAST(:diag AS jsonb), true)
                    WHERE client_id = CAST(:cid AS uuid) AND provider = 'ga4'
                """),
                {
                    "cid": str(client_id),
                    "reason": str((diagnosis or {}).get("reason") or "")[:500],
                    "code": str((diagnosis or {}).get("code") or ""),
                    "diag": json.dumps(diagnosis),
                },
            )

    passed_keys = [c["key"] for c in checks if c["status"] == "passed"]
    failed_keys = [c["key"] for c in checks if c["status"] == "failed"]
    receipt = {
        "action": "integrations.test_ga4",
        "status": "passed" if overall_passed else "failed",
        "property_id": normalized_prop or None,
        "passed_checks": passed_keys,
        "failed_checks": failed_keys,
        "diagnosis_code": (diagnosis or {}).get("code"),
        "api_calls_made": api_calls_made,
        "timestamp": now_iso,
    }
    await db.execute(
        text("""
            INSERT INTO audit_log (org_id, actor, action, entity, entity_id, meta)
            VALUES (
                CAST(:oid AS uuid),
                CAST(:actor AS uuid),
                'integrations.test_ga4',
                'client',
                CAST(:cid AS uuid),
                CAST(:meta AS jsonb)
            )
        """),
        {
            "oid": org_id,
            "actor": str(actor_user_id) if actor_user_id else None,
            "cid": str(client_id),
            "meta": json.dumps(receipt),
        },
    )

    return {
        "status": "passed" if overall_passed else "failed",
        "client_id": str(client_id),
        "property_id": normalized_prop or None,
        "auth_mode": stored_auth_mode or (creds.auth_mode if creds else None),
        "service_account_email": stored_sa_email or (creds.service_account_email if creds else None),
        "accessible_properties_count": len(accessible_props),
        "checks": checks,
        "diagnosis": diagnosis,
        "api_calls_made": api_calls_made,
        "receipt": receipt,
    }
