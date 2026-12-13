# Footnote - Multi-Tenant SEO + AEO/GEO Intelligence & Content Ops Platform

<div align="center">

![Footnote — SEO + AEO Tracking Platform](docs/banner.png)

[![Python](https://img.shields.io/badge/Python-3.11%2B-blue?logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115%2B-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![Next.js](https://img.shields.io/badge/Next.js-16-black?logo=next.js)](https://nextjs.org/)
[![React](https://img.shields.io/badge/React-19-61DAFB?logo=react&logoColor=black)](https://react.dev/)
[![TypeScript](https://img.shields.io/badge/TypeScript-5-3178C6?logo=typescript&logoColor=white)](https://www.typescriptlang.org/)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-pgvector-4169E1?logo=postgresql&logoColor=white)](https://www.postgresql.org/)
[![License: AGPL-3.0](https://img.shields.io/badge/License-AGPL--3.0-blue.svg)](LICENSE)

</div>

---

## ✨ What is Footnote?

Footnote is a self-hostable, multi-tenant SEO + AEO/GEO operations platform. It connects AI answer engine visibility, technical crawlability, and verified publishing so teams can:

- 🔍 **Track brand visibility** across ChatGPT, Gemini, Perplexity, and Grok with `k`-run repeatability
- 🧠 **Detect citation gaps & competitor wins** where buyers ask high-intent questions and your brand is absent
- 🛠️ **Audit technical AI-crawlability** across `robots.txt` rules, `llms.txt`, JSON-LD entities, and canonicals with PR-ready fixes
- ✍️ **Ship claim-verified content** through 3-pass grounded drafting and strict human approval gates before publishing to WordPress or edge feeds
- 📊 **Connect real Google Search Console & GA4 data** with AI referral detection and strict org/client isolation across Ops and Client Portal roles

Built for production accountability: **no silent mock fallbacks**, versioned secret encryption, Postgres Row-Level Security, and auditable action receipts at every step.

---

## Status

- **Milestone 0 (reality check) — done:** [docs/REALITY_CHECK.md](docs/REALITY_CHECK.md) maps every screen, endpoint, table and worker to real / mock / stubbed, and is updated after each milestone.
- **Milestone 1 (website setup) — done:** websites list + detail, derived status + setup checklist, brand profile / aliases, brand memory, competitors, personas, dashboard action queue.
- **Milestone 2 (collection + research) — done:** prompt research agent, live engine adapters, nightly scheduler with idempotency + caps + retries, rules/LLM judge with golden set, collection health, Prompts / Prompt detail / Tracking / Gaps screens.
- **Milestone 3 (technical audit + competitor intelligence) — done:** per-AI-crawler robots.txt rules, JSON-LD validity + entity drift, mobile PageSpeed (with key), rule re-runs that verify fixes, finding triage, PR-ready dev brief export, and per-competitor page/intelligence panels on Tracking.

- **Milestone 4 (content & approvals) — done:** brief generation, 3-pass draft writer, per-claim verification/waiver with recorded `source_used` proof points, unverified-claim signoff block, Hosted Edge Feeds publishing + WordPress target verification, live canonical/JSON-LD verification, and post-publish gap monitoring.

For a complete list of what requires external provider credits, what remains synthetic/demo (GSC/GA4 telemetry), and known scope boundaries, see [docs/KNOWN_LIMITATIONS.md](docs/KNOWN_LIMITATIONS.md).

**What is not connected yet:** Google Search Console and GA4 (synthetic fixtures badged *Synthetic/Demo Only*), interactive web-UI scraping (`mode='ui'`), and paid live LLM responses without funded provider keys (`ALLOW_MOCK_ENGINES=false` fails closed with provider errors instead of mocking). PageSpeed metrics need `PAGESPEED_API_KEY`; without it audits record an explicit `not_configured` state instead of guessing.

## Screenshots

Captured from a fully local stack: the bundled `docker compose` Postgres (pgvector), migrations applied through the container's `initdb` mount, `python -m services.api.scripts.seed`, the FastAPI service, and the Next app. Neon is not required for this — the same migrations and seed run against the local database.

| | |
|---|---|
| ![Ops dashboard](docs/screenshots/01-ops-dashboard.png) | ![Websites](docs/screenshots/02-websites.png) |
| The ops dashboard: portfolio KPIs, per-website key metrics and the action queue. | The website list, with setup checklist progress and last collection time. |
| ![Content pipeline](docs/screenshots/03-pipeline.png) | ![Prompts](docs/screenshots/04-prompts.png) |
| The content pipeline board — gaps on the left, brief/ops-review/drafting stages after it. | Tracked prompts with collection health per engine. |

Access is the development login (`operator@footnote.dev`, email only, no password). Every number above is computed from the **seeded fixture answers** — 20 prompts × 4 engines × 3 runs — not from live collection, which needs provider keys. Engines are marked *Mock collection (no API keys)* in the UI.

## Local Setup (no Docker)

### Prerequisites
- Python 3.11+ (3.12 preferred)
- Node.js 20+
- A [Neon](https://console.neon.tech) Postgres project (pgvector and pg_trgm are available on Neon)
- Redis — only required for the Arq worker (queues, rate limits, cron). The collection pipeline can also run without Redis via the CLI runner.

### Quick Start

```bash
# 1. Configure the database (Neon CLI)
#    neon link --project-id <id> --branch production -y
#    # writes DATABASE_URL + DATABASE_URL_UNPOOLED + NEON_BRANCH into .env
#    # (manual alternative: cp .env.example .env and fill DATABASE_URL yourself)

# 2. Python environment
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r services/api/requirements.txt -r services/workers/requirements.txt

# 3. Apply schema to Neon (idempotent, tracks applied files in schema_migrations)
PYTHONPATH=. python -m services.api.scripts.migrate

# 4. Optional: seed demo data
PYTHONPATH=. python -m services.api.scripts.seed

# 5. Run services (separate terminals, from repo root, PYTHONPATH=.)
PYTHONPATH=. uvicorn services.api.app.main:app --port 8000    # API (avoid --reload: the Windows reloader can hang)
PYTHONPATH=. arq services.workers.app.worker.WorkerSettings   # Worker (needs Redis)
cd apps/web && npm install && npm run dev                     # Web
```

Services:
- **Web (Next.js):** http://localhost:3000
- **API (FastAPI):** http://localhost:8000
- **API Docs:** http://localhost:8000/docs

> On Windows PowerShell use `$env:PYTHONPATH="."` instead of the `PYTHONPATH=.` prefix.

**No Redis?** Run worker jobs directly:

```bash
PYTHONPATH=. python -m services.workers.app.runner daily-batch            # schedule + collect today (all websites)
PYTHONPATH=. python -m services.workers.app.runner run-now --client <id>  # one website now (--prompt <id> for one prompt)
PYTHONPATH=. python -m services.workers.app.runner rollup                 # daily metrics + gap detection for today
# add --mock to opt in to mock engines for that run (no provider keys needed)
```

**Authentication**: Email/password sign-up, verification, password reset, rotating `httpOnly` cookie sessions (`footnote_access`, `footnote_refresh`), double-submit `X-CSRF-Token` protection, rate limiting/lockout, and signed single-use client invitations (see [docs/AUTH.md](docs/AUTH.md)). When `ENVIRONMENT != production`, `/login` also shows a local dev quick sign-in helper (`POST /api/v1/auth/dev-login`).

### Environment Variables

See [.env.example](.env.example) for all required variables. Key ones:
- `DATABASE_URL` / `DATABASE_URL_UNPOOLED` — Neon pooled + direct endpoints (pulled by `neon link` / `neon deploy`); `DATABASE_URL_SYNC` is derived automatically (prefers the unpooled endpoint for migrations/tests)
- `REDIS_URL` — Redis connection string (Arq worker only)
- `SUPABASE_JWT_SECRET` — JWT secret for auth & signed invitation verification (`docs/AUTH.md`)
- `APP_BASE_URL` — Frontend origin used in verification, reset, and invite links (default `http://localhost:3000`)
- `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_FROM_EMAIL` — Optional SMTP config for auth emails (omitted in dev -> in-memory outbox)
- `ENCRYPTION_KEY` — AES-256-GCM key for encrypting CMS/OAuth credentials
- `EDGE_SERVICE_TOKEN` — shared token for the Feeds edge worker → API calls
- `STRIPE_WEBHOOK_SECRET` — empty disables `/webhooks/stripe`
- `OPENAI_API_KEY`, `GEMINI_API_KEY`, `PERPLEXITY_API_KEY`, `XAI_API_KEY`, `ANTHROPIC_API_KEY` — one live engine per key; missing keys fail runs explicitly unless `ALLOW_MOCK_ENGINES=true`
- `ALLOW_MOCK_ENGINES` — explicit opt-in to mock collection for local demos (default `false`)
- `ENGINE_PRICE_CHATGPT_USD`, `ENGINE_PRICE_GEMINI_USD`, `ENGINE_PRICE_GOOGLE_AIO_USD`, `ENGINE_PRICE_PERPLEXITY_USD`, `ENGINE_PRICE_GROK_USD`, `ENGINE_PRICE_CLAUDE_USD`, `LLM_AGENT_DRAFT_EST_USD`, `LLM_AGENT_BRIEF_EST_USD` — per-call estimate rates surfaced in `ActionPreview` (`Cost (estimate)`)
- `COLLECTION_JITTER_SECONDS` (default 120) and `DEFAULT_DAILY_CALL_CAP` (default 2000) — scheduler knobs
- `JUDGE_MODE` (`rules` default, or `llm`) and `JUDGE_MODEL` (default `gpt-5-mini`) — mention judge
- `PAGESPEED_API_KEY` — optional; enables mobile Lighthouse metrics in site audits (all other audit rules work without it)

### WordPress Publishing Sandbox (Optional Docker Profile)

> [!WARNING]
> **Local dev passwords only:** `docker-compose.yml` uses `CHANGE_ME_*` defaults if `POSTGRES_PASSWORD`, `MYSQL_PASSWORD`, or `MYSQL_ROOT_PASSWORD` are unset. Override these in `.env` before running locally, and never deploy Compose files with default placeholders.

```bash
# Set POSTGRES_PASSWORD / MYSQL_PASSWORD / MYSQL_ROOT_PASSWORD in .env first
# Boots MySQL 8.0 + WordPress 6.7 Apache at http://localhost:8081
docker compose --profile wordpress up -d
```

1. Finish the WordPress installer at `http://localhost:8081`.
2. In **Users → Profile → Application Passwords**, create an Application Password.
3. In Footnote (**Website → Settings → Publishing Targets**), add a WordPress target with `endpoint = http://localhost:8081`, your WordPress username, and that Application Password.
4. For local publishing without Docker, configure a **Static Edge Feeds** target (`custom_domain = http://127.0.0.1:8000`, `mount_path = /feeds`); FastAPI serves rendered HTML/canonical/JSON-LD files directly at `/feeds/{client_id}/{slug}.html`.
5. For production reverse-proxying of `/feeds/*` (and `feeds.clientdomain.com` DNS/CNAME fallback), see [infra/README.md](infra/README.md), [infra/nginx/feeds-proxy.conf](infra/nginx/feeds-proxy.conf), and [infra/cloudflare/feeds-proxy-worker.ts](infra/cloudflare/feeds-proxy-worker.ts) (optional local Nginx compose profile: `docker compose --profile feeds-proxy up -d` on `http://localhost:8082`).

### Self-Hosting Safely (Production Checklist)

1. **Set `ENVIRONMENT=production`:** FastAPI refuses to boot if `ENCRYPTION_KEY`, `SUPABASE_JWT_SECRET`, or the database password is empty or a development/placeholder value, and `POST /api/v1/auth/dev-login` automatically returns `404`.
2. **Generate unique random secrets:**
   - `SUPABASE_JWT_SECRET`: `openssl rand -base64 32`
   - `ENCRYPTION_KEY`: `python -c "import os,base64; print(base64.b64encode(os.urandom(32)).decode())"`
   - `EDGE_SERVICE_TOKEN`: `openssl rand -hex 32`
   - Database & Redis credentials: never reuse local `postgres` / `CHANGE_ME_*` passwords; require TLS (`sslmode=require`).
3. **Never enable mock engines in production:** Leave `ALLOW_MOCK_ENGINES=false`. Simulated runs are strictly blocked on non-demo websites (`is_demo=false`).
4. **Secret scanning:** Install the pre-commit hook (`pre-commit install`) with `.pre-commit-config.yaml` and `.gitleaks.toml`. Every push/PR also runs the blocking Gitleaks CI job. See [SECURITY.md](SECURITY.md) to report vulnerabilities.

### Google Cloud Setup (Search Console & GA4)

1. In [Google Cloud Console](https://console.cloud.google.com/), create or select a project and enable:
   - **Google Search Console API** (`searchconsole.googleapis.com`)
   - **Google Analytics Admin API** (`analyticsadmin.googleapis.com`)
   - **Google Analytics Data API** (`analyticsdata.googleapis.com`)
2. Choose **one** authentication mode:
   - **Mode A — Service Account (Recommended for unattended daily sync):** Create a Service Account, generate a JSON key stored *outside* the repo (or matching `.gitignore` patterns `*service-account*.json`, `google-credentials*.json`), and set `GOOGLE_SERVICE_ACCOUNT_JSON_PATH` (or `GOOGLE_SERVICE_ACCOUNT_JSON`) in `.env` — or paste the key in `/ops/websites/<id>#step-google` (encrypted via AES-256-GCM). Add the service account's `client_email` as a **Restricted/Full user** in Google Search Console and a **Viewer** in GA4 Property Access Management.
   - **Mode B — Read-only OAuth 2.0:** Create a Web OAuth client ID with authorized redirect URI `http://localhost:3000/ops/websites/<your-website-id>` (or configure `GOOGLE_OAUTH_REDIRECT_URI`), and set `GOOGLE_OAUTH_CLIENT_ID` + `GOOGLE_OAUTH_CLIENT_SECRET`. Footnote requests strictly `https://www.googleapis.com/auth/webmasters.readonly` and `https://www.googleapis.com/auth/analytics.readonly`. **Important:** If your OAuth consent screen is in Google **"Testing"** publishing status, refresh tokens expire after **7 days** and require clicking **Reconnect Google OAuth**.
3. Open `/ops/websites/<id>#step-google`, click **List Accessible Properties**, choose your GSC site and GA4 property, and run the 90-day initial backfill. Synced charts appear in `/ops/results#search`.

### Running Checks

```bash
# Backend (pytest is isolated from local .env API keys via services/conftest.py)
PYTHONPATH=. python -m ruff check .                                        # lint
PYTHONPATH=. python -m mypy services packages                              # typecheck (strict, via pyproject)
PYTHONPATH=. pytest services -q                                            # full suite (all tests .env-key independent)
PYTHONPATH=. python packages/evals/judge_eval.py                           # synthetic golden-set gate (40 cases, >= 95%)
PYTHONPATH=. python scripts/export_real_evals.py --client <id> --limit 30  # export 30 real answers (needs_human_review=true)
PYTHONPATH=. python scripts/e2e_smoke.py                                   # non-demo 3-loop live API smoke (fails loudly on mock leakage)

# Frontend (from apps/web)
npm run lint                                                               # 0 errors repo-wide
npm test                                                                   # Vitest unit tests
npx tsc --noEmit
npm run build
npm run test:e2e                                                           # Playwright E2E suite (requires API :8000 + Web :3000)
```

CI runs the same checks on push/PR (see [.github/workflows/ci.yml](.github/workflows/ci.yml)); the backend job provisions an ephemeral Postgres service container in GitHub Actions (this is CI infra, independent of local development).

## Project Structure

```
footnote/
├─ apps/
│  ├─ web/            # Next.js: /ops and /portal route groups
│  └─ feeds-edge/     # Cloudflare Worker for /feeds proxy (Phase 5)
├─ services/
│  ├─ api/            # FastAPI (routes, auth, brand memory, research agent, website status)
│  ├─ workers/        # engine adapters, parser/judge, scheduler, rollup, crawler, publishers, CLI runner
│  └─ agents/         # LangGraph graphs + prompts (Phase 3+)
├─ packages/
│  ├─ schemas/        # shared Pydantic/TS types
│  └─ evals/          # golden sets (judge) + content check fixtures
├─ db/
│  ├─ migrations/     # 0000_auth, 0001_init, 0002_clients_is_demo, 0003_m2_collection, 0004_m3_audit (applied by services/api/scripts/migrate.py)
│  └─ seed.sql
└─ docs/              # product docs, reality check, audit reports
```

## Architecture

- **Frontend:** Next.js (App Router), TypeScript, Tailwind, shadcn/ui, Recharts
- **API:** FastAPI (Python 3.12), Pydantic v2, JWT from Supabase Auth
- **Workers:** Arq (async task queue on Redis) + a Redis-less CLI runner for manual/cron batches
- **Database:** Neon Postgres with pgvector and RLS for multi-tenancy
- **Storage:** S3-compatible for raw answers, screenshots, Feeds sites

### Collection pipeline (Milestone 2)

- **Engines:** OpenAI (`gpt-5-search-api` + web search), Gemini (`google_search` grounding), Perplexity (Agent API, `fast` preset), xAI Responses (`grok-4.7` + web search), Anthropic Messages (`claude-sonnet-5-5` + web search tool). Citations are parsed from each provider's own contract; raw JSON is always kept as the source of truth.
- **Scheduling:** k=3 runs per prompt × engine per UTC day, jittered fan-out, per-website daily call cap, retries with backoff (429/5xx). Idempotency key `(client, prompt, engine, run_index, day)`; re-running a day is a no-op and manual runs add a new run index instead of overwriting raw answers.
- **Judging:** deterministic `rules-v2` judge (alias + fuzzy brand/competitor detection, citations, domain taxonomy) by default; optional LLM judge with automatic fallback. The golden set (40 hand-labelled fixtures) gates changes at ≥ 95% agreement per axis.
- **Outputs:** daily metrics, domain citation ranking, competitor matrix, gaps/slips with raw-answer evidence behind every detection.

### Site audit (Milestone 3)

- **Crawler rules:** status/canonical/title/meta, JSON-LD validity (parse errors, @context/@type, Organization name/`sameAs`) and entity drift against the client's brand aliases, `llms.txt`, sitemap coverage, and `robots.txt` rules resolved per AI crawler (GPTBot, OAI-SearchBot, ChatGPT-User, ClaudeBot, PerplexityBot, Google-Extended + secondary agents) with longest-match-wins semantics.
- **PageSpeed:** mobile Lighthouse performance/LCP/CLS/TBT with a `PAGESPEED_API_KEY`; otherwise the audit records `not_configured`.
- **Fix verification:** findings are rule-coded snapshots. **Verify fixes (re-run)** re-crawls, diffs by `(rule, url)` and marks vanished findings `fixed` (`verified_at`, `resolved_in_audit_id`), carrying in-progress/ignored triage onto the new snapshot and flagging regressions.
- **Dev brief:** `GET /api/v1/clients/{id}/audits/{audit_id}/brief` renders a PR-ready markdown checklist grouped by fix owner (team vs client dev) with suggested fixes, the AI-crawler access table and the PageSpeed summary.
- **Competitor intelligence:** Tracking shows, per tracked competitor, mentions, citations with the most-cited URLs, share of voice, and the prompts where they appear while the brand is absent.
- **Demo data:** `services/api/scripts/seed.py` is authoritative — re-running it rebuilds the demo answer set (brand-absent prompt included, so competitor intelligence and gap evidence are non-empty).

## Contributing & License

- **License:** Footnote is licensed under the **GNU Affero General Public License v3.0 (AGPL-3.0)** — see [LICENSE](LICENSE).
- **Contributing:** See [CONTRIBUTING.md](CONTRIBUTING.md). All contributions submitted to this repository are accepted under the same AGPL-3.0 license.
