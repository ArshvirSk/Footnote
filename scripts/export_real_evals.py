"""Export real non-mock succeeded LLM answers into packages/evals/real_golden_set.json.

Every exported item is stamped with ``needs_human_review: true`` and includes the
parser's proposed mention, position, sentiment, and citations for human audit.
Exits non-zero cleanly if zero real LLM answers exist (never exports mock rows).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
from pathlib import Path

import asyncpg
from dotenv import load_dotenv

load_dotenv(".env", override=True)

OUT_PATH = Path(__file__).resolve().parents[1] / "packages" / "evals" / "real_golden_set.json"


async def export_real_cases(client_id: str | None, limit: int) -> list[dict[str, object]]:
    raw_url = os.getenv("DATABASE_URL_UNPOOLED") or os.getenv("DATABASE_URL_SYNC") or os.getenv("DATABASE_URL") or ""
    dsn = raw_url.replace("postgresql+asyncpg://", "postgresql://")
    if not dsn:
        raise RuntimeError("DATABASE_URL / DATABASE_URL_UNPOOLED must be configured")

    conn = await asyncpg.connect(dsn)
    try:
        where_client = "AND a.client_id = $1" if client_id else ""
        params: list[object] = [client_id, limit] if client_id else [limit]
        limit_idx = "$2" if client_id else "$1"
        rows = await conn.fetch(
            f"""
            SELECT a.id::text AS answer_id,
                   a.client_id::text AS client_id,
                   c.name AS brand_name,
                   a.engine::text AS engine,
                   a.model_label,
                   a.raw_text,
                   COALESCE((
                       SELECT json_agg(ac.url ORDER BY ac.position NULLS LAST)
                       FROM answer_citations ac WHERE ac.answer_id = a.id
                   ), '[]'::json) AS citations,
                   (
                       SELECT json_build_object(
                           'mentioned', true,
                           'rank', bm.rank_in_answer,
                           'recommended', bm.recommended,
                           'sentiment', bm.sentiment::text
                       )
                       FROM brand_mentions bm
                       WHERE bm.answer_id = a.id AND bm.entity_kind = 'brand'
                       LIMIT 1
                   ) AS proposed_brand_mention
            FROM answers a
            JOIN clients c ON c.id = a.client_id
            WHERE a.status = 'succeeded'
              AND c.is_demo = false
              AND COALESCE(a.model_label, '') NOT LIKE '%-mock'
              AND COALESCE((a.raw_json->>'mock')::boolean, false) = false
              AND a.mode::text != 'mock'
              AND length(COALESCE(a.raw_text, '')) >= 40
              {where_client}
            ORDER BY a.collected_at DESC NULLS LAST
            LIMIT {limit_idx}
            """,
            *params,
        )

        cases: list[dict[str, object]] = []
        for idx, r in enumerate(rows, start=1):
            bm = r["proposed_brand_mention"] or {"mentioned": False, "rank": None, "recommended": False, "sentiment": "neutral"}
            cites = r["citations"] if isinstance(r["citations"], list) else json.loads(str(r["citations"]))
            cases.append(
                {
                    "id": f"real_{idx:02d}_{r['engine']}_{r['answer_id'][:8]}",
                    "source_type": "real",
                    "needs_human_review": True,
                    "answer_id": r["answer_id"],
                    "client_id": r["client_id"],
                    "brand_name": r["brand_name"],
                    "aliases": [],
                    "engine": r["engine"],
                    "model_label": r["model_label"],
                    "answer_text": r["raw_text"],
                    "expect_none": not bool(bm.get("mentioned")),
                    "expected_position": bm.get("rank"),
                    "expected_recommended": bool(bm.get("recommended", False)),
                    "expected_sentiment": str(bm.get("sentiment") or "neutral"),
                    "expected_citations": cites,
                }
            )
        return cases
    finally:
        await conn.close()


def main() -> int:
    parser = argparse.ArgumentParser(description="Export real non-mock answers into packages/evals/real_golden_set.json")
    parser.add_argument("--client", default=None, help="Filter to a single client UUID (e.g. Pilot Client)")
    parser.add_argument("--limit", type=int, default=30, help="Number of real answers to export (default 30)")
    args = parser.parse_args()

    cases = asyncio.run(export_real_cases(args.client, args.limit))
    payload = {
        "dataset_type": "real",
        "needs_human_review": True,
        "status": "ready_for_human_review" if cases else "blocked_no_funded_real_llm_answers",
        "count": len(cases),
        "cases": cases,
    }
    OUT_PATH.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(f"Exported {len(cases)} real case(s) to {OUT_PATH} (needs_human_review=True).")
    if not cases:
        print("ERROR: 0 real non-mock succeeded answers found in DB. Top up provider credits before running collection.", flush=True)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
