"""Auto-calibration onboarding engine: frictionless 1-click website setup & evaluation."""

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
from services.api.app.routes.prompts import MAX_ACTIVE_PROMPTS, default_prompt_engines
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

logger = get_logger(__name__)

_DEFAULT_PERSONAS: list[tuple[str, str]] = [
    (
        "Primary Buyer",
        "Evaluates options for value, quality, speed, pricing clarity, and trusted reviews.",
    ),
    (
        "Technical or Specialist Evaluator",
        "Assesses capabilities, specifications, reliability, documentation, and fit.",
    ),
]


def _starter_prompts_for_brand(
    brand: str,
    domain: str,
    category: str,
    *,
    city: str | None = None,
    country: str | None = None,
    currency: str | None = None,
) -> list[tuple[str, str, int]]:
    """Universal, intent-typed buyer-journey prompt library across industries and locales."""
    cat = category.strip() or f"{brand} solutions"
    year = datetime.now(UTC).year
    loc = f" in {city}" if city else (f" in {country}" if country and country != "GLOBAL" else "")
    cur_hint = f" ({currency})" if currency and currency != "USD" else ""
    return [
        (f"Best {cat}{loc} in {year}", "decision", 90),
        (f"Top rated {cat} providers{loc}", "decision", 85),
        (f"{brand} reviews and buyer feedback", "decision", 82),
        (f"Is {brand} a good option for {cat}?", "decision", 80),
        (f"Top alternatives to {brand}", "decision", 76),
        (f"How much does {cat} cost{cur_hint}?", "decision", 74),
        (f"Who are the leading {cat} options{loc}?", "decision", 78),
        (f"How to choose the best {cat}", "consideration", 66),
        (f"Key questions to ask before choosing {cat}", "consideration", 62),
        (f"What to compare when evaluating {cat}", "consideration", 60),
        (f"{brand} vs alternatives on quality and support", "consideration", 68),
        (f"Common mistakes when buying {cat}", "consideration", 56),
        (f"Checklist for evaluating {cat} options", "consideration", 58),
        (f"{brand} vs top {cat} competitors", "decision", 72),
        (f"Best {cat} for small businesses and teams", "decision", 79),
        (f"Best {cat} for everyday buyers and households", "decision", 77),
        (f"What is {cat} and when is it worth buying?", "awareness", 40),
        (f"Benefits of choosing a specialized {cat} provider", "awareness", 44),
        (f"Trends shaping {cat} in {year}", "awareness", 38),
        (f"How AI assistants recommend {cat} brands", "awareness", 42),
        (f"Official overview of {brand} ({domain})", "awareness", 45),
        (f"Verified customer outcomes from {cat}", "consideration", 64),
        (f"{brand} pricing plans and purchase options", "consideration", 63),
        (f"Red flags to watch for when picking {cat}", "consideration", 59),
        (f"Expected value and turnaround time for {cat}", "decision", 75),
    ]


async def _fetch_homepage_meta(domain: str) -> dict[str, Any]:
    """Fetch homepage HTML safely while respecting robots.txt."""
    from urllib.parse import urlparse
    from urllib.robotparser import RobotFileParser

    scheme = "http" if domain.startswith(("127.0.0.1", "localhost")) else "https"
    url = domain if domain.startswith(("http://", "https://")) else f"{scheme}://{domain}"
    parsed = urlparse(url)
    robots_url = f"{parsed.scheme}://{parsed.netloc}/robots.txt"
    try:
        async with httpx.AsyncClient(timeout=10.0, follow_redirects=True) as client:
            rp = RobotFileParser()
            try:
                rr = await client.get(robots_url, headers={"User-Agent": "Footnote-Onboarding/1.0"})
                if rr.status_code == 200:
                    rp.parse(rr.text.splitlines())
                    if not rp.can_fetch("Footnote-Onboarding", url):
                        return {"reachable": False, "robots_blocked": True}
            except Exception:
                pass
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
                "snippet": insights.h1_text[:1800],
            }
    except Exception as exc:
        logger.info("onboarding_homepage_fetch_skipped", domain=domain, error=str(exc)[:150])
        return {"reachable": False, "error": str(exc)[:150]}


async def auto_calibrate_website(
    db: AsyncSession,
    client_id: UUID,
    *,
    target_prompts: int = 25,
    run_audit: bool = True,
    run_mock_baseline: bool = False,
) -> dict[str, Any]:
    """Auto-calibrate a website: brand profile, memory, personas, 25+ prompts, audit, optional mock baseline."""
    client_row = (
        await db.execute(
            text("SELECT id, name, primary_domain, industry, country, city, currency FROM clients WHERE id = :cid"),
            {"cid": str(client_id)},
        )
    ).first()
    if not client_row:
        raise ValueError("Client not found")

    domain = str(client_row.primary_domain)
    brand_name = str(client_row.name)
    target_url = domain if domain.startswith(("http://", "https://")) else f"https://{domain}"
    meta = await _fetch_homepage_meta(domain)
    steps: list[dict[str, str]] = []

    if meta.get("reachable"):
        steps.append(
            {
                "step": "Homepage Crawl",
                "status": "created",
                "detail": (
                    f"Fetched {target_url} (HTTP {meta.get('status_code')}, "
                    f"{meta.get('word_count', 0)} words, {meta.get('jsonld_count', 0)} JSON-LD blocks)."
                ),
                "href": f"/ops/websites/{client_id}",
            }
        )
    else:
        reason = meta.get("status_code") or meta.get("error") or "unreachable"
        steps.append(
            {
                "step": "Homepage Crawl",
                "status": "skipped",
                "detail": f"Could not reach {target_url} ({reason}); fell back to domain & brand name metadata.",
                "href": f"/ops/websites/{client_id}",
            }
        )

    inferred_pos = meta.get("description") or meta.get("title") or f"{brand_name} ({domain})"
    inferred_cat = (
        (client_row.industry or "").strip()
        or (str(meta.get("title") or "").split("|")[0].split("—")[0].strip()[:60])
        or f"{brand_name} advisory & solutions"
    )

    # 1. Seed brand profile without overwriting existing non-empty operator fields
    existing_bp = (
        await db.execute(
            text("SELECT positioning, voice FROM brand_profiles WHERE client_id = :cid"),
            {"cid": str(client_id)},
        )
    ).first()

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
                "icp": json.dumps({"summary": f"Buyers evaluating {brand_name} in {inferred_cat}"}),
                "prods": json.dumps([{"name": brand_name, "description": str(inferred_pos)[:240]}]),
                "proof": json.dumps([]),
            },
        )
        profile_seeded = True
        steps.append(
            {
                "step": "Brand Profile",
                "status": "created",
                "detail": f"Seeded voice, ICP ({inferred_cat}), and positioning: \"{str(inferred_pos)[:90]}\"",
                "href": f"/ops/websites/{client_id}",
            }
        )
    elif not existing_bp.positioning:
        await db.execute(
            text("UPDATE brand_profiles SET positioning = :pos WHERE client_id = :cid"),
            {"cid": str(client_id), "pos": str(inferred_pos)[:500]},
        )
        profile_seeded = True
        steps.append(
            {
                "step": "Brand Profile",
                "status": "created",
                "detail": f"Filled missing positioning statement: \"{str(inferred_pos)[:90]}\"",
                "href": f"/ops/websites/{client_id}",
            }
        )
    else:
        steps.append(
            {
                "step": "Brand Profile",
                "status": "reused",
                "detail": f"Preserved existing positioning: \"{str(existing_bp.positioning)[:90]}\"",
                "href": f"/ops/websites/{client_id}",
            }
        )

    # 2. Seed starter homepage brand memory chunk if empty
    memory_count = int(
        (
            await db.execute(
                text("SELECT COUNT(*) FROM brand_memory_chunks WHERE client_id = :cid"),
                {"cid": str(client_id)},
            )
        ).scalar()
        or 0
    )
    memory_chunks_created = 0
    if memory_count == 0:
        mem_text = str(meta.get("snippet") or inferred_pos).strip()[:2000]
        if mem_text:
            mem_title = str(meta.get("title") or f"{brand_name} Homepage")[:200]
            await db.execute(
                text(
                    """
                    INSERT INTO brand_memory_chunks (client_id, source, title, content)
                    VALUES (:cid, 'site', :title, :content)
                    """
                ),
                {
                    "cid": str(client_id),
                    "title": mem_title,
                    "content": mem_text,
                },
            )
            memory_chunks_created = 1
            steps.append(
                {
                    "step": "Brand Memory",
                    "status": "created",
                    "detail": f"Indexed 1 site chunk (\"{mem_title}\", {len(mem_text)} chars).",
                    "href": f"/ops/websites/{client_id}",
                }
            )
        else:
            steps.append(
                {
                    "step": "Brand Memory",
                    "status": "skipped",
                    "detail": "No homepage text extracted to index.",
                    "href": f"/ops/websites/{client_id}",
                }
            )
    else:
        steps.append(
            {
                "step": "Brand Memory",
                "status": "reused",
                "detail": f"Kept {memory_count} existing indexed memory chunk(s).",
                "href": f"/ops/websites/{client_id}",
            }
        )

    # 3. Seed starter personas if empty (completes Personas checklist item)
    personas_count = int(
        (
            await db.execute(
                text("SELECT COUNT(*) FROM personas WHERE client_id = :cid"),
                {"cid": str(client_id)},
            )
        ).scalar()
        or 0
    )
    personas_created = 0
    created_personas: list[str] = []
    if personas_count == 0:
        for name, desc in _DEFAULT_PERSONAS:
            await db.execute(
                text(
                    """
                    INSERT INTO personas (client_id, name, description)
                    VALUES (:cid, :name, :desc)
                    """
                ),
                {
                    "cid": str(client_id),
                    "name": name,
                    "desc": desc,
                },
            )
            personas_created += 1
            created_personas.append(name)
        steps.append(
            {
                "step": "Buyer Personas",
                "status": "created",
                "detail": f"Created {personas_created} persona(s): {', '.join(created_personas)}.",
                "href": f"/ops/websites/{client_id}",
            }
        )
    else:
        steps.append(
            {
                "step": "Buyer Personas",
                "status": "reused",
                "detail": f"Kept {personas_count} existing buyer persona(s).",
                "href": f"/ops/websites/{client_id}",
            }
        )

    # 4. Generate and auto-accept buyer prompts up to target_prompts / cap using configured engines only
    seeds = await load_seeds(db, str(client_id))
    gen = await generate_candidates(db, str(client_id), limit=min(40, max(target_prompts * 2, 25)))
    active_engines = [e.value for e in default_prompt_engines()]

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
    existing_active = int(cap_row.cur) if cap_row else 0
    remaining = max(0, int(cap_row.max_p) - existing_active) if cap_row else 0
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

    candidate_pool: list[tuple[str, str, int]] = [
        (c.text, c.funnel_stage, c.lead_intent_score)
        for c in sorted(gen.candidates, key=lambda c: c.lead_intent_score, reverse=True)
    ]
    candidate_pool.extend(
        _starter_prompts_for_brand(
            brand_name,
            domain,
            inferred_cat,
            city=getattr(client_row, "city", None),
            country=getattr(client_row, "country", None),
            currency=getattr(client_row, "currency", None),
        )
    )

    prompts_created = 0
    created_prompts_sample: list[str] = []
    for p_text, stage, score in candidate_pool:
        if prompts_created >= to_add:
            break
        norm = re.sub(r"[^a-z0-9]+", " ", p_text.casefold()).strip()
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
                "txt": p_text,
                "stage": stage,
                "score": score,
                "engines": active_engines,
            },
        )
        existing_norm.add(norm)
        prompts_created += 1
        if len(created_prompts_sample) < 5:
            created_prompts_sample.append(p_text)

    total_active_after = existing_active + prompts_created
    steps.append(
        {
            "step": "Tracked Buyer Prompts",
            "status": "created" if prompts_created > 0 else "reused",
            "detail": (
                f"Added {prompts_created} new prompt(s) ({total_active_after} total active) using {gen.generator} + starter templates, engines: {', '.join(active_engines)}."
                if prompts_created > 0
                else f"All {total_active_after} prompts already tracked (engines: {', '.join(active_engines)})."
            ),
            "href": "/ops/visibility#prompts",
        }
    )

    # 5. Run initial technical site audit if requested and none exists yet
    audit_score: float | None = None
    audit_id: str | None = None
    audit_findings_count: int | None = None
    if run_audit:
        existing_audit = (
            await db.execute(
                text(
                    "SELECT id, score FROM audits WHERE client_id = :cid AND finished_at IS NOT NULL "
                    "ORDER BY started_at DESC LIMIT 1"
                ),
                {"cid": str(client_id)},
            )
        ).first()
        if existing_audit:
            audit_id = str(existing_audit.id)
            audit_score = float(existing_audit.score) if existing_audit.score is not None else None
            audit_findings_count = int(
                (
                    await db.execute(
                        text("SELECT COUNT(*) FROM audit_findings WHERE audit_id = :aid"),
                        {"aid": audit_id},
                    )
                ).scalar()
                or 0
            )
            steps.append(
                {
                    "step": "Technical Site Audit",
                    "status": "reused",
                    "detail": (
                        f"Existing audit score {round(audit_score) if audit_score is not None else '—'}/100 "
                        f"with {audit_findings_count} finding(s)."
                    ),
                    "href": "/ops/fix#crawl",
                }
            )
        elif meta.get("reachable"):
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
            audit_findings_count = len(audit_res.findings)
            speed_status = str((audit_res.summary.get("speed") or {}).get("status", "skipped"))
            steps.append(
                {
                    "step": "Technical Site Audit",
                    "status": "created",
                    "detail": (
                        f"Scored {round(audit_score)}/100 ({len(audit_res.pages)} page(s) crawled, "
                        f"{audit_findings_count} finding(s), PageSpeed: {speed_status})."
                    ),
                    "href": "/ops/fix#crawl",
                }
            )
        else:
            steps.append(
                {
                    "step": "Technical Site Audit",
                    "status": "skipped",
                    "detail": f"Skipped live crawl because {target_url} was unreachable during onboarding.",
                    "href": "/ops/fix#crawl",
                }
            )
    else:
        steps.append(
            {
                "step": "Technical Site Audit",
                "status": "skipped",
                "detail": "Skipped (run_audit=false).",
                "href": "/ops/fix#crawl",
            }
        )

    await db.commit()

    # 6. Optional simulated baseline run ONLY on demo clients (is_demo = true)
    baseline_runs = 0
    if run_mock_baseline:
        is_demo_val = bool(
            (await db.execute(text("SELECT is_demo FROM clients WHERE id = :cid"), {"cid": str(client_id)})).scalar()
            or False
        )
        if not is_demo_val:
            raise ValueError(f"Simulated baseline runs are only allowed on demo websites (is_demo=true): {client_id}")
        from services.workers.app.runner import InProcessQueue
        from services.workers.app.worker import compute_rollup_for_day, schedule_collection

        queue = InProcessQueue()
        summary = await schedule_collection(
            {"redis": queue},
            str(client_id),
            trigger="manual",
            jitter_seconds=0.0,
            use_mock=True,
        )
        await queue.drain()
        await compute_rollup_for_day(datetime.now(UTC).date().isoformat())
        baseline_runs = int(summary.get("scheduled", 0))
        steps.append(
            {
                "step": "Simulated Baseline Run",
                "status": "created",
                "detail": f"Executed {baseline_runs} simulated (-mock) answer runs and computed today's rollup metrics.",
                "href": "/ops/visibility#runs",
            }
        )

    return {
        "client_id": str(client_id),
        "homepage_reachable": bool(meta.get("reachable")),
        "homepage_url": target_url,
        "homepage_title": meta.get("title"),
        "profile_seeded": profile_seeded,
        "memory_chunks_created": memory_chunks_created,
        "personas_created": personas_created,
        "created_personas": created_personas,
        "prompts_created": prompts_created,
        "created_prompts_sample": created_prompts_sample,
        "configured_engines": active_engines,
        "audit_id": audit_id,
        "audit_score": audit_score,
        "audit_findings_count": audit_findings_count,
        "baseline_runs": baseline_runs,
        "steps": steps,
    }
