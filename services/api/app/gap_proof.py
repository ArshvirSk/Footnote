"""Shared PRD 1.7 gap auto-win proof evaluator.

A visibility gap only closes as ``won`` automatically when ALL of the following hold:
1. At least one linked content item has ``status = 'published'`` with a recorded ``published_at``.
2. Only real (non-simulated / non-mock) succeeded answer runs collected AFTER ``published_at`` are counted.
3. For at least one ``(prompt, engine)`` pair, answers span ``>= 2`` distinct calendar days after publish.
4. Brand mention or owned-URL citation occurs in ``>= 50%`` of those post-publish runs on that engine.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession


@dataclass
class GapProofResult:
    qualified: bool
    verification_result: str  # "verified_fixed" | "still_present" | "regressed"
    detail: str
    proof_runs: list[dict[str, Any]]
    qualifying_engines: list[str]
    excluded_simulated_runs: int
    has_published_item: bool
    published_at: str | None


async def evaluate_gap_proof(
    db: AsyncSession | AsyncConnection,
    client_id: UUID | str,
    gap_id: UUID | str,
    *,
    prompt_id: UUID | str | None = None,
    previous_status: str = "open",
) -> GapProofResult:
    """Evaluate strictly whether a gap has earned automatic ``won`` status."""
    cid = str(client_id)
    gid = str(gap_id)

    if prompt_id is None:
        g_row = (
            await db.execute(
                text("SELECT prompt_id, status FROM gaps WHERE id = :gid AND client_id = :cid"),
                {"gid": gid, "cid": cid},
            )
        ).first()
        if g_row is None:
            return GapProofResult(
                qualified=False,
                verification_result="still_present",
                detail="Gap record not found.",
                proof_runs=[],
                qualifying_engines=[],
                excluded_simulated_runs=0,
                has_published_item=False,
                published_at=None,
            )
        prompt_id = g_row.prompt_id
        previous_status = str(g_row.status)

    if prompt_id is None:
        return GapProofResult(
            qualified=False,
            verification_result="still_present",
            detail="Gap has no linked prompt to verify against answers.",
            proof_runs=[],
            qualifying_engines=[],
            excluded_simulated_runs=0,
            has_published_item=False,
            published_at=None,
        )

    pid = str(prompt_id)

    # Rule 1: Must have a linked content item in 'published' status with published_at
    pub_row = (
        await db.execute(
            text(
                """
                SELECT MIN(ci.published_at) AS first_published_at,
                       COUNT(DISTINCT ci.id) AS published_count
                FROM content_items ci
                WHERE ci.client_id = :cid
                  AND ci.status = 'published'
                  AND ci.published_at IS NOT NULL
                  AND (
                      EXISTS (
                          SELECT 1 FROM content_briefs cb
                          WHERE cb.id = ci.brief_id
                            AND cb.client_id = :cid
                            AND CAST(:gid AS uuid) = ANY(cb.gap_ids)
                      )
                      OR EXISTS (
                          SELECT 1 FROM gaps g
                          WHERE g.id = CAST(:gid AS uuid)
                            AND g.client_id = :cid
                            AND g.published_content_id = ci.id
                      )
                      OR EXISTS (
                          SELECT 1 FROM content_prompt_map cpm
                          WHERE cpm.content_item_id = ci.id
                            AND cpm.prompt_id = CAST(:pid AS uuid)
                      )
                  )
                """
            ),
            {"cid": cid, "gid": gid, "pid": pid},
        )
    ).first()

    if not pub_row or not pub_row.first_published_at:
        return GapProofResult(
            qualified=False,
            verification_result="regressed" if previous_status == "won" else "still_present",
            detail="Requires a linked content item with status 'published' before post-publish collection proof can pass.",
            proof_runs=[],
            qualifying_engines=[],
            excluded_simulated_runs=0,
            has_published_item=False,
            published_at=None,
        )

    published_at = pub_row.first_published_at
    published_iso = published_at.isoformat() if hasattr(published_at, "isoformat") else str(published_at)

    # Count simulated/mock runs excluded from proof in that post-publish window
    sim_count = int(
        (
            await db.execute(
                text(
                    """
                    SELECT COUNT(*)
                    FROM answers a
                    WHERE a.client_id = :cid
                      AND a.prompt_id = :pid
                      AND a.status = 'succeeded'
                      AND COALESCE(a.collected_at, a.run_day::timestamptz) >= :pub_at
                      AND (
                          COALESCE(a.model_label, '') LIKE '%-mock'
                          OR COALESCE((a.raw_json->>'mock')::boolean, false) = true
                          OR a.mode::text = 'mock'
                      )
                    """
                ),
                {"cid": cid, "pid": pid, "pub_at": published_at},
            )
        ).scalar()
        or 0
    )

    # Rule 2 & 3 & 4: Real (non-simulated) runs strictly on/after publish, grouped per engine across >= 2 distinct days
    ans_rows = (
        await db.execute(
            text(
                """
                SELECT a.id,
                       a.engine::text AS engine,
                       a.run_index,
                       COALESCE(a.run_day, (a.collected_at AT TIME ZONE 'UTC')::date) AS eff_day,
                       to_char(COALESCE(a.collected_at, a.run_day::timestamptz) AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS"Z"') AS collected_at,
                       EXISTS (
                           SELECT 1 FROM brand_mentions bm
                           WHERE bm.answer_id = a.id AND bm.entity_kind = 'brand'
                       ) AS brand_mentioned,
                       EXISTS (
                           SELECT 1 FROM answer_citations ac
                           WHERE ac.answer_id = a.id AND ac.is_brand_owned
                       ) AS brand_cited
                FROM answers a
                JOIN clients c ON c.id = a.client_id
                WHERE a.client_id = :cid
                  AND a.prompt_id = :pid
                  AND a.status = 'succeeded'
                  AND c.is_demo = false
                  AND COALESCE(a.collected_at, a.run_day::timestamptz) >= :pub_at
                  AND COALESCE(a.model_label, '') NOT LIKE '%-mock'
                  AND COALESCE((a.raw_json->>'mock')::boolean, false) = false
                  AND a.mode::text != 'mock'
                ORDER BY COALESCE(a.collected_at, a.run_day::timestamptz) DESC
                """
            ),
            {"cid": cid, "pid": pid, "pub_at": published_at},
        )
    ).all()

    if not ans_rows:
        msg = (
            f"Excluded {sim_count} simulated (-mock) run(s); 0 real collection runs recorded after publish ({published_iso[:10]})."
            if sim_count > 0
            else f"0 real collection runs recorded after content publish ({published_iso[:10]})."
        )
        return GapProofResult(
            qualified=False,
            verification_result="regressed" if previous_status == "won" else "still_present",
            detail=msg,
            proof_runs=[],
            qualifying_engines=[],
            excluded_simulated_runs=sim_count,
            has_published_item=True,
            published_at=published_iso,
        )

    by_engine: dict[str, list[Any]] = {}
    for row in ans_rows:
        by_engine.setdefault(str(row.engine), []).append(row)

    qualifying_engines: list[str] = []
    proof_runs: list[dict[str, Any]] = []
    best_summary: list[str] = []

    for eng, rows in sorted(by_engine.items()):
        total = len(rows)
        hits = [r for r in rows if r.brand_mentioned or r.brand_cited]
        distinct_days = len({r.eff_day for r in rows if r.eff_day is not None})
        pct = round((len(hits) / total) * 100, 1) if total > 0 else 0.0
        best_summary.append(f"{eng}: {len(hits)}/{total} ({pct}%) over {distinct_days}d")

        if distinct_days >= 2 and (len(hits) * 2) >= total and len(hits) > 0:
            qualifying_engines.append(eng)
            for r in hits:
                proof_runs.append(
                    {
                        "answer_id": str(r.id),
                        "engine": str(r.engine),
                        "run_index": int(r.run_index),
                        "day": r.eff_day.isoformat() if r.eff_day else None,
                        "collected_at": r.collected_at,
                        "brand_mentioned": bool(r.brand_mentioned),
                        "brand_cited": bool(r.brand_cited),
                    }
                )

    if qualifying_engines:
        return GapProofResult(
            qualified=True,
            verification_result="verified_fixed",
            detail=(
                f"Proven recovered on {', '.join(qualifying_engines)} after publish ({published_iso[:10]}): "
                f"{'; '.join(best_summary)}."
            ),
            proof_runs=proof_runs[:12],
            qualifying_engines=qualifying_engines,
            excluded_simulated_runs=sim_count,
            has_published_item=True,
            published_at=published_iso,
        )

    return GapProofResult(
        qualified=False,
        verification_result="regressed" if previous_status == "won" else "still_present",
        detail=(
            f"Not yet proven across >= 2 days at >= 50% per engine after publish ({published_iso[:10]}): "
            f"{'; '.join(best_summary)}."
            + (f" ({sim_count} simulated run(s) excluded.)" if sim_count > 0 else "")
        ),
        proof_runs=[],
        qualifying_engines=[],
        excluded_simulated_runs=sim_count,
        has_published_item=True,
        published_at=published_iso,
    )
