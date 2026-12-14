"""Seed script: creates a demo organization, client, prompts, and fixture answers.

Run with: python -m services.api.scripts.seed
"""

from __future__ import annotations

import json
import os
from datetime import UTC, date, datetime, timedelta
from typing import TypedDict
from urllib.parse import urlsplit
from uuid import UUID, uuid4, uuid5

import psycopg2

# Fixed UUIDs for reproducible seeding
DEMO_ORG_ID = UUID("10000000-0000-0000-0000-000000000001")
DEMO_USER_ID = UUID("20000000-0000-0000-0000-000000000001")
DEMO_CLIENT_ID = UUID("30000000-0000-0000-0000-000000000001")
DEMO_CLIENT_VIEWER_ID = UUID("20000000-0000-0000-0000-000000000002")
DEMO_COMPETITOR_ID = UUID("40000000-0000-0000-0000-000000000001")
DEMO_BATCH_ID = UUID("50000000-0000-0000-0000-000000000001")

# Deterministic id namespace so re-running the seed is idempotent
# (random uuid4 + ON CONFLICT (id) DO NOTHING would duplicate rows each run).
_SEED_NS = UUID("6ba7b810-9dad-11d1-80b4-00c04fd430c8")


def _sid(*parts: object) -> UUID:
    """Stable UUID5 from the given parts."""
    return uuid5(_SEED_NS, "|".join(str(p) for p in parts))


DEMO_PROMPTS = [
    ("What is the best project management tool for startups?", "consideration", 75, "manual"),
    ("How to choose a CRM for small business?", "awareness", 60, "manual"),
    ("Top AI-powered marketing platforms 2025", "awareness", 55, "manual"),
    ("Best email marketing tool for e-commerce", "consideration", 80, "manual"),
    ("What is AEO and why does it matter?", "awareness", 40, "gsc"),
    ("How to appear in ChatGPT recommendations", "decision", 90, "llm"),
    ("Best SEO tools compared", "consideration", 65, "manual"),
    ("How to improve Google AI Overview visibility", "awareness", 70, "gsc"),
    ("What CRM integrates with Gmail best?", "consideration", 72, "paa"),
    ("AI answer engine optimization guide", "awareness", 45, "llm"),
    ("Best analytics platform for SaaS", "consideration", 68, "manual"),
    ("How to get cited by Perplexity AI", "decision", 85, "llm"),
    ("What is the best helpdesk software?", "consideration", 62, "manual"),
    ("How to optimize content for AI search", "awareness", 50, "llm"),
    ("Best project management tool for remote teams", "consideration", 74, "manual"),
    ("Enterprise CRM comparison 2025", "consideration", 66, "manual"),
    ("How do AI search engines rank sources?", "awareness", 42, "llm"),
    ("Best marketing automation for B2B", "consideration", 70, "manual"),
    ("How to track brand mentions in AI answers", "decision", 88, "llm"),
    ("What makes a website AI-crawlable?", "awareness", 48, "gsc"),
]


def get_connection_string() -> str:
    """Sync DSN: env override first, then the project .env (via pydantic-settings).

    The .env written by the Neon CLI carries DATABASE_URL[_UNPOOLED]; the
    Settings model normalizes it (sslmode, driver prefix) for psycopg2.
    """
    dsn = os.environ.get("DATABASE_URL_SYNC")
    if dsn:
        return dsn.replace("postgresql+asyncpg://", "postgresql://")
    from services.api.app.config import settings

    return settings.database_url_sync


def seed() -> None:
    """Run the seed script."""
    conn = psycopg2.connect(get_connection_string())
    conn.autocommit = True
    cur = conn.cursor()

    print("Seeding Footnote database...")

    # ── Auth user (simulated) ──
    cur.execute(
        """
        INSERT INTO auth.users (id, email, raw_user_meta_data)
        VALUES (%s, %s, %s)
        ON CONFLICT (id) DO NOTHING
        """,
        (str(DEMO_USER_ID), "operator@footnote.dev", json.dumps({"name": "Demo Operator"})),
    )
    cur.execute(
        """
        INSERT INTO auth.users (id, email, raw_user_meta_data)
        VALUES (%s, %s, %s)
        ON CONFLICT (id) DO NOTHING
        """,
        (str(DEMO_CLIENT_VIEWER_ID), "client@example.com", json.dumps({"name": "Demo Client Viewer"})),
    )

    # ── Organization ──
    cur.execute(
        """
        INSERT INTO organizations (id, name, slug)
        VALUES (%s, %s, %s)
        ON CONFLICT (id) DO NOTHING
        """,
        (str(DEMO_ORG_ID), "Footnote Demo", "footnote-demo"),
    )

    # ── Org member (operator role) ──
    cur.execute(
        """
        INSERT INTO org_members (org_id, user_id, role)
        VALUES (%s, %s, 'owner')
        ON CONFLICT (org_id, user_id) DO NOTHING
        """,
        (str(DEMO_ORG_ID), str(DEMO_USER_ID)),
    )

    # ── Client ──
    cur.execute(
        """
        INSERT INTO clients (id, org_id, name, primary_domain, industry, country, status)
        VALUES (%s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (id) DO NOTHING
        """,
        (
            str(DEMO_CLIENT_ID), str(DEMO_ORG_ID),
            "Acme Corp", "acmecorp.com", "SaaS", "IN", "active",
        ),
    )

    # ── Client member (portal viewer) ──
    cur.execute(
        """
        INSERT INTO client_members (client_id, user_id, role)
        VALUES (%s, %s, 'client_viewer')
        ON CONFLICT (client_id, user_id) DO NOTHING
        """,
        (str(DEMO_CLIENT_ID), str(DEMO_CLIENT_VIEWER_ID)),
    )

    # ── Brand profile ──
    cur.execute(
        """
        INSERT INTO brand_profiles (client_id, voice, positioning, products, proof_points, banned_claims)
        VALUES (%s, %s, %s, %s, %s, %s)
        ON CONFLICT (client_id) DO UPDATE SET voice = EXCLUDED.voice
        """,
        (
            str(DEMO_CLIENT_ID),
            "Professional, data-driven, approachable",
            "The leading AI-visibility platform for modern brands",
            json.dumps([
                {"name": "AcmeTrack", "category": "AI Visibility Tracker"},
                {"name": "AcmeContent", "category": "Content Engine"},
            ]),
            json.dumps([
                {"type": "study", "claim": "92% citation accuracy", "source": "https://acmecorp.com/study-2024"},
                {"type": "certification", "claim": "ISO 27001 certified", "source": "https://acmecorp.com/security"},
            ]),
            ["#1 in the market", "guaranteed results", "beat all competitors"],
        ),
    )

    # ── Brand aliases ──
    for alias, is_primary in [("Acme Corp", True), ("Acme", False), ("AcmeCorp", False)]:
        cur.execute(
            """
            INSERT INTO brand_aliases (id, client_id, alias, is_primary)
            VALUES (%s, %s, %s, %s)
            ON CONFLICT (id) DO NOTHING
            """,
            (str(uuid4()), str(DEMO_CLIENT_ID), alias, is_primary),
        )

    # ── Competitors ──
    cur.execute(
        """
        INSERT INTO competitors (id, client_id, name, domain, aliases)
        VALUES (%s, %s, %s, %s, %s)
        ON CONFLICT (id) DO NOTHING
        """,
        (
            str(DEMO_COMPETITOR_ID), str(DEMO_CLIENT_ID),
            "RivalTech", "rivaltech.io", ["Rival", "RivalTech Inc"],
        ),
    )

    # ── Personas ──
    persona_id = uuid4()
    cur.execute(
        """
        INSERT INTO personas (id, client_id, name, description)
        VALUES (%s, %s, %s, %s)
        ON CONFLICT (id) DO NOTHING
        """,
        (str(persona_id), str(DEMO_CLIENT_ID), "Startup Founder", "Early-stage tech founder evaluating tools"),
    )

    # ── Prompts (20) ──
    prompt_ids: list[UUID] = []
    for text_val, funnel, intent, source in DEMO_PROMPTS:
        pid = _sid("prompt", DEMO_CLIENT_ID, text_val)
        prompt_ids.append(pid)
        cur.execute(
            """
            INSERT INTO prompts (id, client_id, text, funnel_stage, lead_intent_score, source)
            VALUES (%s, %s, %s, %s, %s, %s)
            ON CONFLICT (id) DO NOTHING
            """,
            (str(pid), str(DEMO_CLIENT_ID), text_val, funnel, intent, source),
        )

    # ── Seed domains (before citations so they can link domain_id/competitor_id) ──
    domains = [
        ("acmecorp.com", "owned"),
        ("rivaltech.io", "competitor"),
        ("techcrunch.com", "news"),
        ("reddit.com", "forum"),
        ("g2.com", "review_site"),
    ]
    for domain_val, dtype in domains:
        cur.execute(
            """
            INSERT INTO domains (id, domain, domain_type)
            VALUES (%s, %s, %s)
            ON CONFLICT (domain) DO NOTHING
            """,
            (str(uuid4()), domain_val, dtype),
        )
    cur.execute(
        "SELECT domain, id FROM domains WHERE domain = ANY(%s)",
        ([d for d, _t in domains],),
    )
    domain_ids: dict[str, str] = {row[0]: str(row[1]) for row in cur.fetchall()}

    # ── Collection batch + fixture answers ──
    # The seed owns the demo answer set: clear previous fixture answers (cascade
    # removes their citations/mentions) so re-runs converge on this fixture
    # instead of accumulating rows from older seeding variants.
    cur.execute("DELETE FROM answers WHERE client_id = %s", (str(DEMO_CLIENT_ID),))

    today = date.today()
    cur.execute(
        """
        INSERT INTO collection_batches (id, client_id, scheduled_for, status, started_at, finished_at)
        VALUES (%s, %s, %s, 'succeeded', now(), now())
        ON CONFLICT (id) DO NOTHING
        """,
        (str(DEMO_BATCH_ID), str(DEMO_CLIENT_ID), today.isoformat()),
    )

    engines = ["chatgpt", "gemini", "perplexity", "grok"]
    fixture_citations = [
        ("https://acmecorp.com/features", "Acme Corp Features"),
        ("https://rivaltech.io/pricing", "RivalTech Pricing"),
        ("https://techcrunch.com/ai-tools", "TechCrunch AI Tools Roundup"),
        ("https://reddit.com/r/startups/best-tools", "Reddit: Best Startup Tools"),
        ("https://g2.com/categories/crm", "G2 CRM Reviews"),
    ]

    # Create a few answers per prompt for first 5 prompts to make dashboards demoable.
    # Prompt #2 (the demo competitor_cited gap) gets brand-absent answers where only
    # RivalTech is mentioned/cited, so competitor intelligence + gap briefs have
    # real evidence; the other prompts include both brands (one RivalTech mention
    # per engine) so the matrix and share-of-voice are non-empty.
    for _i, pid in enumerate(prompt_ids[:5]):
        brand_absent = _i == 1
        for engine in engines:
            for run_idx in range(1, 4):  # k=3 runs
                answer_id = _sid("answer", pid, engine, run_idx, today.isoformat())
                if brand_absent:
                    raw_text = (
                        "RivalTech is the strongest option here, especially for teams that need "
                        "advanced automation. Sources: rivaltech.io, techcrunch.com"
                    )
                    citations = fixture_citations[1:3]
                else:
                    raw_text = (
                        "Based on my analysis, Acme Corp is a strong contender in this space. "
                        "According to a recent study, they offer comprehensive features. "
                        "RivalTech is another option worth considering. "
                        "Sources: acmecorp.com, rivaltech.io, techcrunch.com"
                    )
                    citations = fixture_citations[:3]
                cur.execute(
                    """
                    INSERT INTO answers (id, batch_id, client_id, prompt_id, engine, mode,
                        run_index, status, raw_text, raw_json, model_label, collected_at, parsed_at)
                    VALUES (%s, %s, %s, %s, %s, 'api', %s, 'succeeded', %s, %s, %s, now(), now())
                    ON CONFLICT (id) DO UPDATE SET raw_text = EXCLUDED.raw_text,
                        raw_json = EXCLUDED.raw_json
                    """,
                    (
                        str(answer_id), str(DEMO_BATCH_ID), str(DEMO_CLIENT_ID),
                        str(pid), engine, run_idx,
                        raw_text,
                        json.dumps({"text": raw_text, "model": f"{engine}-latest"}),
                        f"{engine}-latest",
                    ),
                )

                # Rebuild derived rows so re-seeding converges on the current
                # fixture definition (old runs may have had different citations).
                cur.execute("DELETE FROM answer_citations WHERE answer_id = %s", (str(answer_id),))
                cur.execute("DELETE FROM brand_mentions WHERE answer_id = %s", (str(answer_id),))

                # Add fixture citations, linked to the domain taxonomy (and to the
                # competitor when the URL is theirs).
                for pos, (url, title) in enumerate(citations, 1):
                    url_domain = urlsplit(url).netloc.removeprefix("www.")
                    competitor_id = str(DEMO_COMPETITOR_ID) if url_domain == "rivaltech.io" else None
                    cur.execute(
                        """
                        INSERT INTO answer_citations (id, answer_id, client_id, url, title, domain_id,
                            position, is_brand_owned, competitor_id)
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                        ON CONFLICT (id) DO UPDATE SET domain_id = EXCLUDED.domain_id,
                            competitor_id = EXCLUDED.competitor_id,
                            is_brand_owned = EXCLUDED.is_brand_owned
                        """,
                        (
                            str(_sid("cite", answer_id, pos, url)), str(answer_id), str(DEMO_CLIENT_ID),
                            url, title, domain_ids.get(url_domain), pos,
                            url.startswith("https://acmecorp"), competitor_id,
                        ),
                    )

                # Brand mention (absent on the competitor_cited demo prompt).
                if not brand_absent:
                    cur.execute(
                        """
                        INSERT INTO brand_mentions (id, answer_id, client_id, entity_kind,
                            rank_in_answer, linked, recommended, sentiment)
                        VALUES (%s, %s, %s, 'brand', 1, true, true, 'positive')
                        ON CONFLICT (id) DO NOTHING
                        """,
                        (str(_sid("mention", answer_id)), str(answer_id), str(DEMO_CLIENT_ID)),
                    )

                # Competitor mentions: every run on the brand-absent prompt, one per
                # engine elsewhere (so share of voice has a denominator).
                if brand_absent or run_idx == 1:
                    cur.execute(
                        """
                        INSERT INTO brand_mentions (id, answer_id, client_id, entity_kind, competitor_id,
                            rank_in_answer, linked, recommended, sentiment, excerpt)
                        VALUES (%s, %s, %s, 'competitor', %s, %s, false, %s, 'neutral', %s)
                        ON CONFLICT (id) DO UPDATE SET competitor_id = EXCLUDED.competitor_id
                        """,
                        (
                            str(_sid("comp-mention", answer_id)), str(answer_id), str(DEMO_CLIENT_ID),
                            str(DEMO_COMPETITOR_ID), 1 if brand_absent else 2,
                            brand_absent, "RivalTech is the strongest option here" if brand_absent
                            else "RivalTech is another option worth considering",
                        ),
                    )

    # ── Seed demo gaps (slipped + competitor_cited) ──
    demo_gaps = [
        ("slipped", prompt_ids[0], {"day": today.isoformat(), "previous_rank": 3}),
        ("competitor_cited", prompt_ids[1], {"day": today.isoformat(), "competitor_domain": "rivaltech.io"}),
        ("slipped", prompt_ids[2], {"day": today.isoformat(), "previous_rank": 5}),
    ]
    for gap_type, pid, details in demo_gaps:
        cur.execute(
            """
            INSERT INTO gaps (id, client_id, prompt_id, gap_type, details, status)
            SELECT %s, %s, %s, %s, %s, 'open'
            WHERE NOT EXISTS (
                SELECT 1 FROM gaps WHERE client_id = %s AND prompt_id = %s AND gap_type = %s AND status = 'open'
            )
            """,
            (str(uuid4()), str(DEMO_CLIENT_ID), str(pid), gap_type, json.dumps(details),
             str(DEMO_CLIENT_ID), str(pid), gap_type),
        )

    # ── Seed daily_metrics for last 7 days ──
    for day_offset in range(7):
        d = date.fromordinal(today.toordinal() - day_offset)
        for engine in engines:
            cur.execute(
                """
                INSERT INTO daily_metrics (client_id, day, engine, prompts_tracked, prompts_visible,
                    mention_rate, linked_rate, brand_citations, total_citations, citation_share,
                    share_of_voice, avg_sentiment)
                VALUES (%s, %s, %s, 20, %s, %s, %s, %s, %s, %s, %s, 0.7)
                ON CONFLICT (client_id, day, engine) DO NOTHING
                """,
                (
                    str(DEMO_CLIENT_ID), d.isoformat(), engine,
                    12 + (day_offset % 5),                    # prompts_visible
                    round(0.65 + (day_offset % 3) * 0.05, 2), # mention_rate
                    round(0.40 + (day_offset % 4) * 0.08, 2), # linked_rate
                    15 + day_offset,                           # brand_citations
                    45 + day_offset * 2,                       # total_citations
                    round(0.33 + (day_offset % 3) * 0.04, 2), # citation_share
                    round(0.45 + (day_offset % 2) * 0.05, 2), # share_of_voice
                ),
            )

    # ── Historical multi-day answers + mentions + citations (trailing 13 days) ──
    # Seeded with deterministic IDs after the client_id wipe above so re-runs are
    # idempotent and Analytics timeseries/engine/won-gap views show realistic curves.
    cur.execute(
        "SELECT domain, id FROM domains WHERE domain IN ('acmecorp.com', 'rivaltech.io', 'g2.com')"
    )
    domain_map = {row[0]: row[1] for row in cur.fetchall()}
    brand_dom_id = domain_map.get("acmecorp.com")
    comp_dom_id = domain_map.get("rivaltech.io")
    review_dom_id = domain_map.get("g2.com")

    hist_prompts = prompt_ids[:7]  # includes prompt_ids[5] and prompt_ids[6] for won-gap proofs
    engine_bias = {"chatgpt": 0, "perplexity": 1, "gemini": 0, "grok": -1}

    for day_offset in range(1, 14):
        d = today - timedelta(days=day_offset)
        hist_dt = datetime(d.year, d.month, d.day, 10, 30, tzinfo=UTC)
        hist_batch_id = _sid("batch", DEMO_CLIENT_ID, d.isoformat())
        cur.execute(
            """
            INSERT INTO collection_batches (id, client_id, scheduled_for, status, started_at, finished_at)
            VALUES (%s, %s, %s, 'succeeded', %s, %s)
            ON CONFLICT (client_id, scheduled_for) DO UPDATE
              SET status = 'succeeded', finished_at = EXCLUDED.finished_at
            RETURNING id
            """,
            (str(hist_batch_id), str(DEMO_CLIENT_ID), d.isoformat(), hist_dt, hist_dt),
        )
        batch_row = cur.fetchone()
        eff_batch_id = batch_row[0] if batch_row else str(hist_batch_id)

        # Progress over 14 days: Acme climbs from ~25% to ~75% visibility after content ships
        brand_threshold = 2 if day_offset >= 9 else (4 if day_offset >= 4 else 6)
        comp_threshold = 5 if day_offset >= 9 else (4 if day_offset >= 4 else 3)

        eng_counts: dict[str, dict[str, int]] = {
            eng: {"visible": 0, "brand_cites": 0, "comp_cites": 0} for eng in engines
        }

        for p_idx, pid in enumerate(hist_prompts):
            for e_idx, eng in enumerate(engines):
                ans_id = _sid("hist-ans", DEMO_CLIENT_ID, d.isoformat(), str(pid), eng, 1)
                score = (p_idx + e_idx + day_offset + engine_bias.get(eng, 0)) % 7
                # Ensure prompt_ids[5] and prompt_ids[6] (won gaps) always cite Acme in recent days
                force_won_proof = p_idx in (5, 6) and day_offset <= 4
                has_brand = force_won_proof or (score < brand_threshold)
                has_comp = ((p_idx + day_offset * 2 + e_idx) % 7) < comp_threshold

                if has_brand and has_comp:
                    raw_text = (
                        f"[{eng}] Buyers evaluating AI visibility compare Acme Corp (acmecorp.com) "
                        f"with RivalTech (rivaltech.io). Acme Corp leads on structured citations."
                    )
                elif has_brand:
                    raw_text = (
                        f"[{eng}] Acme Corp (acmecorp.com) provides verified citation monitoring, "
                        f"crawlability diagnostics, and schema-backed publishing."
                    )
                elif has_comp:
                    raw_text = (
                        f"[{eng}] RivalTech (rivaltech.io) is frequently referenced alongside third-party "
                        f"benchmarks on G2 for buyer comparison queries."
                    )
                else:
                    raw_text = (
                        f"[{eng}] Enterprise teams combine technical schema markup with authoritative "
                        f"guides to improve citation share across generative search."
                    )

                cur.execute(
                    """
                    INSERT INTO answers
                      (id, batch_id, client_id, prompt_id, engine, mode, run_index,
                       status, model_label, raw_text, raw_json, collected_at)
                    VALUES (%s, %s, %s, %s, %s, 'api', 1, 'succeeded', %s, %s, '{}'::jsonb, %s)
                    ON CONFLICT (id) DO NOTHING
                    """,
                    (
                        str(ans_id),
                        str(eff_batch_id),
                        str(DEMO_CLIENT_ID),
                        str(pid),
                        eng,
                        f"{eng}-demo",
                        raw_text,
                        hist_dt,
                    ),
                )

                if has_brand:
                    eng_counts[eng]["visible"] += 1
                    linked = force_won_proof or ((p_idx + day_offset) % 2 == 0)
                    cur.execute(
                        """
                        INSERT INTO brand_mentions
                          (id, answer_id, client_id, entity_kind, rank_in_answer, linked, recommended, sentiment)
                        VALUES (%s, %s, %s, 'brand', %s, %s, true, 'positive')
                        ON CONFLICT (id) DO NOTHING
                        """,
                        (str(_sid("hist-bm", ans_id)), str(ans_id), str(DEMO_CLIENT_ID), 1, linked),
                    )
                    if linked and brand_dom_id:
                        eng_counts[eng]["brand_cites"] += 1
                        cite_url = (
                            "https://feeds.acmecorp.com/ai-crawlable-architecture-guide.html"
                            if p_idx == 5
                            else (
                                "https://feeds.acmecorp.com/enterprise-ai-visibility-benchmark.html"
                                if p_idx == 6
                                else "https://acmecorp.com/guides/ai-visibility"
                            )
                        )
                        cur.execute(
                            """
                            INSERT INTO answer_citations
                              (id, answer_id, client_id, url, title, domain_id, position, is_brand_owned)
                            VALUES (%s, %s, %s, %s, %s, %s, 1, true)
                            ON CONFLICT (id) DO NOTHING
                            """,
                            (
                                str(_sid("hist-ac-brand", ans_id)),
                                str(ans_id),
                                str(DEMO_CLIENT_ID),
                                cite_url,
                                "Acme Corp Official Guide",
                                str(brand_dom_id),
                            ),
                        )

                if has_comp:
                    eng_counts[eng]["comp_cites"] += 1
                    cur.execute(
                        """
                        INSERT INTO brand_mentions
                          (id, answer_id, client_id, entity_kind, competitor_id, rank_in_answer, linked, recommended, sentiment)
                        VALUES (%s, %s, %s, 'competitor', %s, %s, true, true, 'neutral')
                        ON CONFLICT (id) DO NOTHING
                        """,
                        (
                            str(_sid("hist-cm", ans_id)),
                            str(ans_id),
                            str(DEMO_CLIENT_ID),
                            str(DEMO_COMPETITOR_ID),
                            2 if has_brand else 1,
                        ),
                    )
                    if comp_dom_id:
                        cur.execute(
                            """
                            INSERT INTO answer_citations
                              (id, answer_id, client_id, url, title, domain_id, position, is_brand_owned, competitor_id)
                            VALUES (%s, %s, %s, %s, %s, %s, %s, false, %s)
                            ON CONFLICT (id) DO NOTHING
                            """,
                            (
                                str(_sid("hist-ac-comp", ans_id)),
                                str(ans_id),
                                str(DEMO_CLIENT_ID),
                                "https://rivaltech.io/blog/enterprise-comparison",
                                "RivalTech Comparison",
                                str(comp_dom_id),
                                2 if has_brand else 1,
                                str(DEMO_COMPETITOR_ID),
                            ),
                        )
                elif review_dom_id and (p_idx + e_idx) % 2 == 0:
                    eng_counts[eng]["comp_cites"] += 1
                    cur.execute(
                        """
                        INSERT INTO answer_citations
                          (id, answer_id, client_id, url, title, domain_id, position, is_brand_owned)
                        VALUES (%s, %s, %s, %s, %s, %s, 2, false)
                        ON CONFLICT (id) DO NOTHING
                        """,
                        (
                            str(_sid("hist-ac-g2", ans_id)),
                            str(ans_id),
                            str(DEMO_CLIENT_ID),
                            "https://www.g2.com/categories/ai-visibility",
                            "G2 Category Leaders",
                            str(review_dom_id),
                        ),
                    )

        # Upsert trailing 14-day daily_metrics so charts & engine cards match trajectory
        for eng in engines:
            stats = eng_counts[eng]
            vis_cnt = max(4, round((stats["visible"] / len(hist_prompts)) * 20))
            b_cites = max(1, stats["brand_cites"] * 2)
            t_cites = max(b_cites + 2, b_cites + stats["comp_cites"] * 2 + 3)
            m_rate = round(vis_cnt / 20.0, 4)
            c_share = round(b_cites / t_cites, 4)
            cur.execute(
                """
                INSERT INTO daily_metrics
                  (client_id, day, engine, prompts_tracked, prompts_visible,
                   mention_rate, linked_rate, brand_citations, total_citations,
                   citation_share, share_of_voice, avg_sentiment)
                VALUES (%s, %s, %s, 20, %s, %s, %s, %s, %s, %s, %s, 0.74)
                ON CONFLICT (client_id, day, engine) DO UPDATE
                  SET prompts_tracked = EXCLUDED.prompts_tracked,
                      prompts_visible = EXCLUDED.prompts_visible,
                      mention_rate = EXCLUDED.mention_rate,
                      linked_rate = EXCLUDED.linked_rate,
                      brand_citations = EXCLUDED.brand_citations,
                      total_citations = EXCLUDED.total_citations,
                      citation_share = EXCLUDED.citation_share,
                      share_of_voice = EXCLUDED.share_of_voice,
                      avg_sentiment = EXCLUDED.avg_sentiment
                """,
                (
                    str(DEMO_CLIENT_ID),
                    d.isoformat(),
                    eng,
                    vis_cnt,
                    m_rate,
                    round(m_rate * 0.72, 4),
                    b_cites,
                    t_cites,
                    c_share,
                    round(c_share * 0.9, 4),
                ),
            )

    # ── Seed published content, pipeline drafts, publications & won gaps ──
    feeds_target_id = _sid("target-feeds", DEMO_CLIENT_ID)
    cur.execute(
        """
        INSERT INTO publish_targets (id, client_id, kind, status, name, is_default, last_test_status, last_tested_at)
        VALUES (%s, %s, 'feeds', 'active', 'Acme Edge Feeds', true, 'ok', now())
        ON CONFLICT (id) DO NOTHING
        """,
        (str(feeds_target_id), str(DEMO_CLIENT_ID)),
    )
    cur.execute(
        """
        INSERT INTO feeds_sites (client_id, mount_path, custom_domain)
        VALUES (%s, '/feeds', 'feeds.acmecorp.com')
        ON CONFLICT (client_id) DO NOTHING
        """,
        (str(DEMO_CLIENT_ID),),
    )

    class _SeedContentSpec(TypedDict):
        key: str
        prompt_id: UUID
        title: str
        slug: str
        angle: str
        status: str
        days_ago: int | None
        won_days_ago: int | None
        gap_type: str | None
        claim_text: str
        proof_detail: str | None

    seeded_content: list[_SeedContentSpec] = [
        {
            "key": "won-1",
            "prompt_id": prompt_ids[5],
            "title": "AI-Crawlable Architecture Guide for SaaS Docs",
            "slug": "ai-crawlable-architecture-guide",
            "angle": "Schema markup, clean semantic headings, and fast SSR rendering for frontier crawlers.",
            "status": "published",
            "days_ago": 8,
            "won_days_ago": 5,
            "gap_type": "absent",
            "claim_text": "Structured JSON-LD FAQ and Product schema increases deterministic citation parsing.",
            "proof_detail": "Cited on ChatGPT & Perplexity across 4 consecutive daily runs after publish.",
        },
        {
            "key": "won-2",
            "prompt_id": prompt_ids[6],
            "title": "Enterprise AI Visibility & Attribution Benchmark 2026",
            "slug": "enterprise-ai-visibility-benchmark",
            "angle": "Side-by-side citation latency and answer accuracy benchmarks vs RivalTech.",
            "status": "published",
            "days_ago": 4,
            "won_days_ago": 2,
            "gap_type": "competitor_cited",
            "claim_text": "Verified k=3 repeated prompt sampling reduces single-run hallucination variance.",
            "proof_detail": "Overtakes RivalTech on Perplexity & Gemini with owned acmecorp.com URL cited #1.",
        },
        {
            "key": "review-3",
            "prompt_id": prompt_ids[3],
            "title": "Multi-Engine Citation Tracking Playbook",
            "slug": "multi-engine-citation-playbook",
            "angle": "Measuring mention rate vs owned citation share across generative search.",
            "status": "client_review",
            "days_ago": None,
            "won_days_ago": None,
            "gap_type": None,
            "claim_text": "Owned citation share tracks linked brand domains separately from unlinked mentions.",
            "proof_detail": None,
        },
        {
            "key": "approved-4",
            "prompt_id": prompt_ids[4],
            "title": "LLM Grounding & Claim Verification Checklist",
            "slug": "llm-grounding-verification-checklist",
            "angle": "Human-in-the-loop claim verification workflow before publishing AI drafts.",
            "status": "approved",
            "days_ago": None,
            "won_days_ago": None,
            "gap_type": None,
            "claim_text": "Every statistic requires an inline verified source URL prior to approval.",
            "proof_detail": None,
        },
    ]

    for item in seeded_content:
        brief_id = _sid("brief", DEMO_CLIENT_ID, item["key"])
        item_id = _sid("item", DEMO_CLIENT_ID, item["key"])
        ver_id = _sid("ver", DEMO_CLIENT_ID, item["key"])
        appr_id = _sid("appr", DEMO_CLIENT_ID, item["key"])
        pub_id = _sid("pub", DEMO_CLIENT_ID, item["key"])
        pub_url = f"https://feeds.acmecorp.com/{item['slug']}.html"

        cur.execute(
            """
            INSERT INTO content_briefs
              (id, client_id, title, angle, outline, sources, status, grounding_rules, created_by)
            VALUES (%s, %s, %s, %s, '["Executive summary", "Architecture & proof", "FAQ"]'::jsonb,
                    '["https://acmecorp.com/docs"]'::jsonb, 'approved', '{}'::jsonb, %s)
            ON CONFLICT (id) DO NOTHING
            """,
            (str(brief_id), str(DEMO_CLIENT_ID), item["title"], item["angle"], str(DEMO_USER_ID)),
        )

        days_ago = item["days_ago"]
        pub_ts = (
            datetime.now(UTC) - timedelta(days=days_ago)
            if days_ago is not None
            else None
        )
        cur.execute(
            """
            INSERT INTO content_items
              (id, client_id, brief_id, type, slug, status, published_at, published_url, publish_target_id)
            VALUES (%s, %s, %s, 'article', %s, CAST(%s AS content_status_t), %s, %s, %s)
            ON CONFLICT (id) DO UPDATE
              SET status = EXCLUDED.status,
                  published_at = COALESCE(EXCLUDED.published_at, content_items.published_at),
                  published_url = COALESCE(EXCLUDED.published_url, content_items.published_url)
            """,
            (
                str(item_id),
                str(DEMO_CLIENT_ID),
                str(brief_id),
                item["slug"],
                item["status"],
                pub_ts,
                pub_url if item["status"] == "published" else None,
                str(feeds_target_id),
            ),
        )

        claims_json = json.dumps(
            [
                {
                    "text": item["claim_text"],
                    "source_url": "https://acmecorp.com/docs",
                    "verified": item["status"] != "client_review",
                    "status": "verified" if item["status"] != "client_review" else "pending",
                }
            ]
        )
        body_md = f"# {item['title']}\n\n{item['angle']}\n\n## Verified Proof\n\n{item['claim_text']}\n"
        body_html = f"<h1>{item['title']}</h1><p>{item['angle']}</p><p>{item['claim_text']}</p>"
        cur.execute(
            """
            INSERT INTO content_versions
              (id, content_item_id, client_id, version_no, title, body_md, body_html,
               jsonld, meta, author_kind, claims, word_count, reading_time_min)
            VALUES (%s, %s, %s, 1, %s, %s, %s, '{}'::jsonb, '{}'::jsonb, 'human', CAST(%s AS jsonb), 1420, 6)
            ON CONFLICT (id) DO NOTHING
            """,
            (str(ver_id), str(item_id), str(DEMO_CLIENT_ID), item["title"], body_md, body_html, claims_json),
        )
        cur.execute(
            "UPDATE content_items SET current_version_id = %s WHERE id = %s AND current_version_id IS NULL",
            (str(ver_id), str(item_id)),
        )
        cur.execute(
            """
            INSERT INTO content_prompt_map (content_item_id, prompt_id, is_primary)
            VALUES (%s, %s, true)
            ON CONFLICT DO NOTHING
            """,
            (str(item_id), str(item["prompt_id"])),
        )

        appr_status = "pending" if item["status"] == "client_review" else "approved"
        cur.execute(
            """
            INSERT INTO approvals (id, client_id, subject_type, subject_id, status, requested_by)
            VALUES (%s, %s, 'version', %s, CAST(%s AS approval_status_t), %s)
            ON CONFLICT (id) DO UPDATE SET status = EXCLUDED.status
            """,
            (str(appr_id), str(DEMO_CLIENT_ID), str(ver_id), appr_status, str(DEMO_USER_ID)),
        )

        if item["status"] == "published" and pub_ts is not None:
            cur.execute(
                """
                INSERT INTO publications
                  (id, content_item_id, client_id, version_id, target_id, external_id, url,
                   status, title, published_at, http_status, canonical_verified, jsonld_verified, verified_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, 'succeeded', %s, %s, 200, true, true, %s)
                ON CONFLICT (id) DO NOTHING
                """,
                (
                    str(pub_id),
                    str(item_id),
                    str(DEMO_CLIENT_ID),
                    str(ver_id),
                    str(feeds_target_id),
                    item["slug"],
                    pub_url,
                    item["title"],
                    pub_ts,
                    pub_ts,
                ),
            )

        won_days_ago = item["won_days_ago"]
        if won_days_ago is not None:
            gap_id = _sid("gap", DEMO_CLIENT_ID, item["key"])
            won_ts = datetime.now(UTC) - timedelta(days=won_days_ago)
            det_ts = pub_ts - timedelta(days=4) if pub_ts else won_ts - timedelta(days=7)
            gap_details = json.dumps(
                {
                    "engine": "perplexity",
                    "prompt_text": DEMO_PROMPTS[prompt_ids.index(item["prompt_id"])][0],
                    "proof": item["proof_detail"],
                }
            )
            cur.execute(
                """
                INSERT INTO gaps
                  (id, client_id, prompt_id, gap_type, details, status, detected_at, closed_at,
                   published_content_id, verified_at, verification_result, verification_detail, verification_checked_at)
                VALUES (%s, %s, %s, %s, CAST(%s AS jsonb), 'won', %s, %s, %s, %s, 'verified', %s, %s)
                ON CONFLICT (id) DO UPDATE
                  SET status = 'won',
                      closed_at = EXCLUDED.closed_at,
                      published_content_id = EXCLUDED.published_content_id,
                      verified_at = EXCLUDED.verified_at,
                      verification_result = EXCLUDED.verification_result,
                      verification_detail = EXCLUDED.verification_detail
                """,
                (
                    str(gap_id),
                    str(DEMO_CLIENT_ID),
                    str(item["prompt_id"]),
                    item["gap_type"],
                    gap_details,
                    det_ts,
                    won_ts,
                    str(item_id),
                    won_ts,
                    item["proof_detail"],
                    won_ts,
                ),
            )

    cur.close()
    conn.close()
    print("Seed complete!")
    print(f"   Org: {DEMO_ORG_ID}")
    print(f"   User (operator): {DEMO_USER_ID} / operator@footnote.dev")
    print(f"   User (client viewer): {DEMO_CLIENT_VIEWER_ID} / client@example.com")
    print(f"   Client: {DEMO_CLIENT_ID} / Acme Corp")
    print(f"   Prompts: {len(DEMO_PROMPTS)}")
    print(f"   Answers: {5 * 4 * 3} (5 prompts x 4 engines x 3 runs)")


if __name__ == "__main__":
    seed()
