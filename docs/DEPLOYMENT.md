# Footnote Deployment Guide

This guide prepares staging and production deployments for Footnote **without coupling application code to a single cloud**. Nothing in this repository deploys automatically until you create accounts, add secrets, and approve production promotion.

---

## 1. Architecture Options Compared

| Layer | Option A — Default Managed Split (Recommended) | Option B — Consolidated Container PaaS (Railway / Render) |
|---|---|---|
| **Web Frontend** (`apps/web`) | **Vercel** (zero-config Next.js App Router, preview URLs, edge CDN) | **Vercel** or containerized Next.js (`apps/web/Dockerfile`) on Railway |
| **API + Worker + Scheduler** | **Fly.io** (`[processes]` `api`, `worker`, `scheduler` in `infra/fly/fly.*.toml`) | **Railway** (3 services from `services/api/Dockerfile` & `services/workers/Dockerfile`) |
| **Postgres (pgvector)** | **Neon** (serverless branching, direct + pooled endpoints, native `.env` integration) | **Supabase Postgres** or Railway Managed Postgres (with `pgvector` extension) |
| **Redis** | **Upstash Redis** (TLS `rediss://`, pay-per-request, global/low-idle cost) | Railway Redis / Render Key Value |
| **Object Storage** | **Cloudflare R2** (S3-compatible, zero egress fees for reports & feeds) | AWS S3 or Supabase Storage (S3 compatibility mode) |
| **DNS, TLS & `/feeds/*` Proxy** | **Cloudflare** DNS + Universal SSL + `/feeds` proxy Worker (`infra/cloudflare/`) | Cloudflare DNS + Nginx sidecar (`infra/nginx/feeds-proxy.conf`) |
| **Pros** | Generous free/low-cost tiers, DB branching per PR/staging, zero R2 egress, edge caching for Feeds | Fewer vendor accounts/dashboards, single invoice |
| **Cons** | 5 accounts to wire (Vercel, Fly.io, Neon, Upstash, Cloudflare) | No Neon instant DB branching; egress charges on S3/PaaS |

The rest of this guide gives **exact steps for Option A (Default Stack)**.

---

## 2. Process Topology & Health Checks

Footnote separates stateful scheduling from stateless request serving and horizontally scalable queue consumers:

| Process Type | Image / Command | Replicas | Probe / Graceful Shutdown |
|---|---|---|---|
| `api` | `services/api/Dockerfile` -> `uvicorn services.api.app.main:app --host 0.0.0.0 --port ${PORT:-8000} --timeout-graceful-shutdown 30` | Staging: `1`, Prod: `2+` | Liveness `GET /health` (`200`); Readiness `GET /ready` (`200` only when Postgres `SELECT 1` and Redis `PING` succeed, else `503`); `SIGTERM` disposes SQLAlchemy pool |
| `worker` | `services/workers/Dockerfile` -> `arq services.workers.app.worker.WorkerExecutionSettings` | Staging: `1`, Prod: `2+` | `cron_jobs = []` (pure queue consumer); `HEALTHCHECK` pings Redis; `SIGTERM` disposes DB pool |
| `scheduler` | `services/workers/Dockerfile` -> `python -m services.workers.app.scheduler` | **Always `1`** | Standalone cron service (`00:00` UTC daily batch, `06:00` rollup, `07:00` GSC, `07:15` GA4, Mon `08:00` digest); uses atomic Redis `SET NX EX` slot locks so restarts never double-enqueue |
| `web` | Vercel native Next.js (`apps/web`) or `apps/web/Dockerfile` (`node server.js`) | Auto-scaled | Container `HEALTHCHECK` requests `/login` |

> **Critical rule**: Never run `WorkerSettings` (which includes `cron_jobs`) on multiple `worker` replicas in production. Use `WorkerExecutionSettings` for `worker` containers and `services/workers/app/scheduler.py` for the single `scheduler` container.

---

## 3. Migration Strategy

1. **Separate deploy step**: Migrations **never** run inside API startup (`uvicorn`). They execute via `python scripts/migrate.py` in Fly.io's `[deploy] release_command` and in `.github/workflows/deploy.yml` **before** rolling new containers.
2. **Unpooled connection**: `scripts/migrate.py` prefers `DATABASE_URL_UNPOOLED` (Neon direct endpoint) because PgBouncer transaction pooling interferes with DDL locks/session state.
3. **Checksum & idempotency**: `public.schema_migrations` records `(filename, sha256, applied_at)`. Re-running skips already-applied files and aborts if an applied file's SHA-256 changed.
4. **No silent destructive SQL**: `scripts/migrate.py` statically inspects unapplied SQL files and **refuses** (`exit 2`) if it detects `DROP TABLE`, `ALTER TABLE ... DROP`, `TRUNCATE`, `DROP DATABASE`, `DROP SCHEMA`, or an unscoped `DELETE FROM` unless a human operator manually runs `python scripts/migrate.py --allow-destructive`. Use expand-and-contract migrations (add nullable column -> deploy code -> backfill -> deprecate old column in a later manual pass).
5. **Status check**: Run `python scripts/migrate.py --check` before deploying to confirm whether pending migrations exist (exits `1` if pending).

---

## 4. Step-by-Step Setup (Default Stack)

### Step A: Managed Postgres (Neon)
1. Create a Neon project (`footnote`). Create two branches: `production` and `staging`.
2. Enable `pgvector` (included in `db/migrations/0001_init.sql`).
3. Note **two** connection strings per branch (`staging` and `production`):
   - Pooled host (`-pooler...`) -> `DATABASE_URL`
   - Direct/unpooled host -> `DATABASE_URL_UNPOOLED` (for `scripts/migrate.py`)
4. Apply baseline schema once:
   ```bash
   DATABASE_URL_UNPOOLED="postgresql://..." python scripts/migrate.py
   ```

### Step B: Managed Redis (Upstash)
1. Create two Upstash Redis databases: `footnote-staging` and `footnote-prod` (in the same region as Fly.io, e.g. `us-east-1` / `iad`).
2. Copy the TLS URL (`rediss://default:<password>@<host>:6379`) -> `REDIS_URL`. (`arq` and `redis.asyncio` enable TLS automatically for `rediss://`.)

### Step C: Object Storage (Cloudflare R2)
1. Create buckets `footnote-artifacts-staging` and `footnote-artifacts-prod` in Cloudflare R2.
2. Create an API token scoped to **Object Read & Write** for those buckets only.
3. Configure S3 env vars on API and Worker containers:
   - `STORAGE_PROVIDER=s3`
   - `STORAGE_BUCKET=footnote-artifacts-prod`
   - `STORAGE_ENDPOINT_URL=https://<CLOUDFLARE_ACCOUNT_ID>.r2.cloudflarestorage.com`
   - `STORAGE_REGION=auto`
   - `STORAGE_ACCESS_KEY` / `STORAGE_SECRET_KEY`

### Step D: API, Worker & Scheduler Host (Fly.io)
1. Install `flyctl` and authenticate (`fly auth login`).
2. Create two apps:
   ```bash
   fly apps create footnote-api-staging
   fly apps create footnote-api-prod
   ```
   *(Update `app = ...` in `infra/fly/fly.staging.toml` and `infra/fly/fly.production.toml` to match your exact Fly app names if taken globally.)*
3. Set secrets on each app (`fly secrets set -a <app> KEY=VALUE ...` — never commit secrets):
   - `DATABASE_URL`, `DATABASE_URL_UNPOOLED`, `REDIS_URL`, `SUPABASE_JWT_SECRET`, `ENCRYPTION_KEY`, `ENCRYPTION_KEY_ID`, `EDGE_SERVICE_TOKEN`, `APP_BASE_URL`, `CORS_ORIGINS`, `STORAGE_*`, `SMTP_*`, `STRIPE_WEBHOOK_SECRET`, and configured AI/Google credentials.
4. Initial manual verify (or let GitHub Actions deploy):
   ```bash
   fly deploy -c infra/fly/fly.staging.toml --dockerfile services/api/Dockerfile . --remote-only
   fly scale count api=1 worker=1 scheduler=1 -c infra/fly/fly.staging.toml
   ```

### Step E: Web Frontend (Vercel)
1. Import the GitHub repository into Vercel with **Root Directory** = `apps/web` (auto-reads `apps/web/vercel.json`).
2. Configure environment variables per Vercel environment (`Preview` = staging, `Production` = prod):
   - `NEXT_PUBLIC_API_URL=https://api-staging.yourdomain.com` (Preview)
   - `NEXT_PUBLIC_API_URL=https://api.yourdomain.com` (Production)
3. Note your **Project ID** and **Org ID** (`apps/web/.vercel/project.json` after `vercel link`, or Vercel Project Settings) for GitHub Actions CI/CD secrets.

### Step F: Staging & Production CI/CD (`.github/workflows/deploy.yml`)
1. In GitHub repository **Settings → Environments**:
   - Create `staging` (auto-deploys on `main` push once secrets exist).
   - Create `production` and enable **Required reviewers** (add yourself) so production deploys pause for manual approval.
2. Add GitHub Actions **Secrets** (under Repository or Environment secrets):
   - `STAGING_DATABASE_URL_UNPOOLED`, `PROD_DATABASE_URL_UNPOOLED`
   - `FLY_API_TOKEN` (`fly tokens create deploy -x 999999h`)
   - `VERCEL_TOKEN`, `VERCEL_ORG_ID`, `VERCEL_PROJECT_ID`
   - `CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_ACCOUNT_ID`
3. Note: `.github/workflows/deploy.yml` builds all 3 production Dockerfiles on every `main` push and skips cloud deploy commands cleanly while provider tokens are empty.

---

## 5. Custom Domains, TLS & Feeds Proxy Setup

### 5.1 App & API Custom Domains (Cloudflare DNS + TLS)
1. Point your domain's authoritative DNS to **Cloudflare** with SSL/TLS mode set to **Full (strict)**.
2. **Web app (`app.yourdomain.com`)**:
   - Add `app.yourdomain.com` (and `staging.yourdomain.com`) in Vercel Project **Settings → Domains**.
   - Create Cloudflare `CNAME` (`app` -> `cname.vercel-dns.com`, DNS only or Cloudflare proxy with Full Strict after cert issuance).
3. **API origin (`api.yourdomain.com`)**:
   - Provision Fly TLS certificates:
     ```bash
     fly certs add api-staging.yourdomain.com -a footnote-api-staging
     fly certs add api.yourdomain.com -a footnote-api-prod
     ```
   - Create the `A`/`AAAA` or `CNAME` records shown by `fly certs show` in Cloudflare DNS (keep `api` DNS-only **"gray cloud"** or **Full (strict)**).
4. Set `APP_BASE_URL=https://app.yourdomain.com` and `CORS_ORIGINS=https://app.yourdomain.com` on production API containers, and `GOOGLE_OAUTH_REDIRECT_URI=https://app.yourdomain.com/ops/websites` if using Google OAuth.

### 5.2 Hosted Feeds Proxy (`/feeds/*` & CNAME Fallback)
Two verified Worker artifacts live in the repo:
- Standalone `/feeds` reverse proxy: [infra/cloudflare/feeds-proxy-worker.ts](file:///c:/ASK_Main/ASK/Projects/Footnote/infra/cloudflare/feeds-proxy-worker.ts) + [infra/cloudflare/wrangler.toml](file:///c:/ASK_Main/ASK/Projects/Footnote/infra/cloudflare/wrangler.toml)
- Full edge search + `/feeds/*` + bot telemetry Worker: [apps/feeds-edge/src/index.ts](file:///c:/ASK_Main/ASK/Projects/Footnote/apps/feeds-edge/src/index.ts) + [apps/feeds-edge/wrangler.toml](file:///c:/ASK_Main/ASK/Projects/Footnote/apps/feeds-edge/wrangler.toml)

1. Deploy the proxy Worker:
   ```bash
   # Update BACKEND_ORIGIN in infra/cloudflare/wrangler.toml first
   npx wrangler deploy -c infra/cloudflare/wrangler.toml --env production
   ```
2. **Recommended subdirectory route** (shares client apex SEO authority):
   - In the client's Cloudflare zone, add Worker Route `*clientdomain.com/feeds/*` -> `footnote-feeds-proxy-production`.
3. **DNS/CNAME fallback** (`feeds.clientdomain.com`):
   - Client sets `feeds.clientdomain.com CNAME edge.yourdomain.com`.
   - Set `CLIENT_ID_BY_HOST` JSON secret/var on the Worker (`{"feeds.clientdomain.com":"<client_uuid>"}`), or use [infra/nginx/feeds-proxy.conf](file:///c:/ASK_Main/ASK/Projects/Footnote/infra/nginx/feeds-proxy.conf).
4. Verify end-to-end after publishing an approved page:
   ```bash
   curl -fsSI https://clientdomain.com/feeds/<client_id>/<slug>.html
   # Expect HTTP/2 200, X-Footnote-Proxy: cloudflare-worker, and published HTML with canonical + JSON-LD
   ```

---

## 6. Complete Environment Variable Matrix

> Never commit real values. Use `CHANGE_ME_*` only in local dev examples; `Settings.assert_production_safe()` refuses startup in `ENVIRONMENT=production` if `ENCRYPTION_KEY`, `SUPABASE_JWT_SECRET`, or DB passwords are empty or placeholders.

| Name | Service(s) | Required? | Secret? | Example Placeholder | Notes |
|---|---|---|---|---|---|
| `ENVIRONMENT` | API, Worker, Scheduler | Yes | No | `production` | Enables fail-closed prod guards, `Secure` cookies, HSTS, JSON logs, disables `/dev-login` |
| `LOG_LEVEL` | API, Worker, Scheduler | No | No | `info` | `debug`, `info`, `warning`, `error` |
| `PORT` | API, Web | No | No | `8000` | Listening port (`3000` for standalone Web) |
| `API_HOST` / `API_PORT` | API | No | No | `0.0.0.0` / `8000` | Default Uvicorn bind |
| `DATABASE_URL` | API, Worker, Scheduler | Yes | Yes | `postgresql://USER:PASS@ep-pooler.neon.tech/neondb?sslmode=require` | Runtime asyncpg connection (auto-adds `postgresql+asyncpg://`) |
| `DATABASE_URL_UNPOOLED` | Migrate, API | Yes (Neon) | Yes | `postgresql://USER:PASS@ep-direct.neon.tech/neondb?sslmode=require` | Direct Postgres connection for `scripts/migrate.py` |
| `DATABASE_URL_SYNC` | Migrate, Tests | No | Yes | `postgresql://USER:PASS@host:5432/footnote` | Derived from `DATABASE_URL_UNPOOLED` when empty |
| `NEON_BRANCH` | Tooling | No | No | `production` | Set by Neon CLI |
| `REDIS_URL` | API, Worker, Scheduler | Yes | Yes | `rediss://default:PASS@host.upstash.io:6379` | Supports TLS `rediss://` for Upstash |
| `SUPABASE_JWT_SECRET` | API | Yes | Yes | `$(openssl rand -base64 32)` | >=16 chars non-default HS256 signing key |
| `SUPABASE_SERVICE_ROLE_KEY` | API | No | Yes | `CHANGE_ME_OPTIONAL_LEGACY` | Reserved legacy field |
| `APP_BASE_URL` | API | Yes | No | `https://app.example.com` | Base URL for email verification, password reset & invite links |
| `CORS_ORIGINS` | API | Yes | No | `https://app.example.com` | Comma-separated allowed web origins |
| `ACCESS_TOKEN_TTL_MINUTES` | API | No | No | `15` | JWT access token lifetime |
| `REFRESH_TOKEN_TTL_DAYS` | API | No | No | `14` | Rotating refresh cookie lifetime |
| `REQUIRE_VERIFIED_EMAIL` | API | No | No | `true` | Blocks unverified email login when `true` |
| `COOKIE_SECURE` | API | Prod: Yes | No | `true` | Auto-forced `true` when `ENVIRONMENT=production` |
| `COOKIE_SAMESITE` | API | No | No | `lax` | `lax`, `strict`, or `none` (use `none` only if API & Web are cross-site) |
| `AUTH_RATE_LIMIT_MAX` | API | No | No | `20` | Max auth attempts per window |
| `AUTH_RATE_LIMIT_WINDOW_SECONDS` | API | No | No | `60` | Sliding window duration |
| `AUTH_LOCKOUT_THRESHOLD` | API | No | No | `5` | Failed logins before temporary lockout |
| `AUTH_LOCKOUT_MINUTES` | API | No | No | `15` | Lockout duration |
| `SMTP_HOST` / `SMTP_PORT` | API | Prod: Yes | No | `smtp.resend.com` / `587` | Empty falls back to dev in-memory outbox |
| `SMTP_USERNAME` / `SMTP_PASSWORD` | API | Prod: Yes | Yes | `resend` / `re_xxxx` | Transactional auth/invite SMTP credentials |
| `SMTP_FROM_EMAIL` / `SMTP_USE_TLS` | API | Prod: Yes | No | `noreply@example.com` / `true` | Verified sender address |
| `ENCRYPTION_KEY` | API, Worker | Yes | Yes | `$(openssl rand -base64 32)` | AES-256-GCM key for CMS & OAuth secrets |
| `ENCRYPTION_KEY_ID` | API, Worker | No | No | `v1` | Active key tag written in `v2:<kid>:` ciphertexts |
| `ENCRYPTION_PREVIOUS_KEYS` | API, Worker | Rotation | Yes | `v1:OLD_KEY_BASE64` | Comma-separated retired keys during rotation |
| `EDGE_SERVICE_TOKEN` | API, Edge Worker | Yes | Yes | `$(openssl rand -hex 32)` | Must match `SERVICE_TOKEN` in Cloudflare Edge Worker |
| `MAX_REQUEST_BODY_BYTES` | API | No | No | `2097152` | Max HTTP request body (`413` above limit) |
| `SSRF_ALLOW_LOOPBACK_NON_PROD` | API, Worker | No | No | `false` | Always ignored in `production` (loopback always blocked) |
| `RLS_ENFORCE_NON_BYPASS_ROLE` | API | No | No | `false` | Enables `SET LOCAL ROLE footnote_app` (see `docs/SECURITY_REVIEW.md`) |
| `STRIPE_WEBHOOK_SECRET` | API | Billing | Yes | `whsec_xxxx` | Empty disables `/api/v1/webhooks/stripe` (`503`) |
| `OPENAI_API_KEY` | API, Worker | Per engine | Yes | `sk-proj-...` | Enables live ChatGPT collection & LLM judge |
| `GEMINI_API_KEY` | API, Worker | Per engine | Yes | `AIza...` | Enables live Gemini collection |
| `PERPLEXITY_API_KEY` | API, Worker | Per engine | Yes | `pplx-...` | Enables live Perplexity collection |
| `XAI_API_KEY` | API, Worker | Per engine | Yes | `xai-...` | Enables live Grok collection |
| `ANTHROPIC_API_KEY` | API, Worker | Per engine | Yes | `sk-ant-...` | Reserved/Claude engine support |
| `GOOGLE_AIO_API_KEY` | API, Worker | No | Yes | `` | Google AI Overviews provider key |
| `ALLOW_MOCK_ENGINES` | API, Worker | No | No | `false` | Must remain `false` in production (demo clients only) |
| `COLLECTION_JITTER_SECONDS` | Worker | No | No | `120` | Nightly fan-out stagger |
| `DEFAULT_DAILY_CALL_CAP` | API, Worker | No | No | `2000` | Per-website default daily engine call cap |
| `GLOBAL_MONTHLY_COST_CAP_USD` | API, Worker | No | No | `2500.0` | Global monthly platform cost circuit breaker ceiling |
| `COST_ALERT_THRESHOLD_PCT` | API | No | No | `0.80` | Ratio (`0..1`) triggering `spend_near_cap` alert |
| `ENGINE_PRICE_*_USD` / `LLM_AGENT_*_USD` | API | No | No | `0.008` | Per-engine/agent dry-run cost estimator overrides |
| `JUDGE_MODE` / `JUDGE_MODEL` | Worker | No | No | `rules` / `gpt-5-mini` | `rules` or `llm` |
| `PAGESPEED_API_KEY` | API | No | Yes | `AIza...` | Optional PageSpeed Insights key for audits |
| `STORAGE_PROVIDER` / `STORAGE_BUCKET` | API, Worker | Prod: Yes | No | `s3` / `footnote-artifacts-prod` | Object storage adapter (`s3` for R2/S3/MinIO) |
| `STORAGE_ENDPOINT_URL` / `STORAGE_REGION` | API, Worker | Prod: Yes | No | `https://<acct>.r2.cloudflarestorage.com` / `auto` | S3/R2 endpoint and region |
| `STORAGE_ACCESS_KEY` / `STORAGE_SECRET_KEY` | API, Worker | Prod: Yes | Yes | `R2_ACCESS_KEY` / `R2_SECRET_KEY` | S3/R2 credentials |
| `STORAGE_PUBLIC_URL_PREFIX` | API | No | No | `` | Optional CDN prefix for exported artifacts |
| `GOOGLE_SERVICE_ACCOUNT_JSON` | API, Worker | Optional | Yes | `{"type":"service_account",...}` | Preferred raw JSON secret in containers (use instead of file path) |
| `GOOGLE_SERVICE_ACCOUNT_JSON_PATH` | API, Worker | Optional | No | `` | Local file path fallback outside git |
| `GOOGLE_OAUTH_CLIENT_ID` / `SECRET` | API, Worker | Optional | Yes | `...apps.googleusercontent.com` / `GOCSPX-...` | Read-only GSC/GA4 OAuth client |
| `GOOGLE_OAUTH_REDIRECT_URI` | API | Optional | No | `https://app.example.com/ops/websites` | Must match Google Cloud OAuth authorized redirect URI |
| `GSC_QUERY_DAILY_ROW_CAP` / `GOOGLE_SYNC_MAX_QPS` | Worker | No | No | `250` / `4.0` | Search Console daily cap and quota throttle |
| `SENTRY_DSN` | API, Worker, Scheduler | No | Yes | `https://...@sentry.io/...` | Enables PII-scrubbed backend Sentry error/trace reporting |
| `SENTRY_TRACES_SAMPLE_RATE` | API, Worker, Scheduler | No | No | `0.05` | Backend Sentry performance sample rate |
| `NEXT_PUBLIC_SENTRY_DSN` | Web (build+run) | No | No | `https://...@sentry.io/...` | Public DSN enabling PII-scrubbed browser Sentry reporting |
| `NEXT_PUBLIC_API_URL` | Web (build+run) | Yes | No | `https://api.example.com` | Public URL of Footnote API reachable by browser |
| `NEXT_BUILD_STANDALONE` | Web (Docker) | Docker only | No | `1` | Enables `.next/standalone` in `apps/web/Dockerfile` |
| `BACKEND_ORIGIN` / `CLIENT_ID_BY_HOST` | CF Feeds Proxy | Prod: Yes | No | `https://api.example.com` | Cloudflare Worker `feeds-proxy-worker.ts` vars |
| `BACKEND_URL` / `SERVICE_TOKEN` | CF Edge Worker | Optional | Yes | `https://api.example.com` | `apps/feeds-edge` Worker + KV `API_KEYS` |
| `FLY_API_TOKEN`, `VERCEL_TOKEN`, `VERCEL_ORG_ID`, `VERCEL_PROJECT_ID`, `CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_ACCOUNT_ID`, `STAGING_DATABASE_URL_UNPOOLED`, `PROD_DATABASE_URL_UNPOOLED` | GitHub Actions | CI Deploy | Yes | `GitHub Secrets` | Provider deploy credentials added manually in GitHub Settings |

---

## 7. Production Launch Checklist

- [ ] **Secrets & Production Guards**: `ENVIRONMENT=production`, unique 32-byte `ENCRYPTION_KEY`, unique `SUPABASE_JWT_SECRET`, non-default DB password, `ALLOW_MOCK_ENGINES=false`, `REQUIRE_VERIFIED_EMAIL=true`, `COOKIE_SECURE=true`.
- [ ] **Migrations & Backups**: `python scripts/migrate.py --check` returns `0`; Neon automated PITR/backups active on `production` branch.
- [ ] **Process Topology**: `api` (`>=2` instances), `worker` (`>=2` instances running `WorkerExecutionSettings`), and **`scheduler` (`1` instance)** all healthy (`GET /health` and `GET /ready` returning `200`).
- [ ] **HTTPS, Cookies & CORS**: `APP_BASE_URL` and `CORS_ORIGINS` match exact `https://app...` domain; if `api.` and `app.` share a registrable apex (`*.example.com`), `COOKIE_SAMESITE=lax` works; if on different apex domains, configure `COOKIE_SAMESITE=none` + `COOKIE_SECURE=true`.
- [ ] **Email Delivery**: `SMTP_*` verified with SPF/DKIM/DMARC so signup verification, password resets, and invitations do not land in spam.
- [ ] **Feeds Proxy**: Client domain `/feeds/*` Cloudflare Worker route (or `feeds.` CNAME fallback) returns HTTP `200` with `X-Footnote-Proxy`, `<link rel="canonical">`, and JSON-LD, while unpublished drafts return `404`.
- [ ] **GitHub Environment Protection**: `production` environment in GitHub Actions requires manual reviewer approval.
- [ ] **Auth Verification**: Confirm `POST /api/v1/auth/dev-login` returns `404` on live API; verify cookie login + CSRF + invite acceptance in browser.
