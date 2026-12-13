# Footnote — Known Limitations & Scope Boundaries

This document tracks every boundary between verified production capabilities, optional third-party integrations, and explicit stubs/synthetic surfaces.

## 1. Google Search Console & GA4 Telemetry

- **Live integration support:** Footnote supports real Google Search Console (`searchAnalytics/query`) and GA4 (`runReport`) sync using `GoogleCredentialProvider` in two modes: **(a) Service Account JSON** (recommended for unattended daily sync) or **(b) Read-Only OAuth 2.0** (`webmasters.readonly`, `analytics.readonly`).
- **Verification boundary without operator property credentials:** Because this public repository contains no real client credentials or Google property IDs, the real REST integration, property picker, 90-day backfill/incremental sync, quota retry/backoff, token refresh, and `ai_referral_daily` view are verified in CI against recorded Google API JSON fixtures for fictional properties (`sc-domain:northwind-advisory.example`, `properties/987654321`). Live data for your own site appears only after you connect your own GSC/GA4 property under `/ops/websites/[id]#step-google`.
- **Google OAuth Testing-mode expiry:** Unverified OAuth apps in Google Cloud "Testing" publishing status expire refresh tokens after **7 days**; publish the OAuth consent screen or use Service Account mode for unattended cron syncs.
- **AI referral undercounting (40–70%):** GA4 `ai_referral_daily` attribution undercounts actual AI traffic because mobile in-app webviews and cross-origin transitions often strip HTTP `Referer` headers and users frequently copy answers directly.
- **Demo vs real separation:** On `is_demo = false` websites, unconnected search sections render **Not connected** (zero synthetic numbers), and `0017_real_gsc_ga4.sql` soft-archived any prior synthetic search rows on non-demo sites with receipts (`archived_synthetic_search_receipts`).

## 2. AI Engine Collection & Provider Quotas (No UI Scraping)

- **No consumer-UI scraping:** Footnote queries answer engines strictly through official provider REST APIs (`services/workers/app/adapters.py`). Interactive browser scraping (`mode="ui"`) against consumer web UIs (ChatGPT web, Perplexity web, Gemini web) is not implemented.
- **Explicit failures without keys/credits:** When `ALLOW_MOCK_ENGINES=false` (default), missing keys (`PERPLEXITY_API_KEY`, `XAI_API_KEY`, `ANTHROPIC_API_KEY`) or depleted billing credits (`HTTP 429 credit_balance_exhausted` on OpenAI, `HTTP 402 RESOURCE_EXHAUSTED` on Gemini) record `answers.status = 'failed'` with the raw provider error and never substitute simulated `-mock` responses.
- **Cost previews are estimates:** Collection and agent cost previews in `ActionPreview` (`Cost (estimate)`, `cost_is_estimate: true`) are computed from configured per-engine unit rates (`ENGINE_PRICE_*_USD`, `LLM_AGENT_*_EST_USD` in `services/api/app/config.py`), not billing invoices.

## 3. Publishing Targets & Local WordPress Sandbox

- **Hosted Edge Feeds:** Real HTTP publishing, `<link rel="canonical">`, and JSON-LD `Article` schema verification are served directly via FastAPI `GET /feeds/{client_id}/{filename}` and verified with live HTTP checks (`publisher.py`).
- **WordPress REST API Target:** A reproducible MySQL 8.0 + WordPress 6.7 Apache sandbox is defined in `docker-compose.yml` under `--profile wordpress` (`http://localhost:8081`). Booting it requires an active Docker Engine daemon with elevated service startup permissions (`com.docker.service`) and creating a WordPress Application Password (`Users -> Profile -> Application Passwords`). In environments where Docker Engine is offline, the full WordPress BasicAuth REST & post-publish verification contract is tested against an isolated localhost HTTP WordPress REST server (`test_feeds_proxy_and_wp_sandbox.py`).
- **Reverse-Proxied Hosted Edge Feeds:** Production reverse-proxy configurations live in [infra/nginx/feeds-proxy.conf](infra/nginx/feeds-proxy.conf), [infra/cloudflare/feeds-proxy-worker.ts](infra/cloudflare/feeds-proxy-worker.ts), and [apps/feeds-edge/src/index.ts](apps/feeds-edge/src/index.ts) (including `feeds.clientdomain.com` CNAME fallback documented in [infra/README.md](infra/README.md)). Subdirectory `/feeds/*` + CNAME-host verification against the proxied URL is tested in `test_feeds_proxy_and_wp_sandbox.py`.
- **External CMS adapters (`webflow`, `shopify`, `ghost`, `webhook`):** Webhook HTTP dispatch is live; Webflow/Shopify/Ghost remain secondary targets unless credentials are supplied.

## 4. Gap Auto-Win Proof Window & Mock Data Hygiene (PRD §1.7)

- **No simulated runs on real websites:** Migration `0014_mock_hygiene_archive.sql` soft-archived prior simulated (`-mock`) rows from non-demo (`is_demo = false`) websites into `archived_mock_*` tables with structured receipts (`archived_mock_receipts`, `audit_log`) and recomputed `daily_metrics` strictly from real runs. Simulated collection is enforced in API, onboarding, scheduler, worker, and UI to run **only** on `is_demo = true` websites.
- Publishing a claimed-cleared article linked to a prompt/gap immediately transitions the gap to `verified_published` (once live HTTP 200 canonical + JSON-LD checks succeed).
- Closing a gap automatically to `won` (`services/api/app/gap_proof.py`) requires:
  1. Linked content item has `status = 'published'`,
  2. Client is non-demo (`is_demo = false`),
  3. All candidate answers are real non-mock runs (`model_label NOT LIKE '%-mock'`, `raw_json->>'mock' != 'true'`),
  4. Brand appears (mentioned or cited) in `>= 50%` of runs for that `(prompt, engine)`,
  5. Across `>= 2` distinct UTC days on or after `published_at`.
- Multi-day post-publish closure cannot complete in single-day real runs and is enforced in unit/integration tests using controlled multi-day fixtures.
- **Real Parser Golden Set (`packages/evals/real_golden_set.json`):** The synthetic 40-fixture gate (`packages/evals/golden_set.json`, `source_type: "synthetic"`) remains at 100% agreement; exporting 30 real non-mock LLM answers via `scripts/export_real_evals.py` (`needs_human_review: true`) awaits funded OpenAI/Gemini/Perplexity/xAI credits.

## 5. Frontend Lint Status (`0` Errors Remaining)

- All `apps/web/src` TypeScript/TSX files—including `apps/web/src/lib/api.ts`—now pass ESLint with **`0` errors** (`npx eslint src` verified: `0 errors, 58 warnings`).
- **Remaining non-blocking warnings (`58`):** Unused icon/type imports (`@typescript-eslint/no-unused-vars`), 3 `react-hooks/exhaustive-deps` hints, and 1 Next navigation warning (`api.ts:574`), cleanup tracked independently without blocking CI.
