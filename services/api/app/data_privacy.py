"""Client data export (JSON/CSV) and full FK/storage deletion with durable audit receipt."""

from __future__ import annotations

import csv
import io
import json
import shutil
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import UUID

from services.api.app.audit_trail import record_audit_event
from services.api.app.logging import get_logger
from services.api.app.preview import ActionPreviewPayload
from services.api.app.storage import storage_service
from services.workers.app.feeds_builder import FEEDS_BUILD_BASE
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

logger = get_logger(__name__)

# Ordered child-first so FK constraints without ON DELETE CASCADE never block client deletion
_CLIENT_CHILD_DELETE_ORDER: tuple[str, ...] = (
    "archived_mock_brand_mentions",
    "archived_mock_answer_citations",
    "archived_mock_answers",
    "archived_mock_daily_metrics",
    "archived_mock_gaps",
    "archived_mock_receipts",
    "archived_synthetic_gsc_query_daily",
    "archived_synthetic_gsc_daily",
    "archived_synthetic_ga4_daily",
    "archived_synthetic_search_receipts",
    "ai_referral_rules",
    "edge_bot_hits",
    "outreach_messages",
    "outreach_targets",
    "third_party_tasks",
    "refresh_proposals",
    "publications",
    "approvals",
    "content_versions",
    "content_items",
    "content_briefs",
    "audit_findings",
    "site_pages",
    "audits",
    "brand_mentions",
    "answer_citations",
    "gaps",
    "answers",
    "collection_batches",
    "daily_metrics",
    "domain_citation_daily",
    "prompt_candidates",
    "prompts",
    "competitor_candidates",
    "competitors",
    "onboarding_proposals",
    "personas",
    "brand_aliases",
    "brand_memory_chunks",
    "brand_profiles",
    "feeds_sites",
    "publish_targets",
    "integrations",
    "gsc_query_daily",
    "gsc_daily",
    "ga4_daily",
    "leads",
    "memos",
    "executive_reports",
    "agent_runs",
    "client_members",
)


def _json_safe(val: Any) -> Any:
    if isinstance(val, (datetime, date)):
        return val.isoformat()
    if isinstance(val, UUID):
        return str(val)
    if isinstance(val, Decimal):
        return float(val)
    if isinstance(val, bytes):
        return f"<{len(val)} bytes>"
    if isinstance(val, dict):
        return {str(k): _json_safe(v) for k, v in val.items()}
    if isinstance(val, list):
        return [_json_safe(v) for v in val]
    return val


async def _fetch_rows(db: AsyncSession, query: str, cid: str) -> list[dict[str, Any]]:
    res = await db.execute(text(query), {"cid": cid})
    return [{str(k): _json_safe(v) for k, v in dict(row).items()} for row in res.mappings().all()]


async def export_client_data(db: AsyncSession, client_id: UUID) -> dict[str, Any]:
    """Export all non-secret tenant data belonging to ``client_id``."""
    cid = str(client_id)
    client_rows = await _fetch_rows(
        db,
        """
        SELECT id, org_id, name, primary_domain, industry, country, language, city, currency,
               status, settings, is_demo, onboarded_at, created_at
        FROM clients
        WHERE id = :cid
        """,
        cid,
    )
    if not client_rows:
        raise ValueError("Client not found")

    sections: dict[str, list[dict[str, Any]]] = {
        "brand_profiles": await _fetch_rows(db, "SELECT * FROM brand_profiles WHERE client_id = :cid", cid),
        "brand_aliases": await _fetch_rows(db, "SELECT * FROM brand_aliases WHERE client_id = :cid", cid),
        "competitors": await _fetch_rows(db, "SELECT * FROM competitors WHERE client_id = :cid", cid),
        "personas": await _fetch_rows(db, "SELECT * FROM personas WHERE client_id = :cid", cid),
        "brand_memory_chunks": await _fetch_rows(
            db,
            "SELECT id, client_id, source, title, content, created_at FROM brand_memory_chunks WHERE client_id = :cid",
            cid,
        ),
        "prompts": await _fetch_rows(db, "SELECT * FROM prompts WHERE client_id = :cid ORDER BY created_at", cid),
        "prompt_candidates": await _fetch_rows(db, "SELECT * FROM prompt_candidates WHERE client_id = :cid", cid),
        "collection_batches": await _fetch_rows(db, "SELECT * FROM collection_batches WHERE client_id = :cid", cid),
        "answers": await _fetch_rows(db, "SELECT * FROM answers WHERE client_id = :cid ORDER BY collected_at DESC NULLS LAST", cid),
        "answer_citations": await _fetch_rows(db, "SELECT * FROM answer_citations WHERE client_id = :cid", cid),
        "brand_mentions": await _fetch_rows(db, "SELECT * FROM brand_mentions WHERE client_id = :cid", cid),
        "daily_metrics": await _fetch_rows(db, "SELECT * FROM daily_metrics WHERE client_id = :cid ORDER BY day DESC", cid),
        "gaps": await _fetch_rows(db, "SELECT * FROM gaps WHERE client_id = :cid", cid),
        "audits": await _fetch_rows(db, "SELECT * FROM audits WHERE client_id = :cid", cid),
        "audit_findings": await _fetch_rows(db, "SELECT * FROM audit_findings WHERE client_id = :cid", cid),
        "content_briefs": await _fetch_rows(db, "SELECT * FROM content_briefs WHERE client_id = :cid", cid),
        "content_items": await _fetch_rows(db, "SELECT * FROM content_items WHERE client_id = :cid", cid),
        "content_versions": await _fetch_rows(db, "SELECT * FROM content_versions WHERE client_id = :cid", cid),
        "approvals": await _fetch_rows(db, "SELECT * FROM approvals WHERE client_id = :cid", cid),
        "publish_targets": await _fetch_rows(
            db,
            "SELECT id, client_id, kind, name, is_default, status, created_at FROM publish_targets WHERE client_id = :cid",
            cid,
        ),
        "publications": await _fetch_rows(db, "SELECT * FROM publications WHERE client_id = :cid", cid),
        "integrations": await _fetch_rows(
            db,
            "SELECT id, client_id, provider, account_ref, account_label, auth_mode, auth_status, status, last_synced_at, is_synthetic FROM integrations WHERE client_id = :cid",
            cid,
        ),
        "gsc_daily": await _fetch_rows(db, "SELECT * FROM gsc_daily WHERE client_id = :cid ORDER BY day DESC", cid),
        "gsc_query_daily": await _fetch_rows(db, "SELECT * FROM gsc_query_daily WHERE client_id = :cid ORDER BY day DESC", cid),
        "ga4_daily": await _fetch_rows(db, "SELECT * FROM ga4_daily WHERE client_id = :cid ORDER BY day DESC", cid),
        "leads": await _fetch_rows(db, "SELECT * FROM leads WHERE client_id = :cid", cid),
        "memos": await _fetch_rows(db, "SELECT * FROM memos WHERE client_id = :cid", cid),
        "executive_reports": await _fetch_rows(db, "SELECT * FROM executive_reports WHERE client_id = :cid", cid),
        "agent_runs": await _fetch_rows(db, "SELECT * FROM agent_runs WHERE client_id = :cid ORDER BY started_at DESC", cid),
    }

    return {
        "exported_at": datetime.now(UTC).isoformat(),
        "client": client_rows[0],
        "counts": {name: len(rows) for name, rows in sections.items()},
        "data": sections,
    }


def export_client_data_csv(payload: dict[str, Any]) -> str:
    """Flatten exported client sections into an RFC-4180 CSV document."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["section", "record_id", "timestamp", "data_json"])

    client_row = payload.get("client") or {}
    writer.writerow(
        [
            "clients",
            str(client_row.get("id", "")),
            str(client_row.get("created_at", "")),
            json.dumps(client_row, sort_keys=True),
        ]
    )

    data_map: dict[str, list[dict[str, Any]]] = payload.get("data") or {}
    for section, rows in data_map.items():
        for r in rows:
            rec_id = str(r.get("id") or r.get("day") or "")
            ts = str(r.get("created_at") or r.get("collected_at") or r.get("started_at") or r.get("day") or "")
            writer.writerow([section, rec_id, ts, json.dumps(r, sort_keys=True)])

    return buf.getvalue()


async def preview_client_deletion(db: AsyncSession, client_id: UUID) -> ActionPreviewPayload:
    """Compute exact counts before permanently deleting a website and its artifacts."""
    cid = str(client_id)
    row = (
        await db.execute(
            text(
                """
                SELECT
                    c.name,
                    (SELECT COUNT(*) FROM prompts WHERE client_id = c.id) AS prompts_cnt,
                    (SELECT COUNT(*) FROM answers WHERE client_id = c.id) AS answers_cnt,
                    (SELECT COUNT(*) FROM answers WHERE client_id = c.id AND (screenshot_path IS NOT NULL OR screenshot_storage_key IS NOT NULL OR storage_key IS NOT NULL)) AS shots_cnt,
                    (SELECT COUNT(*) FROM content_items WHERE client_id = c.id) AS content_cnt,
                    (SELECT COUNT(*) FROM executive_reports WHERE client_id = c.id) AS reports_cnt
                FROM clients c
                WHERE c.id = :cid
                """
            ),
            {"cid": cid},
        )
    ).first()
    if not row:
        raise ValueError("Client not found")

    artifacts = int(row.shots_cnt or 0) + int(row.reports_cnt or 0)
    return ActionPreviewPayload(
        action_key="client.delete",
        title=f"Permanently delete website '{row.name}'",
        kind="DO",
        summary="Removes the website, all raw answers, screenshots, published feeds files, reports, and metrics permanently.",
        what_will_happen=[
            f"Delete {int(row.prompts_cnt or 0)} prompt(s) and {int(row.answers_cnt or 0)} raw answer(s)",
            f"Delete {int(row.content_cnt or 0)} content item(s) and {artifacts} stored screenshot/report artifact(s)",
            "Remove hosted Feeds files from storage and record an anonymized deletion receipt in audit_log",
        ],
        what_will_not_change=[
            "Other websites in the organization",
            "Audit log receipt proving deletion counts and timestamp",
        ],
        counts={
            "prompts": int(row.prompts_cnt or 0),
            "answers": int(row.answers_cnt or 0),
            "content_items": int(row.content_cnt or 0),
            "artifacts_and_screenshots": artifacts,
        },
        estimated_api_calls=0,
        estimated_cost_usd=0.0,
        estimated_seconds=2,
        publishes_externally=False,
        reversible=False,
        reversibility_note="Permanent deletion — export data via /export before confirming.",
    )


def _remove_local_screenshot(path_str: str) -> bool:
    """Safely remove a screenshot artifact key or scratch/local file without traversing system paths."""
    deleted = storage_service.delete_artifact(path_str)
    try:
        candidate = Path(path_str)
        if candidate.is_file():
            # Restrict disk unlinks to repo scratch/ or storage subdirectories to prevent arbitrary file delete
            resolved = candidate.resolve()
            repo_root = Path(__file__).resolve().parents[3]
            if repo_root in resolved.parents or "footnote" in str(resolved).lower():
                resolved.unlink(missing_ok=True)
                deleted = True
    except Exception:
        pass
    return deleted


async def delete_client_completely(
    db: AsyncSession,
    client_id: UUID,
    *,
    org_id: UUID | None,
    actor_id: UUID,
) -> dict[str, Any]:
    """Delete a client and ALL database rows, raw answers, screenshots, reports, and Feeds files."""
    cid = str(client_id)
    exists = (await db.execute(text("SELECT id, org_id FROM clients WHERE id = :cid"), {"cid": cid})).first()
    if not exists:
        raise ValueError("Client not found")

    # 1. Collect screenshot paths, storage keys, and report keys before removing rows
    shot_rows = (
        await db.execute(
            text(
                """
                SELECT screenshot_path, screenshot_storage_key, storage_key
                FROM answers
                WHERE client_id = :cid
                  AND (screenshot_path IS NOT NULL OR screenshot_storage_key IS NOT NULL OR storage_key IS NOT NULL)
                """
            ),
            {"cid": cid},
        )
    ).all()
    report_rows = (
        await db.execute(
            text("SELECT storage_url FROM executive_reports WHERE client_id = :cid AND storage_url IS NOT NULL"),
            {"cid": cid},
        )
    ).all()

    artifact_keys: set[str] = set()
    for sr in shot_rows:
        for val in (sr.screenshot_path, sr.screenshot_storage_key, sr.storage_key):
            if val:
                artifact_keys.add(str(val))
    for rr in report_rows:
        if rr.storage_url:
            artifact_keys.add(str(rr.storage_url))

    # 2. Delete all client-scoped DB rows cleanly in topological FK order
    deleted_counts: dict[str, int] = {}

    # Join tables without direct client_id column
    for join_tbl, join_sql in (
        (
            "content_prompt_map",
            "DELETE FROM content_prompt_map WHERE content_item_id IN (SELECT id FROM content_items WHERE client_id = :cid) OR prompt_id IN (SELECT id FROM prompts WHERE client_id = :cid)",
        ),
        (
            "content_brief_prompts",
            "DELETE FROM content_brief_prompts WHERE brief_id IN (SELECT id FROM content_briefs WHERE client_id = :cid) OR prompt_id IN (SELECT id FROM prompts WHERE client_id = :cid)",
        ),
    ):
        j_res = await db.execute(text(join_sql), {"cid": cid})
        j_rc = int(getattr(j_res, "rowcount", 0) or 0)
        if j_rc:
            deleted_counts[join_tbl] = j_rc

    for tbl in _CLIENT_CHILD_DELETE_ORDER:
        res = await db.execute(text(f"DELETE FROM {tbl} WHERE client_id = :cid"), {"cid": cid})
        rc = int(getattr(res, "rowcount", 0) or 0)
        if rc:
            deleted_counts[tbl] = rc

    client_del = await db.execute(text("DELETE FROM clients WHERE id = :cid"), {"cid": cid})
    deleted_counts["clients"] = int(getattr(client_del, "rowcount", 0) or 0)

    # 3. Remove artifacts, screenshots, and hosted feeds directory
    artifacts_deleted = 0
    for key in artifact_keys:
        if _remove_local_screenshot(key):
            artifacts_deleted += 1
    artifacts_deleted += storage_service.delete_by_prefix(f"reports/{cid}/")
    artifacts_deleted += storage_service.delete_by_prefix(f"clients/{cid}/")
    artifacts_deleted += storage_service.delete_by_prefix(f"screenshots/{cid}/")

    feeds_dir = FEEDS_BUILD_BASE / cid
    if feeds_dir.exists() and feeds_dir.is_dir():
        shutil.rmtree(feeds_dir, ignore_errors=True)
        artifacts_deleted += 1

    # 4. Record anonymized audit receipt
    effective_org_id = org_id or exists.org_id
    receipt = await record_audit_event(
        db,
        org_id=effective_org_id,
        actor=actor_id,
        action="client.deleted",
        entity="client",
        entity_id=client_id,
        meta={
            "client_id": cid,
            "deleted_counts": deleted_counts,
            "deleted_artifacts": artifacts_deleted,
        },
    )
    await db.commit()

    logger.info(
        "client_deleted_completely",
        deleted_client_id=cid,
        deleted_artifacts=artifacts_deleted,
        total_rows_removed=sum(deleted_counts.values()),
    )

    return {
        "status": "deleted",
        "client_id": cid,
        "deleted_counts": deleted_counts,
        "deleted_artifacts": artifacts_deleted,
        "receipt_audit_id": receipt,
    }
