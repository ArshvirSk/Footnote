"""Auto-calibration onboarding engine: 1-click website setup from domain alone."""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

import httpx
from services.api.app.audit import parse_html, run_site_audit, suggested_fix
from services.api.app.config import settings
from services.api.app.logging import get_logger
from services.api.app.prompt_research import generate_candidates, load_seeds
from services.api.app.routes.prompts import MAX_ACTIVE_PROMPTS
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

logger = get_logger(__name__)


async def _fetch_homepage_meta(domain: str) -> dict[str, Any]:
    """Fetch homepage HTML safely and extract title, description, and JSON-LD hints."""
    url = domain if domain.startswith(("http://", "https://")) else f"https://{domain}"
    try:
        async with httpx.AsyncClient(timeout=10.0, follow_redirects=True) as client:
            resp = await client.get(url, headers={"User-Agent": "Footnote-Onboarding/1.0"})
            if resp.status_code >= 400:
                return {"reachable": False, "status_code": resp.status_code}
            insights = parse_html(resp.text)
            return {
                "reachable": True,
                "status_code": resp.status_code,
                "title": insights.title or insights.og_title,
                "description": insights.description,
                "jsonld_count": len(insights.jsonld),
                "word_count": insights.word_count,
            }
    except Exception as exc:
        logger.info("onboarding_homepage_fetch_skipped", domain=domain, error=str(exc)[:150])
        return {"reachable": False, "error": str(exc)[:150]}


async def auto_calibrate_website(
    db: AsyncSession,
    client_id: UUID,
    *,
    target_prompts: int = 12,
    run_audit: bool = True,
) -> dict[str, Any]:
    """Auto-calibrate a website: brand profile seed, prompt research + accept, and initial audit."""
    client_row = (
        await db.execute(
            text("SELECT id, name, primary_domain, industry FROM clients WHERE id = :cid"),
            {"cid": str(client_id)},
        )
    ).first()
    if not client_row:
        raise ValueError("Client not found")

    domain = str(client_row.primary_domain)
    brand_name = str(client_row.name)
    meta = await _fetch_homepage_meta(domain)

    # 1. Seed brand profile without overwriting existing non-empty operator fields
    existing_bp = (
        await db.execute(
            text("SELECT positioning, voice FROM brand_profiles WHERE client_id = :cid"),
            {"cid": str(client_id)},
        )
    ).first()

    inferred_pos = (
        meta.get("description")
        or meta.get("title")
        or f"{brand_name} ({domain})"
    )
    profile_seeded = False
    if existing_bp is None:
        await db.execute(
            text(
                """
                INSERT INTO brand_profiles (client_id, voice, positioning, icp, products, proof_points)
                VALUES (:cid, :voice, :pos, CAST(:icp AS jsonb), CAST(:prods AS jsonb), CAST(:proof AS jsonb))
                """
            ),
            {
                "cid": str(client_id),
                "voice": "Authoritative, clear, evidence-backed",
                "pos": str(inferred_pos)[:500],
                "icp": json.dumps({"summary": f"Buyers evaluating {brand_name} in {client_row.industry or 'its category'}"}),
                "prods": json.dumps([{"name": brand_name, "description": str(inferred_pos)[:240]}]),
                "proof": json.dumps([]),
            },
        )
        profile_seeded = True
    elif not existing_bp.positioning:
        await db.execute(
            text("UPDATE brand_profiles SET positioning = :pos WHERE client_id = :cid"),
            {"cid": str(client_id), "pos": str(inferred_pos)[:500]},
        )
        profile_seeded = True

    # 2. Generate and auto-accept starter buyer prompts up to cap
    seeds = await load_seeds(db, str(client_id))
    gen = await generate_candidates(db, str(client_id), limit=min(30, max(target_prompts * 2, 12)))

    cap_row = (
        await db.execute(
            text(
                """
                SELECT
                    (SELECT COUNT(*) FROM prompts WHERE client_id = :cid AND is_active = true) AS cur,
                    LEAST(COALESCE((settings->'billing_limits'->>'max_prompts')::int, :cap), :cap) AS max_p
                FROM clients WHERE id = :cid
                """
            ),
            {"cid": str(client_id), "cap": MAX_ACTIVE_PROMPTS},
        )
    ).first()
    remaining = max(0, int(cap_row.max_p) - int(cap_row.cur)) if cap_row else 0
    to_add = min(target_prompts, remaining)

    existing_norm = {
        re.sub(r"[^a-z0-9]+", " ", str(r[0]).casefold()).strip()
        for r in (
            await db.execute(
                text("SELECT text FROM prompts WHERE client_id = :cid AND is_active = true"),
                {"cid": str(client_id)},
            )
        ).all()
    }

    prompts_created = 0
    for cand in sorted(gen.candidates, key=lambda c: c.lead_intent_score, reverse=True):
        if prompts_created >= to_add:
            break
        norm = re.sub(r"[^a-z0-9]+", " ", cand.text.casefold()).strip()
        if not norm or norm in existing_norm:
            continue
        await db.execute(
            text(
                """
                INSERT INTO prompts (client_id, text, kind, funnel_stage, lead_intent_score, engines, source)
                VALUES (:cid, :txt, 'ai_prompt', :stage, :score, CAST(:engines AS engine_t[]), 'auto_calibrate')
                """
            ),
            {
                "cid": str(client_id),
                "txt": cand.text,
                "stage": cand.funnel_stage,
                "score": cand.lead_intent_score,
                "engines": ["chatgpt", "gemini", "perplexity", "grok"],
            },
        )
        existing_norm.add(norm)
        prompts_created += 1

    # 3. Run initial technical site audit if requested and none exists yet
    audit_score: float | None = None
    audit_id: str | None = None
    if run_audit:
        existing_audit = (
            await db.execute(
                text("SELECT id, score FROM audits WHERE client_id = :cid AND finished_at IS NOT NULL ORDER BY started_at DESC LIMIT 1"),
                {"cid": str(client_id)},
            )
        ).first()
        if existing_audit:
            audit_id = str(existing_audit.id)
            audit_score = float(existing_audit.score) if existing_audit.score is not None else None
        elif meta.get("reachable"):
            target_url = domain if domain.startswith(("http://", "https://")) else f"https://{domain}"
            audit_res = await run_site_audit(
                target_url,
                pagespeed_key=settings.pagespeed_api_key or "",
                entity_names=[brand_name, *seeds.aliases],
            )
            aid = uuid4()
            now = datetime.now(UTC)
            await db.execute(
                text(
                    "INSERT INTO audits (id, client_id, started_at, finished_at, score, summary) "
                    "VALUES (:id, :cid, :now, :now, :score, CAST(:summary AS jsonb))"
                ),
                {
                    "id": str(aid),
                    "cid": str(client_id),
                    "now": now,
                    "score": audit_res.score,
                    "summary": json.dumps(audit_res.summary),
                },
            )
            for f in audit_res.findings:
                await db.execute(
                    text(
                        """
                        INSERT INTO audit_findings
                            (audit_id, client_id, category, severity, url, rule, detail, fix_owner, status, suggested_fix)
                        VALUES
                            (:aid, :cid, :cat, :sev, :url, :rule, :det, :owner, 'open', :fix)
                        """
                    ),
                    {
                        "aid": str(aid),
                        "cid": str(client_id),
                        "cat": f.category,
                        "sev": f.severity,
                        "url": f.url,
                        "rule": f.rule,
                        "det": f.detail,
                        "owner": f.fix_owner,
                        "fix": suggested_fix(f.rule),
                    },
                )
            audit_id = str(aid)
            audit_score = audit_res.score

    await db.commit()
    return {
        "client_id": str(client_id),
        "homepage_reachable": bool(meta.get("reachable")),
        "profile_seeded": profile_seeded,
        "prompts_created": prompts_created,
        "audit_id": audit_id,
        "audit_score": audit_score,
    }
