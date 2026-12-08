"""Milestone 2 unified Fix queue, honest remediation classification, and single-issue verification."""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

import httpx
from fastapi import BackgroundTasks, HTTPException, status
from services.api.app.audit import (
    PRIMARY_AI_BOTS,
    audit_rule_on_target,
)
from services.api.app.audit_trail import record_audit_event
from services.api.app.preview import ActionPreviewPayload
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

WHY_MATTERS_BY_RULE: dict[str, str] = {
    "missing_title": "AI engines and web crawlers use <title> as the primary entity/topic anchor when indexing a page.",
    "title_too_long": "Long <title> tags get truncated in search and AI citation snippets, diluting brand recall.",
    "missing_description": "Meta descriptions summarize your value proposition cleanly when AI engines preview or cite the URL.",
    "description_too_long": "Overly long descriptions clip key differentiators before answer engines finish reading the snippet.",
    "missing_canonical": "Without a canonical URL, citations and authority signals split across duplicate query/trailing-slash URLs.",
    "missing_og_title": "Missing OpenGraph titles reduce link-card fidelity when AI interfaces display source citations.",
    "missing_lang_attr": "Declaring <html lang> helps multilingual answer models match regional buyer prompts accurately.",
    "missing_json_ld": "Answer engines rely on structured JSON-LD to verify your organization, offerings, and official links.",
    "missing_org_schema": "Without an Organization JSON-LD node, AI models struggle to disambiguate your brand from lookalikes.",
    "missing_faq_schema": "FAQPage/HowTo schema feeds direct question-and-answer blocks straight into generative search engines.",
    "jsonld_parse_error": "Broken JSON-LD syntax causes crawlers to discard the entire structured data block silently.",
    "jsonld_missing_context": "JSON-LD without @context cannot be mapped to Schema.org entity vocabulary.",
    "jsonld_missing_type": "Untyped JSON-LD nodes cannot establish whether an entity is an Organization, Product, or Article.",
    "organization_missing_name": "An Organization schema without a name fails basic entity matching.",
    "organization_missing_sameAs": "sameAs profile links (LinkedIn, Wikipedia, GitHub) anchor entity authority across models.",
    "entity_name_mismatch": "Conflicting Organization schema names weaken brand entity consistency across AI engines.",
    "missing_h1": "A missing <h1> removes the primary structural heading crawlers use to classify page intent.",
    "multiple_h1": "Multiple <h1> headings dilute topical focus when crawlers extract chunked sections for RAG.",
    "thin_content": "Pages under ~250 words rarely carry enough citable facts to win AI engine source links.",
    "slow_response": "Slow origin TTFB risks crawler timeouts before AI search bots finish parsing the DOM.",
    "unreachable_homepage": "AI crawlers cannot read or cite your site if the homepage fails to return HTTP 200.",
    "missing_robots": "Missing robots.txt leaves AI crawler permissions ambiguous and omits sitemap discovery.",
    "robots_disallow_all": "Site-wide Disallow: / blocks search and AI crawlers from indexing your site.",
    "robots_missing_sitemap": "Declaring Sitemap: inside robots.txt accelerates discovery of newly published content.",
    "ai_bot_blocked": "Blocking primary AI bots (GPTBot, ClaudeBot, PerplexityBot) directly suppresses AI citations.",
    "missing_sitemap": "Without sitemap.xml, answer-engine crawlers miss deep comparison, FAQ, and landing pages.",
    "empty_sitemap": "An empty sitemap exposes zero canonical URLs to AI search indexers.",
    "site_wide_missing_descriptions": "Missing descriptions across templates lowers click-through and snippet clarity.",
    "missing_llms_txt": "A curated /llms.txt gives LLM crawlers a clean map of your brand and authoritative resources.",
    "pagespeed_score_low": "Low mobile performance hurts organic visibility signals that feed grounded AI search.",
    "slow_lcp": "Slow Largest Contentful Paint delays crawler rendering and lowers organic competitiveness.",
    "high_cls": "High layout shift degrades page-experience scoring on organic search results.",
}

WHY_MATTERS_BY_GAP: dict[str, str] = {
    "slipped": "You previously ranked in AI answers for this buyer prompt and dropped out in the latest 7-day window.",
    "competitor_cited": "Buyers asking this question are currently directed to competitors instead of your domain.",
    "absent": "The brand has zero visibility for this active buyer prompt while competitors appear.",
    "source_missing": "Models mention the brand by name but lack an authoritative owned URL to cite cleanly.",
    "verified_published": "A targeted page is published and awaiting re-collection proof that AI engines cite it.",
}

_SEVERITY_WEIGHT = {"critical": 90, "high": 70, "medium": 45, "low": 20}


def parse_issue_key(issue_key: str) -> tuple[str, list[str]]:
    """Decode `source_type:id[:extra]` into `(source_type, parts)`."""
    parts = issue_key.split(":")
    if len(parts) < 2 or parts[0] not in (
        "audit_finding",
        "gap",
        "failed_run",
        "stale_content",
        "integration",
    ):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid issue_key")
    return parts[0], parts[1:]


def _default_site_url(domain: str) -> str:
    clean = (domain or "").strip().rstrip("/")
    if not clean:
        return "https://example.com"
    if not clean.startswith(("http://", "https://")):
        return f"https://{clean}"
    return clean


def _safe_uuid(val: str) -> UUID:
    try:
        return UUID(val)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Malformed issue identifier") from exc


async def build_dev_fix_snippet(
    db: AsyncSession,
    client_id: UUID,
    finding_row: Any,
) -> dict[str, Any]:
    """Build a tailored, copy-paste code fix and PR-ready dev brief for a technical audit finding."""
    client_row = (
        await db.execute(
            text(
                """
                SELECT c.name, c.primary_domain, bp.positioning
                FROM clients c
                LEFT JOIN brand_profiles bp ON bp.client_id = c.id
                WHERE c.id = :cid
                """
            ),
            {"cid": str(client_id)},
        )
    ).first()
    brand_name = str(client_row.name) if client_row else "Your Brand"
    domain = str(client_row.primary_domain) if client_row else "example.com"
    base_url = _default_site_url(domain)
    positioning = str(client_row.positioning) if client_row and client_row.positioning else f"{brand_name} official website."
    target_url = str(finding_row.url or base_url)
    rule = str(finding_row.rule)

    snippet_lang = "html"
    filename = f"fix-{rule.replace('_', '-')}.md"
    if rule in ("missing_json_ld", "missing_org_schema", "jsonld_parse_error", "jsonld_missing_context", "jsonld_missing_type", "organization_missing_name", "organization_missing_sameAs", "entity_name_mismatch"):
        org_obj = {
            "@context": "https://schema.org",
            "@type": "Organization",
            "name": brand_name,
            "url": base_url,
            "description": positioning[:220],
            "sameAs": [
                f"https://www.linkedin.com/company/{re.sub(r'[^a-z0-9]+', '-', brand_name.lower()).strip('-') or 'brand'}",
            ],
        }
        snippet_lang = "html"
        snippet_code = f'<script type="application/ld+json">\n{json.dumps(org_obj, indent=2)}\n</script>'
        instructions = f"Paste inside the <head> tag of {target_url} (and global site layout)."
    elif rule == "missing_faq_schema":
        faq_obj = {
            "@context": "https://schema.org",
            "@type": "FAQPage",
            "mainEntity": [
                {
                    "@type": "Question",
                    "name": f"What does {brand_name} do?",
                    "acceptedAnswer": {"@type": "Answer", "text": positioning[:260]},
                }
            ],
        }
        snippet_code = f'<script type="application/ld+json">\n{json.dumps(faq_obj, indent=2)}\n</script>'
        instructions = f"Add to {target_url} above </body>, keeping visible FAQ answers identical to JSON-LD."
    elif rule in ("missing_robots", "ai_bot_blocked", "robots_disallow_all", "robots_missing_sitemap"):
        snippet_lang = "txt"
        bot_lines = "\n".join(f"User-agent: {bot}\nAllow: /" for bot in PRIMARY_AI_BOTS)
        snippet_code = f"User-agent: *\nAllow: /\nDisallow: /admin/\n\n{bot_lines}\n\nSitemap: {base_url}/sitemap.xml"
        instructions = f"Deploy at {base_url}/robots.txt so search and AI bots can crawl public pages."
    elif rule == "missing_llms_txt":
        snippet_lang = "markdown"
        pub_rows = (
            await db.execute(
                text(
                    """
                    SELECT COALESCE(cv.title, ci.slug, 'Resource') AS title, ci.published_url
                    FROM content_items ci
                    LEFT JOIN content_versions cv ON cv.id = ci.current_version_id
                    WHERE ci.client_id = :cid AND ci.status = 'published' AND ci.published_url IS NOT NULL
                    ORDER BY ci.published_at DESC NULLS LAST
                    LIMIT 15
                    """
                ),
                {"cid": str(client_id)},
            )
        ).all()
        res_lines = "\n".join(f"- [{r.title}]({r.published_url})" for r in pub_rows) or f"- [Homepage]({base_url})"
        snippet_code = f"# {brand_name}\n\n> {positioning}\n\n## Canonical Resources\n{res_lines}\n"
        instructions = f"Serve as UTF-8 plain text at {base_url}/llms.txt."
    elif rule in ("missing_sitemap", "empty_sitemap"):
        snippet_lang = "xml"
        today = datetime.now(UTC).date().isoformat()
        snippet_code = (
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
            f"  <url>\n    <loc>{base_url}/</loc>\n    <lastmod>{today}</lastmod>\n  </url>\n"
            "</urlset>"
        )
        instructions = f"Host dynamically generated XML sitemap at {base_url}/sitemap.xml."
    elif rule in ("missing_title", "title_too_long"):
        snippet_code = f"<title>{brand_name} — {positioning[:45].strip()}</title>"
        instructions = f"Update the <title> on {target_url} to 50-60 characters including the brand name."
    elif rule in ("missing_description", "description_too_long", "site_wide_missing_descriptions"):
        snippet_code = f'<meta name="description" content="{positioning[:155].strip()}" />'
        instructions = f"Update <meta name=\"description\"> on {target_url} to 140-165 concise characters."
    elif rule == "missing_canonical":
        snippet_code = f'<link rel="canonical" href="{target_url}" />'
        instructions = f"Insert canonical link tag inside <head> of {target_url}."
    elif rule == "missing_og_title":
        snippet_code = (
            f'<meta property="og:title" content="{brand_name}" />\n'
            f'<meta property="og:description" content="{positioning[:155].strip()}" />\n'
            f'<meta property="og:url" content="{target_url}" />'
        )
        instructions = f"Add OpenGraph meta tags inside <head> of {target_url}."
    elif rule == "missing_lang_attr":
        snippet_code = '<html lang="en">'
        instructions = f"Set the root HTML lang attribute on {target_url}."
    elif rule in ("missing_h1", "multiple_h1"):
        snippet_code = f"<h1>{brand_name}: {positioning[:70].strip()}</h1>"
        instructions = f"Ensure {target_url} has exactly one visible <h1> matching the primary topic."
    else:
        snippet_lang = "markdown"
        action_hint = finding_row.suggested_fix or finding_row.detail
        snippet_code = f"Target URL: {target_url}\nRule: {rule}\nRecommended change: {action_hint}"
        instructions = "Apply this technical remediation on the origin application template/server."

    why = WHY_MATTERS_BY_RULE.get(rule, "Improves answer-engine crawlability and citation confidence.")
    dev_brief_md = "\n".join(
        [
            f"# Developer Fix Brief — {brand_name}",
            "",
            f"- **Rule:** `{rule}` ({finding_row.severity})",
            f"- **Target URL:** {target_url}",
            f"- **What is wrong:** {finding_row.detail}",
            f"- **Why it matters for AI visibility:** {why}",
            "",
            "## Implementation Instructions",
            instructions,
            "",
            "## Ready-to-Paste Snippet",
            f"```{snippet_lang}",
            snippet_code,
            "```",
            "",
            "After deploying, run **Verify this fix** in Footnote to confirm ONLY this rule passes live.",
            "",
        ]
    )
    return {
        "rule": rule,
        "target_url": target_url,
        "snippet_language": snippet_lang,
        "snippet_code": snippet_code,
        "instructions": instructions,
        "filename": filename,
        "dev_brief_md": dev_brief_md,
    }


async def list_unified_issues(db: AsyncSession, client_id: UUID) -> dict[str, Any]:
    """Merge audit findings, gaps, failed runs, stale content, and integrations into one prioritized queue."""
    issues: list[dict[str, Any]] = []
    cid = str(client_id)

    # 1. Latest finished audit findings
    latest_audit = (
        await db.execute(
            text(
                "SELECT id, finished_at, score FROM audits "
                "WHERE client_id = :cid AND finished_at IS NOT NULL "
                "ORDER BY started_at DESC LIMIT 1"
            ),
            {"cid": cid},
        )
    ).first()
    if latest_audit:
        af_rows = (
            await db.execute(
                text(
                    """
                    SELECT id, category, severity, url, rule, detail, fix_owner, status, suggested_fix,
                           verified_at, ignore_reason, verification_result, verification_detail, last_seen_at
                    FROM audit_findings
                    WHERE audit_id = :aid AND client_id = :cid
                    ORDER BY CASE severity WHEN 'critical' THEN 0 WHEN 'high' THEN 1 WHEN 'medium' THEN 2 ELSE 3 END, rule
                    """
                ),
                {"aid": str(latest_audit.id), "cid": cid},
            )
        ).all()
        for r in af_rows:
            sev = str(r.severity)
            base_score = _SEVERITY_WEIGHT.get(sev, 25)
            rule = str(r.rule)
            why = WHY_MATTERS_BY_RULE.get(rule, "Technical crawl/schema issue reducing AI engine readability.")
            evidence = [f"Detail: {r.detail}"]
            if r.url:
                evidence.append(f"URL: {r.url}")
            if r.suggested_fix:
                evidence.append(f"Recommendation: {r.suggested_fix}")
            issues.append(
                {
                    "issue_key": f"audit_finding:{r.id}",
                    "source_type": "audit_finding",
                    "source_id": str(r.id),
                    "audit_id": str(latest_audit.id),
                    "prompt_id": None,
                    "content_item_id": None,
                    "impact_score": base_score + (6 if r.status == "open" else 0),
                    "severity": sev,
                    "category": str(r.category),
                    "rule_or_type": rule,
                    "status": str(r.status),
                    "what_wrong": f"{rule.replace('_', ' ')}: {r.detail}",
                    "why_matters": why,
                    "evidence": evidence,
                    "url": r.url,
                    "owner": "client_dev",
                    "owner_label": "Client Developer",
                    "remediation_mode": "draft",
                    "action_label": "Generate fix for client developer",
                    "cannot_fix_reason": (
                        "Footnote does not have write access to the client's web server or HTML templates. "
                        "Generate a ready-to-paste fix for the client developer."
                    ),
                    "verify_supported": True,
                    "verification_result": r.verification_result,
                    "verification_detail": r.verification_detail,
                    "verified_at": r.verified_at.isoformat() if r.verified_at else None,
                    "ignore_reason": r.ignore_reason,
                    "manual_override": False,
                    "manual_override_reason": None,
                    "proof_runs": [],
                    "target_href": "/ops/fix#issues",
                }
            )

    # 2. Visibility gaps & slips
    gap_rows = (
        await db.execute(
            text(
                """
                SELECT g.id, g.prompt_id, p.text AS prompt_text, g.gap_type, g.details, g.status,
                       g.detected_at, g.ignore_reason, g.manual_override, g.manual_override_reason,
                       g.verification_result, g.verification_detail, g.verification_checked_at,
                       (SELECT ci.id FROM content_briefs cb
                        JOIN content_items ci ON ci.brief_id = cb.id
                        WHERE cb.client_id = g.client_id AND g.id = ANY(cb.gap_ids)
                        ORDER BY ci.created_at DESC LIMIT 1) AS linked_item_id
                FROM gaps g
                LEFT JOIN prompts p ON p.id = g.prompt_id
                WHERE g.client_id = :cid
                ORDER BY g.detected_at DESC
                LIMIT 100
                """
            ),
            {"cid": cid},
        )
    ).all()
    for r in gap_rows:
        gtype = str(r.gap_type)
        sev = "high" if gtype in ("slipped", "absent") else "medium"
        details = r.details if isinstance(r.details, dict) else {}
        proof_runs = details.get("proof_runs") if isinstance(details.get("proof_runs"), list) else []
        prompt_label = r.prompt_text or str(r.prompt_id or "Prompt")
        has_content_item = r.linked_item_id is not None
        if r.status in ("won", "dismissed"):
            remediation_mode = "cannot_fix"
            action_label = None
            cannot_fix_reason = (
                f"Closed manually ({r.manual_override_reason})"
                if r.manual_override and r.manual_override_reason
                else "Closed with proof." if r.status == "won" else f"Dismissed: {r.ignore_reason or 'no reason'}"
            )
        elif has_content_item or r.status == "verified_published":
            remediation_mode = "cannot_fix"
            action_label = None
            cannot_fix_reason = (
                "A targeted brief/content item already exists. Publish it and run 'Verify this fix' "
                "after collection runs to prove AI visibility and close this gap automatically."
            )
        else:
            remediation_mode = "do"
            action_label = "Fix now"
            cannot_fix_reason = None

        evidence = [f"Prompt: {prompt_label}"]
        if r.detected_at:
            evidence.append(f"Detected: {r.detected_at.date().isoformat()}")
        if proof_runs:
            evidence.append(f"Proof runs: {len(proof_runs)} recent answer(s) cited/mentioned brand")

        issues.append(
            {
                "issue_key": f"gap:{r.id}",
                "source_type": "gap",
                "source_id": str(r.id),
                "audit_id": None,
                "prompt_id": str(r.prompt_id) if r.prompt_id else None,
                "content_item_id": str(r.linked_item_id) if r.linked_item_id else None,
                "impact_score": _SEVERITY_WEIGHT[sev] + (8 if gtype == "slipped" and r.status == "open" else 0),
                "severity": sev,
                "category": "visibility_gap",
                "rule_or_type": gtype,
                "status": str(r.status),
                "what_wrong": f"{gtype.replace('_', ' ').title()}: {prompt_label}",
                "why_matters": WHY_MATTERS_BY_GAP.get(gtype, "AI engines are not crediting this brand for the prompt."),
                "evidence": evidence,
                "url": None,
                "owner": "agency_ops",
                "owner_label": "Agency Ops",
                "remediation_mode": remediation_mode,
                "action_label": action_label,
                "cannot_fix_reason": cannot_fix_reason,
                "verify_supported": bool(r.prompt_id),
                "verification_result": r.verification_result,
                "verification_detail": r.verification_detail,
                "verified_at": r.verification_checked_at.isoformat() if r.verification_checked_at else None,
                "ignore_reason": r.ignore_reason,
                "manual_override": bool(r.manual_override),
                "manual_override_reason": r.manual_override_reason,
                "proof_runs": proof_runs,
                "target_href": f"/ops/content/{r.linked_item_id}" if r.linked_item_id else "/ops/visibility#gaps",
            }
        )

    # 3. Failed / capped collection runs in last 7 days grouped by (prompt_id, engine)
    failed_rows = (
        await db.execute(
            text(
                """
                SELECT a.prompt_id, p.text AS prompt_text, a.engine,
                       COUNT(*) AS failed_count,
                       MAX(a.error) AS last_error,
                       MAX(a.collected_at) AS last_at
                FROM answers a
                JOIN prompts p ON p.id = a.prompt_id
                WHERE a.client_id = :cid
                  AND a.status::text IN ('failed', 'skipped_cap')
                  AND COALESCE(a.collected_at, a.run_day::timestamptz) >= now() - interval '7 days'
                  AND p.is_active = true
                  AND NOT EXISTS (
                    SELECT 1 FROM answers a2
                    WHERE a2.client_id = a.client_id
                      AND a2.prompt_id = a.prompt_id
                      AND a2.engine = a.engine
                      AND a2.status = 'succeeded'
                      AND COALESCE(a2.collected_at, a2.run_day::timestamptz) > COALESCE(a.collected_at, a.run_day::timestamptz)
                  )
                GROUP BY a.prompt_id, p.text, a.engine
                ORDER BY COUNT(*) DESC
                LIMIT 25
                """
            ),
            {"cid": cid},
        )
    ).all()
    for r in failed_rows:
        issues.append(
            {
                "issue_key": f"failed_run:{r.prompt_id}:{r.engine}",
                "source_type": "failed_run",
                "source_id": f"{r.prompt_id}:{r.engine}",
                "audit_id": None,
                "prompt_id": str(r.prompt_id),
                "content_item_id": None,
                "impact_score": 78,
                "severity": "high",
                "category": "collection",
                "rule_or_type": "failed_collection",
                "status": "open",
                "what_wrong": f"{r.failed_count} failed {r.engine} collection run(s) for '{r.prompt_text}'",
                "why_matters": "Failed runs are excluded from visibility and citation calculations until successfully re-collected.",
                "evidence": [
                    f"Engine: {r.engine}",
                    f"Last error: {(r.last_error or 'Execution failed')[:180]}",
                ],
                "url": None,
                "owner": "platform",
                "owner_label": "Platform (Footnote)",
                "remediation_mode": "do",
                "action_label": "Fix now",
                "cannot_fix_reason": None,
                "verify_supported": True,
                "verification_result": None,
                "verification_detail": None,
                "verified_at": None,
                "ignore_reason": None,
                "manual_override": False,
                "manual_override_reason": None,
                "proof_runs": [],
                "target_href": f"/ops/prompts/{r.prompt_id}",
            }
        )

    # 4. Stale / decaying content (pending refresh proposals)
    refresh_rows = (
        await db.execute(
            text(
                """
                SELECT rp.id, rp.content_item_id, rp.reason, rp.diff_summary, rp.status,
                       cv.title AS item_title, ci.slug AS item_slug, ci.decay_score, ci.published_url
                FROM refresh_proposals rp
                JOIN content_items ci ON ci.id = rp.content_item_id
                LEFT JOIN content_versions cv ON cv.id = ci.current_version_id
                WHERE rp.client_id = :cid AND rp.status = 'pending'
                ORDER BY ci.decay_score DESC NULLS LAST
                LIMIT 25
                """
            ),
            {"cid": cid},
        )
    ).all()
    for r in refresh_rows:
        label = r.item_title or r.item_slug or "Published article"
        reason_obj = r.reason if isinstance(r.reason, dict) else {}
        evidence = [r.diff_summary or "Content freshness/citation decay detected by scanner."]
        if r.decay_score is not None:
            evidence.append(f"Decay score: {round(float(r.decay_score) * 100)}%")
        if reason_obj.get("age_days"):
            evidence.append(f"Age: {reason_obj['age_days']} days since publish")
        issues.append(
            {
                "issue_key": f"stale_content:{r.id}",
                "source_type": "stale_content",
                "source_id": str(r.id),
                "audit_id": None,
                "prompt_id": None,
                "content_item_id": str(r.content_item_id),
                "impact_score": 52,
                "severity": "medium",
                "category": "content_decay",
                "rule_or_type": "refresh_proposal",
                "status": "open",
                "what_wrong": f"Stale content proposal pending: {label}",
                "why_matters": "Decaying articles lose AI engine citations to fresher competitor pages.",
                "evidence": evidence,
                "url": r.published_url,
                "owner": "platform",
                "owner_label": "Platform (Footnote)",
                "remediation_mode": "do",
                "action_label": "Fix now",
                "cannot_fix_reason": None,
                "verify_supported": True,
                "verification_result": None,
                "verification_detail": None,
                "verified_at": None,
                "ignore_reason": None,
                "manual_override": False,
                "manual_override_reason": None,
                "proof_runs": [],
                "target_href": f"/ops/content/{r.content_item_id}",
            }
        )

    # 5. Disconnected / failing integrations
    pt_rows = (
        await db.execute(
            text(
                """
                SELECT id, kind, name, last_test_status, last_test_error
                FROM publish_targets
                WHERE client_id = :cid AND (status != 'active' OR last_test_status = 'error')
                """
            ),
            {"cid": cid},
        )
    ).all()
    for r in pt_rows:
        issues.append(
            {
                "issue_key": f"integration:{r.id}",
                "source_type": "integration",
                "source_id": str(r.id),
                "audit_id": None,
                "prompt_id": None,
                "content_item_id": None,
                "impact_score": 48,
                "severity": "medium",
                "category": "integration",
                "rule_or_type": "publish_target_error",
                "status": "open",
                "what_wrong": f"Publishing target '{r.name or r.kind}' is in error/inactive state",
                "why_matters": "Approved content cannot auto-publish to the client CMS until the target credential passes verification.",
                "evidence": [f"Target type: {r.kind}", f"Error: {r.last_test_error or 'Connection test failed'}"],
                "url": None,
                "owner": "client_external",
                "owner_label": "Client / External Platform",
                "remediation_mode": "cannot_fix",
                "action_label": None,
                "cannot_fix_reason": "Footnote cannot mint external CMS API tokens automatically. Update credentials under Websites -> Publishing Targets.",
                "verify_supported": False,
                "verification_result": None,
                "verification_detail": None,
                "verified_at": None,
                "ignore_reason": None,
                "manual_override": False,
                "manual_override_reason": None,
                "proof_runs": [],
                "target_href": f"/ops/websites/{cid}",
            }
        )

    int_rows = (
        await db.execute(
            text("SELECT provider, status FROM integrations WHERE client_id = :cid"),
            {"cid": cid},
        )
    ).all()
    connected_provs = {str(r.provider) for r in int_rows if str(r.status) == "active"}
    if "gsc" not in connected_provs:
        issues.append(
            {
                "issue_key": "integration:gsc",
                "source_type": "integration",
                "source_id": "gsc",
                "audit_id": None,
                "prompt_id": None,
                "content_item_id": None,
                "impact_score": 25,
                "severity": "low",
                "category": "integration",
                "rule_or_type": "gsc_not_connected",
                "status": "open",
                "what_wrong": "Google Search Console (GSC) is not connected (or using synthetic telemetry)",
                "why_matters": "Live GSC impressions and clicks separate real search attribution from synthetic demo charts.",
                "evidence": ["Provider: gsc", "Current state: Not connected via OAuth"],
                "url": None,
                "owner": "client_external",
                "owner_label": "Client / Google Account",
                "remediation_mode": "cannot_fix",
                "action_label": None,
                "cannot_fix_reason": "Requires manual Google OAuth authorization by a property owner. Footnote never fabricates Google OAuth tokens.",
                "verify_supported": False,
                "verification_result": None,
                "verification_detail": None,
                "verified_at": None,
                "ignore_reason": None,
                "manual_override": False,
                "manual_override_reason": None,
                "proof_runs": [],
                "target_href": "/ops/results#search",
            }
        )

    issues.sort(key=lambda item: (-int(item["impact_score"]), item["source_type"], item["issue_key"]))
    unresolved_count = sum(1 for item in issues if item["status"] in ("open", "in_progress", "verified_published"))
    return {
        "client_id": cid,
        "total": len(issues),
        "unresolved": unresolved_count,
        "issues": issues,
    }


async def preview_issue_action(
    db: AsyncSession,
    client_id: UUID,
    issue_key: str,
    mode: str,
) -> ActionPreviewPayload:
    """Compute a dry-run preview for Fix now / Generate Dev Fix / Verify this fix."""
    src_type, parts = parse_issue_key(issue_key)
    cid = str(client_id)

    if mode == "verify":
        if src_type == "audit_finding":
            fid = _safe_uuid(parts[0])
            f = (
                await db.execute(
                    text("SELECT rule, url FROM audit_findings WHERE id = :fid AND client_id = :cid"),
                    {"fid": str(fid), "cid": cid},
                )
            ).first()
            if f is None:
                raise HTTPException(status_code=404, detail="Audit finding not found")
            return ActionPreviewPayload(
                action_key="fix.verify_finding",
                title=f"Verify Single Audit Rule: {f.rule}",
                kind="DO",
                summary=f"Fetches only {f.url or 'target page'} (1 request) and checks only rule '{f.rule}'.",
                what_will_happen=[
                    f"Perform 1 targeted HTTP check on {f.url or 'the audited URL'}.",
                    f"Evaluate only rule '{f.rule}' and set verification_result (verified_fixed / still_present / regressed).",
                ],
                what_will_not_change=[
                    "Does NOT run a full 20-page crawl or alter other audit findings.",
                    "Does NOT incur LLM API costs.",
                ],
                counts={"http_fetches": 1, "rules_checked": 1},
                estimated_api_calls=1,
                estimated_cost_usd=0.0,
                estimated_seconds=2,
                publishes_externally=False,
                reversible=True,
                reversibility_note="Status updates can be manually re-triaged if needed.",
            )
        if src_type == "gap":
            gid = _safe_uuid(parts[0])
            g = (
                await db.execute(
                    text("SELECT gap_type FROM gaps WHERE id = :gid AND client_id = :cid"),
                    {"gid": str(gid), "cid": cid},
                )
            ).first()
            if g is None:
                raise HTTPException(status_code=404, detail="Gap not found")
            return ActionPreviewPayload(
                action_key="fix.verify_gap",
                title="Verify Gap Visibility Against Recent Answers",
                kind="DO",
                summary="Inspects collected AI answers for this prompt and promotes the gap to Won automatically only if brand citations/mentions appear.",
                what_will_happen=[
                    "Query collected answers since gap detection for brand mentions and owned citations.",
                    "Automatically mark gap 'won' with proof runs if visibility recovered, else report 'still_present'.",
                ],
                what_will_not_change=[
                    "Does NOT trigger paid LLM collection runs.",
                    "Does NOT fabricate 'won' status without proof runs.",
                ],
                counts={"gap_type": g.gap_type, "llm_calls": 0},
                estimated_api_calls=0,
                estimated_cost_usd=0.0,
                estimated_seconds=1,
                publishes_externally=False,
                reversible=True,
                reversibility_note="Gap status can be re-evaluated at any time.",
            )
        return ActionPreviewPayload(
            action_key="fix.verify_generic",
            title="Verify Issue Resolution",
            kind="DO",
            summary="Re-checks database state for this single issue.",
            what_will_happen=["Read latest collection/refresh state and update verification result."],
            what_will_not_change=["Preserves all unrelated rows and content."],
            counts={"checks": 1},
            estimated_api_calls=0,
            estimated_cost_usd=0.0,
            estimated_seconds=1,
            publishes_externally=False,
            reversible=True,
            reversibility_note="Read-only check plus verification timestamp.",
        )

    if mode == "draft":
        return ActionPreviewPayload(
            action_key="fix.draft_dev_fix",
            title="Generate Client Developer Fix Snippet & Brief",
            kind="DRAFT",
            summary="Generates a ready-to-paste code fix and downloadable Markdown dev brief customized to this website.",
            what_will_happen=[
                "Build tailored JSON-LD / robots.txt / llms.txt / HTML meta snippet.",
                "Record a DRAFT activity event in the audit log.",
            ],
            what_will_not_change=[
                "Does NOT modify the client's website or origin server.",
                "Does NOT change finding status to 'fixed' — run Verify after developer deploys.",
            ],
            counts={"snippets": 1, "markdown_files": 1},
            estimated_api_calls=0,
            estimated_cost_usd=0.0,
            estimated_seconds=1,
            publishes_externally=False,
            reversible=True,
            reversibility_note="Draft artifact only; nothing published or overwritten.",
        )

    # mode == "apply"
    if src_type == "failed_run":
        return ActionPreviewPayload(
            action_key="fix.apply_failed_run",
            title="Re-Run Failed Collection Prompt",
            kind="DO",
            summary=f"Schedules a fresh collection pass for prompt {parts[0]} cleanly without deleting failed run logs.",
            what_will_happen=[
                "Schedule a new run index for the prompt across active engines.",
                "Compute fresh answers in the background worker.",
            ],
            what_will_not_change=[
                "Does NOT alter other prompts or overwrite historical failed run records.",
            ],
            counts={"prompts": 1},
            estimated_api_calls=1,
            estimated_cost_usd=0.02,
            estimated_seconds=8,
            publishes_externally=False,
            reversible=False,
            reversibility_note="Creates new answer rows in collection history.",
        )
    if src_type == "gap":
        return ActionPreviewPayload(
            action_key="fix.apply_gap_brief",
            title="Create Targeted Content Brief for Gap",
            kind="DO",
            summary="Creates a grounded content brief and pipeline item targeting this gap and marks the gap In Progress.",
            what_will_happen=[
                "Create 1 row in content_briefs linked to the gap and prompt.",
                "Create 1 pipeline item in Content Pipeline and transition the gap to 'in_progress'.",
            ],
            what_will_not_change=[
                "Does NOT publish anything externally without human signoff.",
                "Does NOT mark the gap 'won' — winning still requires live collection proof.",
            ],
            counts={"briefs_created": 1, "pipeline_items_created": 1},
            estimated_api_calls=0,
            estimated_cost_usd=0.0,
            estimated_seconds=1,
            publishes_externally=False,
            reversible=True,
            reversibility_note="Draft brief and pipeline item stay internal until approved and published.",
        )
    if src_type == "stale_content":
        return ActionPreviewPayload(
            action_key="fix.apply_refresh",
            title="Approve & Trigger Content Refresh",
            kind="DO",
            summary="Approves the pending refresh proposal and queues refreshed content republishing.",
            what_will_happen=[
                "Approve the refresh_proposal row and queue the updated version for publish verification.",
            ],
            what_will_not_change=["Keeps all earlier content versions in version history."],
            counts={"proposals": 1},
            estimated_api_calls=1,
            estimated_cost_usd=0.01,
            estimated_seconds=5,
            publishes_externally=True,
            publish_target_detail="Target CMS connected to the content item (if configured).",
            reversible=True,
            reversibility_note="Previous content version stays preserved and restorable.",
        )

    raise HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail="This issue cannot be auto-fixed by the platform.",
    )


async def apply_platform_fix(
    db: AsyncSession,
    client_id: UUID,
    issue_key: str,
    *,
    user_id: UUID,
    background: BackgroundTasks | None = None,
) -> dict[str, Any]:
    """Execute an honest DO remediation action for platform/agency-fixable issues."""
    src_type, parts = parse_issue_key(issue_key)
    cid = str(client_id)

    if src_type == "failed_run":
        pid = _safe_uuid(parts[0])
        p_row = (
            await db.execute(
                text("SELECT id, text FROM prompts WHERE id = :pid AND client_id = :cid AND is_active = true"),
                {"pid": str(pid), "cid": cid},
            )
        ).first()
        if p_row is None:
            raise HTTPException(status_code=404, detail="Active prompt not found")

        from services.api.app.routes.collection import _drain_queue, _get_queue
        from services.workers.app.worker import schedule_collection

        summary = await schedule_collection(
            {"redis": _get_queue()},
            cid,
            prompt_id=str(pid),
            trigger="fix_rerun",
            jitter_seconds=0.0,
            use_mock=False,
        )
        if background is not None:
            background.add_task(_drain_queue)
        await record_audit_event(
            db,
            actor=user_id,
            action="fix.rerun_collection",
            entity="prompt",
            entity_id=pid,
            meta={"client_id": cid, "issue_key": issue_key, "scheduled": int(summary["scheduled"])},
        )
        await db.commit()
        return {
            "issue_key": issue_key,
            "before": {"status": "failed"},
            "after": {"status": "queued", "scheduled": int(summary["scheduled"])},
            "detail": f"Scheduled {summary['scheduled']} replacement run(s) for '{p_row.text}'.",
            "target_href": f"/ops/prompts/{pid}",
        }

    if src_type == "gap":
        gid = _safe_uuid(parts[0])
        g = (
            await db.execute(
                text(
                    "SELECT g.id, g.prompt_id, g.status, p.text AS prompt_text "
                    "FROM gaps g LEFT JOIN prompts p ON p.id = g.prompt_id "
                    "WHERE g.id = :gid AND g.client_id = :cid"
                ),
                {"gid": str(gid), "cid": cid},
            )
        ).first()
        if g is None:
            raise HTTPException(status_code=404, detail="Gap not found")

        prev_status = str(g.status)
        prompt_text = g.prompt_text or "Visibility gap remediation"
        title = f"Answer-First Guide: {prompt_text[:90]}"
        slug = re.sub(r"[^a-z0-9]+", "-", prompt_text.lower()).strip("-")[:60] or f"gap-{str(gid)[:8]}"

        b_res = await db.execute(
            text(
                """
                INSERT INTO content_briefs
                    (client_id, title, angle, outline, sources, status, gap_ids, grounding_rules, created_by)
                VALUES
                    (:cid, :title, :angle, CAST(:outline AS jsonb), '[]'::jsonb,
                     'draft', :gap_ids, '{}'::jsonb, :uid)
                RETURNING id
                """
            ),
            {
                "cid": cid,
                "title": title,
                "angle": f"Close visibility gap on buyer query: {prompt_text}",
                "outline": json.dumps([f"Direct Answer: {prompt_text}", "Key Facts & Proof Points", "FAQs"]),
                "gap_ids": [str(gid)],
                "uid": str(user_id),
            },
        )
        brief_id: Any = b_res.scalar_one()

        if g.prompt_id:
            await db.execute(
                text("INSERT INTO content_brief_prompts (brief_id, prompt_id) VALUES (:bid, :pid) ON CONFLICT DO NOTHING"),
                {"bid": str(brief_id), "pid": str(g.prompt_id)},
            )

        item_res = await db.execute(
            text(
                """
                INSERT INTO content_items (client_id, brief_id, type, slug, status)
                VALUES (:cid, :bid, 'article', :slug, CAST('briefed' AS content_status_t))
                RETURNING id
                """
            ),
            {"cid": cid, "bid": str(brief_id), "slug": slug},
        )
        item_id: Any = item_res.scalar_one()

        await db.execute(
            text("UPDATE gaps SET status = 'in_progress' WHERE id = :gid AND client_id = :cid AND status = 'open'"),
            {"gid": str(gid), "cid": cid},
        )
        await record_audit_event(
            db,
            actor=user_id,
            action="fix.gap_brief_created",
            entity="gap",
            entity_id=gid,
            meta={"client_id": cid, "brief_id": str(brief_id), "content_item_id": str(item_id)},
        )
        await db.commit()
        return {
            "issue_key": issue_key,
            "before": {"status": prev_status, "brief_id": None},
            "after": {"status": "in_progress", "brief_id": str(brief_id), "content_item_id": str(item_id)},
            "detail": f"Created grounded brief '{title}' and queued it in Content Pipeline.",
            "target_href": f"/ops/content/{item_id}",
        }

    if src_type == "stale_content":
        pid = _safe_uuid(parts[0])
        from services.workers.app.refresh_scanner import approve_refresh_and_republish

        result = await approve_refresh_and_republish(
            proposal_id=pid,
            client_id=client_id,
            reviewer_id=user_id,
        )
        if "error" in result:
            raise HTTPException(status_code=404, detail=str(result["error"]))
        await record_audit_event(
            db,
            actor=user_id,
            action="fix.refresh_approved",
            entity="refresh_proposal",
            entity_id=pid,
            meta={"client_id": cid, "issue_key": issue_key},
        )
        await db.commit()
        return {
            "issue_key": issue_key,
            "before": {"status": "pending"},
            "after": {"status": "approved"},
            "detail": "Approved content refresh proposal and triggered updated content workflow.",
            "target_href": "/ops/content#pipeline",
        }

    raise HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail="This issue requires client-side/external changes; generate a developer fix instead.",
    )


async def generate_dev_fix(
    db: AsyncSession,
    client_id: UUID,
    issue_key: str,
    *,
    user_id: UUID,
) -> dict[str, Any]:
    """Generate a tailored DRAFT snippet & dev brief for an audit finding."""
    src_type, parts = parse_issue_key(issue_key)
    if src_type != "audit_finding":
        raise HTTPException(status_code=400, detail="Developer fix briefs apply to site audit findings.")
    fid = _safe_uuid(parts[0])
    row = (
        await db.execute(
            text(
                "SELECT id, audit_id, category, severity, rule, detail, url, suggested_fix "
                "FROM audit_findings WHERE id = :fid AND client_id = :cid"
            ),
            {"fid": str(fid), "cid": str(client_id)},
        )
    ).first()
    if row is None:
        raise HTTPException(status_code=404, detail="Audit finding not found")

    bundle = await build_dev_fix_snippet(db, client_id, row)
    await record_audit_event(
        db,
        actor=user_id,
        action="fix.dev_brief_generated",
        entity="audit_finding",
        entity_id=fid,
        meta={"client_id": str(client_id), "rule": row.rule, "target_url": bundle["target_url"]},
    )
    await db.commit()
    return {"issue_key": issue_key, **bundle}


async def verify_single_issue(
    db: AsyncSession,
    client_id: UUID,
    issue_key: str,
    *,
    user_id: UUID,
    transport: httpx.AsyncBaseTransport | None = None,
) -> dict[str, Any]:
    """Verify ONLY one issue (single rule HTTP check or latest prompt answers) cleanly."""
    src_type, parts = parse_issue_key(issue_key)
    cid = str(client_id)

    if src_type == "audit_finding":
        fid = _safe_uuid(parts[0])
        finding = (
            await db.execute(
                text(
                    "SELECT af.id, af.audit_id, af.rule, af.url, af.status, c.name, c.primary_domain "
                    "FROM audit_findings af JOIN clients c ON c.id = af.client_id "
                    "WHERE af.id = :fid AND af.client_id = :cid"
                ),
                {"fid": str(fid), "cid": cid},
            )
        ).first()
        if finding is None:
            raise HTTPException(status_code=404, detail="Audit finding not found")

        alias_rows = (
            await db.execute(
                text("SELECT alias FROM brand_aliases WHERE client_id = :cid ORDER BY is_primary DESC"),
                {"cid": cid},
            )
        ).all()
        entity_names = [str(finding.name)] + [str(r.alias) for r in alias_rows if r.alias]

        base = _default_site_url(str(finding.primary_domain))
        target = str(finding.url or base)
        rule = str(finding.rule)

        passed, check_detail = await audit_rule_on_target(
            rule=rule,
            target_url=target,
            base_url=base,
            entity_names=entity_names,
            transport=transport,
        )
        prev_status = str(finding.status)
        if passed:
            v_result = "verified_fixed"
            new_status = "fixed"
        elif prev_status == "fixed":
            v_result = "regressed"
            new_status = "open"
        else:
            v_result = "still_present"
            new_status = prev_status if prev_status in ("open", "in_progress", "ignored") else "open"

        await db.execute(
            text(
                """
                UPDATE audit_findings
                SET status = :st,
                    verification_result = :vr,
                    verification_detail = :vd,
                    verified_at = now(),
                    last_seen_at = CASE WHEN :vr IN ('still_present', 'regressed') THEN now() ELSE last_seen_at END
                WHERE id = :fid AND client_id = :cid
                """
            ),
            {"st": new_status, "vr": v_result, "vd": check_detail, "fid": str(fid), "cid": cid},
        )
        await record_audit_event(
            db,
            actor=user_id,
            action=f"fix.verify_{v_result}",
            entity="audit_finding",
            entity_id=fid,
            meta={"client_id": cid, "rule": rule, "before": prev_status, "after": new_status, "detail": check_detail},
        )
        await db.commit()
        return {
            "issue_key": issue_key,
            "before_status": prev_status,
            "after_status": new_status,
            "verification_result": v_result,
            "verification_detail": check_detail,
            "proof_runs": [],
        }

    if src_type == "gap":
        gid = _safe_uuid(parts[0])
        gap = (
            await db.execute(
                text(
                    "SELECT id, prompt_id, status, details, detected_at "
                    "FROM gaps WHERE id = :gid AND client_id = :cid"
                ),
                {"gid": str(gid), "cid": cid},
            )
        ).first()
        if gap is None:
            raise HTTPException(status_code=404, detail="Gap not found")
        if gap.prompt_id is None:
            raise HTTPException(status_code=400, detail="Gap has no linked prompt to verify against answers.")

        det_clause = (
            "AND COALESCE(a.collected_at, a.run_day::timestamptz) >= :det"
            if gap.detected_at is not None
            else ""
        )
        ans_params: dict[str, Any] = {"cid": cid, "pid": str(gap.prompt_id)}
        if gap.detected_at is not None:
            ans_params["det"] = gap.detected_at
        ans_rows = (
            await db.execute(
                text(
                    f"""
                    SELECT a.id, a.engine, a.run_index,
                           to_char(COALESCE(a.collected_at, a.run_day::timestamptz) AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS"Z"') AS collected_at,
                           EXISTS (SELECT 1 FROM brand_mentions bm WHERE bm.answer_id = a.id AND bm.entity_kind = 'brand') AS brand_mentioned,
                           EXISTS (SELECT 1 FROM answer_citations ac WHERE ac.answer_id = a.id AND ac.is_brand_owned) AS brand_cited
                    FROM answers a
                    WHERE a.client_id = :cid
                      AND a.prompt_id = :pid
                      AND a.status = 'succeeded'
                      {det_clause}
                    ORDER BY COALESCE(a.collected_at, a.run_day::timestamptz) DESC
                    LIMIT 12
                    """
                ),
                ans_params,
            )
        ).all()

        proof_runs = [
            {
                "answer_id": str(r.id),
                "engine": str(r.engine),
                "run_index": int(r.run_index),
                "collected_at": r.collected_at,
                "brand_mentioned": bool(r.brand_mentioned),
                "brand_cited": bool(r.brand_cited),
            }
            for r in ans_rows
            if r.brand_mentioned or r.brand_cited
        ]
        prev_status = str(gap.status)
        if proof_runs:
            v_result = "verified_fixed"
            new_status = "won"
            check_detail = (
                f"Proven recovered in {len(proof_runs)} collected answer(s) "
                f"(engines: {', '.join(sorted({p['engine'] for p in proof_runs}))})."
            )
        elif prev_status == "won":
            v_result = "regressed"
            new_status = "open"
            check_detail = "Previously won gap shows 0 brand mentions or citations in recent answers — reopened."
        else:
            v_result = "still_present"
            new_status = prev_status
            check_detail = (
                f"Checked {len(ans_rows)} recent answer(s) after detection: 0 brand mentions or owned citations found yet."
            )

        existing_details = dict(gap.details or {})
        existing_details["proof_runs"] = proof_runs

        await db.execute(
            text(
                """
                UPDATE gaps
                SET status = :st,
                    closed_at = CASE WHEN :st = 'won' THEN COALESCE(closed_at, now()) ELSE NULL END,
                    manual_override = CASE WHEN :st = 'won' THEN false ELSE manual_override END,
                    verification_result = :vr,
                    verification_detail = :vd,
                    verification_checked_at = now(),
                    details = CAST(:details AS jsonb)
                WHERE id = :gid AND client_id = :cid
                """
            ),
            {
                "st": new_status,
                "vr": v_result,
                "vd": check_detail,
                "details": json.dumps(existing_details),
                "gid": str(gid),
                "cid": cid,
            },
        )
        await record_audit_event(
            db,
            actor=user_id,
            action=f"gap.verify_{v_result}",
            entity="gap",
            entity_id=gid,
            meta={
                "client_id": cid,
                "before": prev_status,
                "after": new_status,
                "proof_run_count": len(proof_runs),
            },
        )
        await db.commit()
        return {
            "issue_key": issue_key,
            "before_status": prev_status,
            "after_status": new_status,
            "verification_result": v_result,
            "verification_detail": check_detail,
            "proof_runs": proof_runs,
        }

    if src_type == "failed_run":
        pid = _safe_uuid(parts[0])
        engine = parts[1] if len(parts) > 1 else ""
        latest = (
            await db.execute(
                text(
                    "SELECT status, collected_at FROM answers "
                    "WHERE client_id = :cid AND prompt_id = :pid AND engine = CAST(:eng AS engine_t) "
                    "ORDER BY COALESCE(collected_at, run_day::timestamptz) DESC LIMIT 1"
                ),
                {"cid": cid, "pid": str(pid), "eng": engine},
            )
        ).first()
        succeeded = bool(latest and str(latest.status) == "succeeded")
        v_result = "verified_fixed" if succeeded else "still_present"
        return {
            "issue_key": issue_key,
            "before_status": "open",
            "after_status": "fixed" if succeeded else "open",
            "verification_result": v_result,
            "verification_detail": (
                f"Latest {engine} run succeeded."
                if succeeded
                else f"Latest {engine} run status is '{latest.status if latest else 'missing'}'."
            ),
            "proof_runs": [],
        }

    if src_type == "stale_content":
        pid = _safe_uuid(parts[0])
        rp = (
            await db.execute(
                text(
                    "SELECT rp.status, ci.last_refreshed_at, rp.created_at "
                    "FROM refresh_proposals rp JOIN content_items ci ON ci.id = rp.content_item_id "
                    "WHERE rp.id = :pid AND rp.client_id = :cid"
                ),
                {"pid": str(pid), "cid": cid},
            )
        ).first()
        done = bool(rp and (rp.status == "approved" or (rp.last_refreshed_at and rp.last_refreshed_at > rp.created_at)))
        return {
            "issue_key": issue_key,
            "before_status": str(rp.status) if rp else "open",
            "after_status": "fixed" if done else "open",
            "verification_result": "verified_fixed" if done else "still_present",
            "verification_detail": "Refresh approved / article updated." if done else "Refresh proposal still pending.",
            "proof_runs": [],
        }

    raise HTTPException(status_code=400, detail="Verification is not supported for this issue type.")


async def mark_issue_status(
    db: AsyncSession,
    client_id: UUID,
    issue_key: str,
    *,
    new_status: str,
    reason: str | None,
    manual_override: bool,
    user_id: UUID,
) -> dict[str, Any]:
    """Explicit MARK status change enforcing recorded reasons on ignore/dismiss and manual gap win."""
    src_type, parts = parse_issue_key(issue_key)
    cid = str(client_id)
    clean_reason = (reason or "").strip()

    if new_status in ("ignored", "dismissed") and len(clean_reason) < 3:
        raise HTTPException(
            status_code=422,
            detail="Ignoring or dismissing an issue requires a recorded reason (at least 3 characters).",
        )

    if src_type == "audit_finding":
        if new_status not in ("open", "in_progress", "ignored"):
            raise HTTPException(
                status_code=422,
                detail="Audit findings cannot be manually marked fixed — run 'Verify this fix' after changes deploy.",
            )
        fid = _safe_uuid(parts[0])
        prev = (
            await db.execute(
                text("SELECT status, rule FROM audit_findings WHERE id = :fid AND client_id = :cid"),
                {"fid": str(fid), "cid": cid},
            )
        ).first()
        if prev is None:
            raise HTTPException(status_code=404, detail="Audit finding not found")

        await db.execute(
            text(
                """
                UPDATE audit_findings
                SET status = :st,
                    ignore_reason = CASE WHEN :st = 'ignored' THEN :reason ELSE NULL END
                WHERE id = :fid AND client_id = :cid
                """
            ),
            {"st": new_status, "reason": clean_reason or None, "fid": str(fid), "cid": cid},
        )
        await record_audit_event(
            db,
            actor=user_id,
            action=f"audit_finding.mark_{new_status}",
            entity="audit_finding",
            entity_id=fid,
            meta={"client_id": cid, "rule": prev.rule, "before": prev.status, "after": new_status, "reason": clean_reason or None},
        )
        await db.commit()
        return {
            "issue_key": issue_key,
            "before_status": str(prev.status),
            "after_status": new_status,
            "reason": clean_reason or None,
        }

    if src_type == "gap":
        if new_status == "won":
            if not manual_override or len(clean_reason) < 5:
                raise HTTPException(
                    status_code=422,
                    detail="Gaps close as 'won' automatically when collection answers prove visibility. Manual override requires manual_override=true and a reason (>= 5 chars).",
                )
        elif new_status not in ("open", "in_progress", "dismissed"):
            raise HTTPException(status_code=422, detail="Invalid gap status transition.")

        gid = _safe_uuid(parts[0])
        prev = (
            await db.execute(
                text("SELECT status FROM gaps WHERE id = :gid AND client_id = :cid"),
                {"gid": str(gid), "cid": cid},
            )
        ).first()
        if prev is None:
            raise HTTPException(status_code=404, detail="Gap not found")

        await db.execute(
            text(
                """
                UPDATE gaps
                SET status = :st,
                    closed_at = CASE WHEN :st IN ('won', 'dismissed') THEN now() ELSE NULL END,
                    ignore_reason = CASE WHEN :st = 'dismissed' THEN :reason ELSE NULL END,
                    manual_override = CASE WHEN :st = 'won' THEN true ELSE false END,
                    manual_override_reason = CASE WHEN :st = 'won' THEN :reason ELSE NULL END
                WHERE id = :gid AND client_id = :cid
                """
            ),
            {"st": new_status, "reason": clean_reason or None, "gid": str(gid), "cid": cid},
        )
        await record_audit_event(
            db,
            actor=user_id,
            action=f"gap.mark_{new_status}",
            entity="gap",
            entity_id=gid,
            meta={
                "client_id": cid,
                "before": prev.status,
                "after": new_status,
                "manual_override": new_status == "won",
                "reason": clean_reason or None,
            },
        )
        await db.commit()
        return {
            "issue_key": issue_key,
            "before_status": str(prev.status),
            "after_status": new_status,
            "reason": clean_reason or None,
            "manual_override": new_status == "won",
        }

    raise HTTPException(status_code=400, detail="Manual status marking applies to audit findings and gaps.")
