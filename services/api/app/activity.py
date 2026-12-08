"""Client-scoped activity feed aggregator for ActivityDrawer ('What happened')."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


async def fetch_client_activity(
    db: AsyncSession,
    client_id: UUID,
    *,
    org_id: UUID | None = None,
    limit: int = 40,
) -> list[dict[str, Any]]:
    """Aggregate recent persisted receipts across audit_log, agent_runs, collection_batches, audits, publications, and memos."""
    cid = str(client_id)
    oid = str(org_id) if org_id else None
    items: list[dict[str, Any]] = []

    org_clause = "OR (a.org_id = CAST(:oid AS uuid) AND a.meta->>'client_id' IS NULL)" if oid else ""
    audit_params: dict[str, Any] = {"cid_match": cid, "lim": limit}
    if oid:
        audit_params["oid"] = oid

    # 1. audit_log events matching this client or org-level events
    audit_rows = (
        await db.execute(
            text(
                f"""
                SELECT a.id, a.at, a.action, a.entity, a.entity_id, a.meta, u.email AS actor_email
                FROM audit_log a
                LEFT JOIN auth.users u ON u.id = a.actor
                WHERE (a.meta->>'client_id' = :cid_match {org_clause})
                ORDER BY a.at DESC
                LIMIT :lim
                """
            ),
            audit_params,
        )
    ).mappings().all()
    for r in audit_rows:
        meta = r["meta"] if isinstance(r["meta"], dict) else {}
        cost_val = meta.get("cost_usd")
        summary_parts: list[str] = [f"{r['entity']}: {r['action']}"]
        if meta.get("before") is not None or meta.get("after") is not None:
            summary_parts.append(f"before={meta.get('before')} -> after={meta.get('after')}")
        elif meta.get("before_limits") is not None and meta.get("after_limits") is not None:
            summary_parts.append(f"caps: {meta.get('before_limits')} -> {meta.get('after_limits')}")
        if meta.get("counts"):
            summary_parts.append(f"counts={meta.get('counts')}")
        items.append(
            {
                "id": f"audit_log:{r['id']}",
                "at": r["at"].isoformat() if r["at"] else "",
                "actor": r["actor_email"] or "Operator",
                "kind": "DRAFT" if "draft" in str(r["action"]) or "brief" in str(r["action"]) else ("MARK" if "mark" in str(r["action"]) or "waive" in str(r["action"]) else "DO"),
                "title": str(r["action"]).replace(".", " · ").replace("_", " ").title(),
                "summary": " | ".join(summary_parts),
                "status": "succeeded",
                "cost_usd": float(cost_val) if cost_val is not None else None,
                "tokens": None,
                "before": meta.get("before") or meta.get("before_limits"),
                "after": meta.get("after") or meta.get("after_limits"),
                "counts": meta.get("counts"),
                "href": "/ops/settings#audit-log",
                "source": "audit_log",
            }
        )

    # 2. agent_runs (briefs, drafts, research, memory ingest)
    run_rows = (
        await db.execute(
            text(
                """
                SELECT id, agent, model, tokens_in, tokens_out, cost_usd, status,
                       COALESCE(finished_at, started_at) AS at
                FROM agent_runs
                WHERE client_id = :cid
                ORDER BY COALESCE(finished_at, started_at) DESC
                LIMIT :lim
                """
            ),
            {"cid": cid, "lim": limit},
        )
    ).mappings().all()
    for r in run_rows:
        tok = (int(r["tokens_in"] or 0) + int(r["tokens_out"] or 0)) or None
        kind = "DRAFT" if r["agent"] in ("brief", "draft", "research", "memo") else "DO"
        items.append(
            {
                "id": f"agent_run:{r['id']}",
                "at": r["at"].isoformat() if r["at"] else "",
                "actor": f"{r['agent']} agent ({r['model'] or 'default'})",
                "kind": kind,
                "title": f"{str(r['agent']).title()} Agent Execution",
                "summary": f"Model: {r['model'] or 'default'} · Status: {r['status']}",
                "status": str(r["status"]),
                "cost_usd": float(r["cost_usd"]) if r["cost_usd"] is not None else None,
                "tokens": tok,
                "href": "/ops/content#pipeline" if r["agent"] in ("brief", "draft") else "/ops/visibility#prompts",
                "source": "agent_runs",
            }
        )

    # 3. collection_batches
    batch_rows = (
        await db.execute(
            text(
                """
                SELECT id, scheduled_for, status, stats,
                       COALESCE(finished_at, started_at, scheduled_for::timestamptz) AS at
                FROM collection_batches
                WHERE client_id = :cid
                ORDER BY COALESCE(finished_at, started_at, scheduled_for::timestamptz) DESC
                LIMIT :lim
                """
            ),
            {"cid": cid, "lim": limit},
        )
    ).mappings().all()
    for r in batch_rows:
        items.append(
            {
                "id": f"batch:{r['id']}",
                "at": r["at"].isoformat() if r["at"] else "",
                "actor": "Collector Worker",
                "kind": "DO",
                "title": f"Prompt Collection Batch ({r['scheduled_for']})",
                "summary": f"Collection status: {r['status']}",
                "status": str(r["status"]),
                "cost_usd": None,
                "tokens": None,
                "href": "/ops/visibility#runs",
                "source": "collection_batches",
            }
        )

    # 4. audits
    audit_run_rows = (
        await db.execute(
            text(
                """
                SELECT id, score, rerun_of, COALESCE(finished_at, started_at) AS at
                FROM audits
                WHERE client_id = :cid
                ORDER BY COALESCE(finished_at, started_at) DESC
                LIMIT :lim
                """
            ),
            {"cid": cid, "lim": limit},
        )
    ).mappings().all()
    for r in audit_run_rows:
        sc = f"{round(float(r['score']))}/100" if r["score"] is not None else "running"
        items.append(
            {
                "id": f"site_audit:{r['id']}",
                "at": r["at"].isoformat() if r["at"] else "",
                "actor": "Site Crawler",
                "kind": "DO",
                "title": "Site Audit Re-run" if r["rerun_of"] else "Live Site Audit",
                "summary": f"AEO Readiness Score: {sc}",
                "status": "succeeded" if r["score"] is not None else "running",
                "cost_usd": 0.0,
                "tokens": None,
                "href": "/ops/fix#crawl",
                "source": "audits",
            }
        )

    # 5. publications
    pub_rows = (
        await db.execute(
            text(
                """
                SELECT p.id, p.content_item_id, COALESCE(ci.slug, p.url, 'Content Item') AS title, p.status, p.url, p.published_at AS at
                FROM publications p
                LEFT JOIN content_items ci ON ci.id = p.content_item_id
                WHERE p.client_id = :cid
                ORDER BY p.published_at DESC NULLS LAST
                LIMIT :lim
                """
            ),
            {"cid": cid, "lim": limit},
        )
    ).mappings().all()
    for r in pub_rows:
        items.append(
            {
                "id": f"pub:{r['id']}",
                "at": r["at"].isoformat() if r["at"] else "",
                "actor": "CMS Publisher",
                "kind": "DO",
                "title": f"Published: {r['title'] or 'Content Item'}",
                "summary": str(r["url"] or f"Status: {r['status']}"),
                "status": str(r["status"]),
                "cost_usd": None,
                "tokens": None,
                "href": f"/ops/content/{r['content_item_id']}",
                "source": "publications",
            }
        )

    # 6. memos & reports
    memo_rows = (
        await db.execute(
            text(
                """
                SELECT id, period_start, period_end, status,
                       COALESCE(published_at, period_end::timestamptz, period_start::timestamptz) AS at
                FROM memos
                WHERE client_id = :cid
                ORDER BY COALESCE(published_at, period_end::timestamptz, period_start::timestamptz) DESC NULLS LAST
                LIMIT :lim
                """
            ),
            {"cid": cid, "lim": limit},
        )
    ).mappings().all()
    for r in memo_rows:
        period_label = (
            f"{r['period_start']} to {r['period_end']}"
            if r["period_start"] and r["period_end"]
            else "Executive Memo"
        )
        items.append(
            {
                "id": f"memo:{r['id']}",
                "at": r["at"].isoformat() if r["at"] else "",
                "actor": "Memo Workflow",
                "kind": "DRAFT" if r["status"] == "draft" else "DO",
                "title": f"Memo: {period_label}",
                "summary": f"Status: {r['status']}",
                "status": str(r["status"]),
                "cost_usd": None,
                "tokens": None,
                "href": "/ops/results#memos",
                "source": "memos",
            }
        )

    items.sort(key=lambda x: str(x["at"] or ""), reverse=True)
    return items[:limit]
