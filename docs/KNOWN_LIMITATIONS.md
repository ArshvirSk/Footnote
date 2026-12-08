# Footnote — Known Limitations & Scope Boundaries

This document tracks every boundary between verified production capabilities, optional third-party integrations, and explicit stubs/synthetic surfaces.

## 1. Synthetic / Demo Search Telemetry (GSC & GA4)

- **Status:** Google Search Console (GSC) and Google Analytics 4 (GA4) OAuth connectors are **not connected**.
- **Behavior:** Search visibility and organic traffic/AI-referral sections display seeded fixtures labelled **Synthetic/Demo Only** or **Synthetic / Demo Est.** ([AnalyticsSection.tsx](apps/web/src/components/sections/AnalyticsSection.tsx), [portal/page.tsx](apps/web/src/app/(portal)/portal/page.tsx)).
- **Non-demo protection:** Non-demo KPI cards do not fabricate dollar values (the earlier heuristic multiplier was removed and replaced with real `brand_citations` counts).

## 2. AI Engine Collection & Provider Quotas (No UI Scraping)

- **No consumer-UI scraping:** Footnote queries answer engines strictly through official provider REST APIs (`services/workers/app/adapters.py`). Interactive browser scraping (`mode="ui"`) against consumer web UIs (ChatGPT web, Perplexity web, Gemini web) is not implemented.
- **Explicit failures without keys/credits:** When `ALLOW_MOCK_ENGINES=false` (default), missing keys (`PERPLEXITY_API_KEY`, `XAI_API_KEY`, `ANTHROPIC_API_KEY`) or depleted billing credits (`HTTP 429 credit_balance_exhausted` on OpenAI, `HTTP 402 RESOURCE_EXHAUSTED` on Gemini) record `answers.status = 'failed'` with the raw provider error and never substitute simulated `-mock` responses.
- **Cost previews are estimates:** Collection and agent cost previews in `ActionPreview` (`Cost (estimate)`, `cost_is_estimate: true`) are computed from configured per-engine unit rates (`ENGINE_PRICE_*_USD`, `LLM_AGENT_*_EST_USD` in `services/api/app/config.py`), not billing invoices.

## 3. Publishing Targets & Local WordPress Sandbox

- **Hosted Edge Feeds:** Real HTTP publishing, `<link rel="canonical">`, and JSON-LD `Article` schema verification are served directly via FastAPI `GET /feeds/{client_id}/{filename}` and verified with live HTTP checks (`publisher.py`).
- **WordPress REST API Target:** A reproducible MySQL 8.0 + WordPress 6.7 Apache sandbox is defined in `docker-compose.yml` under `--profile wordpress` (`http://localhost:8081`). Booting it requires a running Docker Engine daemon and creating a WordPress Application Password (`Users -> Profile -> Application Passwords`).
- **External CMS adapters (`webflow`, `shopify`, `ghost`, `webhook`):** Webhook HTTP dispatch is live; Webflow/Shopify/Ghost remain secondary targets unless credentials are supplied.

## 4. Gap Auto-Win Proof Window (PRD §1.7)

- Publishing a claimed-cleared article linked to a prompt/gap immediately transitions the gap to `verified_published` (once live HTTP 200 canonical + JSON-LD checks succeed).
- Closing a gap automatically to `won` (`services/api/app/gap_proof.py`) requires:
  1. Linked content item has `status = 'published'`,
  2. Client is non-demo (`is_demo = false`),
  3. All candidate answers are real non-mock runs (`model_label NOT LIKE '%-mock'`, `raw_json->>'mock' != 'true'`),
  4. Brand appears (mentioned or cited) in `>= 50%` of runs for that `(prompt, engine)`,
  5. Across `>= 2` distinct UTC days on or after `published_at`.
- Multi-day post-publish closure cannot complete in single-day real runs and is enforced in unit/integration tests using controlled multi-day fixtures.

## 5. Remaining Frontend Lint Debt (`any` Types & Remediation Plan)

- Every TSX page and component authored or refactored across M1–M4 passes ESLint with `0` errors and `0` explicit `any` annotations (`npx eslint` verified).
- **Remaining errors:** `apps/web/src/lib/api.ts` contains legacy endpoint helper signatures typed with `any` (verified `23` `@typescript-eslint/no-explicit-any` errors in legacy pre-M1 client methods).
- **Remediation plan:**
  1. Generate OpenAPI TypeScript interfaces (`openapi-typescript`) or add explicit Pydantic-aligned response interfaces in `apps/web/src/lib/types/` for legacy routes (`brand`, `research`, `outreach`, `reports`, `admin`).
  2. Replace `any` casts in `apps/web/src/lib/api.ts` module-by-module and remove remaining unused-import warnings (`no-unused-vars`) in non-blocking cleanup PRs.
  3. Enforce `eslint src/lib/api.ts` with `--max-warnings 0` in CI once legacy API types are migrated.
