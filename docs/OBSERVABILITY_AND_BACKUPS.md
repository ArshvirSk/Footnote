# Footnote Observability, Cost Safety, Backups, and Load Testing

> Covers Milestone 5 controls: PII-scrubbed Sentry error reporting, structured JSON logs with `request_id` and `client_id`, uptime probes, metrics & alert thresholds, per-website and global monthly cost circuit breakers, Postgres PITR + tested restore drill, R2 object versioning, retention pruning, client export/deletion, and the 30,000-run mocked load test.

---

## 1. Error Tracking & Structured Logging

### 1.1 Sentry (Backend & Frontend, PII-Scrubbed)
- **Backend (`services/api/app/observability.py`)**:
  - `init_sentry()` initializes `sentry_sdk` (`FastApiIntegration`, `StarletteIntegration`, `send_default_pii=False`, `traces_sample_rate=settings.sentry_traces_sample_rate`) whenever `SENTRY_DSN` is set (called at API startup in `services/api/app/main.py`, Arq worker startup in `services/workers/app/worker.py`, and scheduler startup in `services/workers/app/scheduler.py`).
  - `scrub_sentry_event` strips `user.email`, `user.ip_address`, `user.username`, `Authorization`, `Cookie`, `Set-Cookie`, `X-CSRF-Token`, `X-Internal-Service`, `X-API-Key`, and scrubs inline email addresses, DB passwords, and API keys (`sk-*`, `AIza*`, `pplx-*`, `xai-*`, `ghp_*`) using `redact_value`/`redact_text` before transmission.
- **Frontend (`apps/web/src/lib/sentry.ts`, `apps/web/src/components/ObservabilityInit.tsx`, `apps/web/src/app/global-error.tsx`)**:
  - Initializes `@sentry/browser` when `NEXT_PUBLIC_SENTRY_DSN` is configured and attaches `scrubSentryBrowserEvent` (`beforeSend`) to scrub user PII, emails, Bearer tokens, cookies, and API keys from messages, headers, extras, and breadcrumbs.

### 1.2 Structured JSON Logs with `request_id` and `client_id`
- `services/api/app/logging.py` emits JSON lines when `ENVIRONMENT=production` (and colored console logs in dev/test), passing every event through `redact_sensitive_processor`.
- `services/api/app/main.py` HTTP middleware reads inbound `X-Request-Id` (or generates a UUIDv4), extracts `client_id` from route paths (`/api/v1/clients/{id}/...`, `/api/v1/reports/{id}`, `/feeds/{id}/...`) or `?client_id=`, binds `request_id`, `client_id`, `http_method`, and `http_path` via `structlog.contextvars.bind_contextvars`, clears contextvars in `finally`, and returns `X-Request-Id` on every response.

---

## 2. Uptime Probes, Operational Metrics & Alert Thresholds

### 2.1 Endpoints
- **Liveness**: `GET /health` -> `200 {"status": "ok", ...}` (zero external dependencies).
- **Readiness**: `GET /ready` -> checks Postgres (`SELECT 1`) and Redis (`PING`) with `2.5s` timeouts (`200 ready` or `503 not_ready` without leaking connection strings or credentials).
- **Operational Metrics (`owner`/`admin`, org-scoped)**: `GET /api/v1/admin/metrics` (supports `?format=json` and `?format=prometheus` exposition format):
  - Queue depth (`redis_arq_queue` via `ZCARD arq:queue`, plus DB `queued_answers` / `running_answers`).
  - Job failures (`failed_answers_24h`, `failed_answers_7d`, `failed_batches_7d`).
  - Collection success rate (`rate_24h`, `rate_7d`, `succeeded_24h`, `succeeded_7d`).
  - LLM + non-mock collection spend per website per UTC day (`llm_spend_per_website_per_day`, last 14 days by default).
  - Global monthly cost status (`global_monthly_spend_usd`, `global_monthly_cap_usd`, `global_ratio`).
  - Integration auth/sync failures (`integrations` with `status='error'` or `auth_status` in error/reconnect states).
  - Evaluated `alerts` object against documented thresholds below.

### 2.2 Documented Alert Thresholds

| Alert | Signal / Metric | Warning / Trigger Threshold | Automated Check | Action / Runbook |
|---|---|---|---|---|
| **Collection Failure Rate** | `failed_24h / (succeeded_24h + failed_24h)` (min 5 runs) | `> 20%` (`0.20`) | `alerts.collection_failure_rate` on `/admin/metrics` | Run **Engine check**, inspect provider status & quota/credits, check recent API changes |
| **Dead-Letter Queue / Failed Jobs** | `failed_answers_24h > 0` or `failed_batches_7d > 0` | `> 0` failed runs/batches | `alerts.dead_letter_queue` on `/admin/metrics` | Inspect `/ops/visibility` / `answers.error`, verify Redis worker health |
| **Spend Near Cap** | Website `client_spend / max_monthly_spend_usd` or `global_spend / GLOBAL_MONTHLY_COST_CAP_USD` | `>= 80%` (`COST_ALERT_THRESHOLD_PCT=0.80`) | `alerts.spend_near_cap` on `/admin/metrics` | Review `by_client` / daily spend table; adjust caps before breaker trips at `100%` |
| **Integration Auth Failures** | `integrations` rows in `error` or failed `auth_status` state | `> 0` | `alerts.integration_auth_failures` on `/admin/metrics` | Re-auth expired OAuth (7-day Testing token) or verify Service Account / WP credentials |
| **Queue Depth Spike** | `ZCARD arq:queue` (or `queued_answers`) | `> 1000` | `alerts.queue_depth_high` on `/admin/metrics` | Scale `worker` container replicas (`fly scale count worker=4`) |
| **Disk / Database Storage** | Neon project storage / Fly Postgres volume utilization | Warning `>= 75%`, Critical `>= 85%` | Host dashboard / Neon Console alert | Run retention prune (`POST /admin/maintenance/prune`), check `GET /admin/maintenance/tables` |

---

## 3. Per-Website & Global Monthly Cost Circuit Breaker

Implemented in `services/api/app/cost_breaker.py` (`evaluate_cost_circuit_breaker`) and enforced in both:
- **API Manual Runs**: `POST /api/v1/clients/{client_id}/collection/run` (returns HTTP `429` with the exact cap & spend amounts and logs `collection.circuit_breaker_tripped` to `audit_log`; `dry_run=true` also embeds `circuit_breaker` status and warnings).
- **Scheduled Worker Batches**: `schedule_collection` (`services/workers/app/worker.py`) checks the breaker for each non-mock client before inserting/enqueuing runs; if tripped, stops that client cleanly, records `stopped_reason = "monthly_cost_cap_exceeded"` in `collection_batches.stats`, and avoids creating orphaned queued rows.

Monthly spend combines current UTC-month `agent_runs.cost_usd` plus live non-mock collection runs (`answers WHERE mode = 'api' AND COALESCE(raw_json->>'mock', 'false') <> 'true'`) priced via `Settings.engine_price_per_call_usd`:
- **Per-website limit**: `clients.settings.billing_limits.max_monthly_spend_usd` (default `$500.00`).
- **Global platform limit**: `GLOBAL_MONTHLY_COST_CAP_USD` (default `$2,500.00`).

---

## 4. Backups, PITR, Object Versioning, Retention & Tested Restore Drill

### 4.1 Postgres Point-in-Time Recovery (PITR)
- **Neon (`production` branch)**:
  - Set Neon **Restore window (history retention)** to at least **7 days** (Launch / Scale plan) or **24 hours** (Free tier baseline) for instant timestamp/LSN branch recovery (`neon branches create --parent production --timestamp ...`).
  - Supplement cloud PITR with a scheduled encrypted `pg_dump --format=custom` archived nightly to a separate region/bucket with **>=30 day** retention.

### 4.2 Object Storage Versioning (Cloudflare R2 / S3)
- Enable **Bucket Versioning** and a **Noncurrent Version Expiration** lifecycle rule (e.g., retain deleted/overwritten versions for **30 days**, then expire) on `footnote-artifacts-prod`:
  - Cloudflare R2: Bucket **Settings → Object Versioning** (or AWS S3 `PutBucketVersioning` `Status=Enabled` + lifecycle `NoncurrentVersionExpiration: 30 days`).
  - When a client exercises deletion (`DELETE /api/v1/clients/{client_id}`), explicitly purge current objects (and purge noncurrent versions if fulfilling a legal erasure request before the 30-day window).

### 4.3 Data Retention Verification
- Retention pruning (`services/api/app/retention.py`, `prune_database_records`, exposed via `POST /api/v1/admin/maintenance/prune` with `dry_run=true` preview) removes failed `answers` (`>30d`), historical raw `answers` (`>365d`), old `agent_runs` (`>90d`), and `audit_log` (`>180d`, org-wide only) while preserving aggregated `daily_metrics` and `content_items`. Verified in `test_observability_cost_privacy_m5.py` and `test_m8_hardening.py`.

### 4.4 Tested Backup Restore Drill (`scripts/restore_drill.py`)
- Dumps source DB (`pg_dump --no-owner --no-privileges`), creates an isolated scratch database, restores cleanly with `ON_ERROR_STOP=1`, checks installed extensions (`vector`, `pg_trgm`, `pgcrypto`), verifies exact row-count parity across `organizations`, `clients`, `prompts`, `answers`, `content_items`, and `audit_log`, and drops the scratch database.
- **Latest verified drill execution (2026-12-13 against migrated + seeded `footnote_drill_src`)**:
  - Command: `python scripts/restore_drill.py --source-dsn ...`
  - Result: `{"status": "passed", "mode": "docker:footnote-db-1", "duration_ms": 1860, "extensions": ["pg_trgm", "pgcrypto", "plpgsql", "vector"], "row_counts": {"organizations": 1, "clients": 1, "prompts": 20, "answers": 60, "content_items": 0, "audit_log": 0}}`.

---

## 5. Client Data Export & Permanent Deletion

- **Export (`GET /api/v1/clients/{client_id}/export?format=json|csv`, `owner`/`admin`)**:
  - Exports client profile, brand memory, prompts, raw answers, citations, brand mentions, daily metrics, gaps, audits, content items/versions/approvals, publications, search analytics (`gsc_daily`, `gsc_query_daily`, `ga4_daily`), leads, memos, reports, `agent_runs`, and redacted metadata for `integrations` / `publish_targets` (**never exports `tokens_enc`, `config_enc`, or plaintext secrets**). Emits `client.data_exported` audit event.
- **Permanent Deletion (`DELETE /api/v1/clients/{client_id}?dry_run=true|false`, `owner`/`admin`)**:
  - `dry_run=true` previews exact counts (reversible = `false`).
  - `dry_run=false` runs `delete_client_completely` (`services/api/app/data_privacy.py`): deletes child tables in strict topological FK order + `clients` row in a single transaction, unlinks answer screenshots and removes storage keys (`screenshots/{cid}/`, `reports/{cid}/`, `clients/{cid}/`), deletes the hosted Feeds directory (`scratch/feeds/{cid}`), and writes an anonymized `client.deleted` receipt with table/artifact counts to `audit_log`.

---

## 6. Load Test Report (20 Websites x 125 Prompts x 4 Engines x 3 Runs = 30,000 Mocked Jobs)

Harness: `scripts/load_test.py --websites 20 --prompts 125 --engines 4 --runs 3` against Postgres 16 (`pgvector/pgvector:pg16`) with mocked adapters (`ALLOW_MOCK_ENGINES=true`).

### 6.1 Measured Results (Before vs. After Bottleneck Fixes & Migration `0020`)

| Metric | Baseline (Before Fixes) | After Lock Fix + `0020_load_test_indexes.sql` | Notes |
|---|---|---|---|
| **Total Jobs** | `30,000` (`0` errors) | `30,000` (`0` errors) | `20` clients × `125` prompts × `4` engines × `3` runs |
| **Schedule Throughput** | `29.265 s` (`1025.1 jobs/s`) | `40.075 s` (`748.6 jobs/s`) | Single-row SQL loops; extra index maintenance slightly increases write time |
| **Worker Execution Time** | `922.12 s` (`32.5 jobs/s`) | `994.244 s` (`30.2 jobs/s`) | Concurrency `20` (`worker_errors=0`); single Postgres `fsync` commit-bound |
| **Job Execution Latency** | Avg `613.79 ms`, P95 `700.07 ms`, Max `1224.10 ms` | Avg `660.97 ms`, P95 `802.31 ms`, Max `2910.46 ms` | Includes 3 serial transactions per run + citation/mention parsing |
| **Queue Drain Wait (Batch of 30k)** | Avg `465.8 s`, P95 `872.5 s` | Avg `518.7 s`, P95 `942.5 s` | 1-node queue drain from single T=0 burst |
| **Nightly Rollup (`30,000` answers)** | `2.339 s` (`80` metrics, `20` domains) | **`1.975 s`** (`-15.6%`) | Faster rollup over `idx_answers_client_run_day_status` |
| **Global Today Status Query** | `8.83 ms` | **`4.30 ms`** (`-51.3%`) | Used by `/admin/metrics` |
| **Per-Client Daily Plan (`EXPLAIN ANALYZE`)** | `Bitmap Heap Scan on answers` (`cost=88..1848`, `0.356 ms`) | **`Index Only Scan`** (`idx_answers_client_run_day_status`, `cost=0.29..141`, `0.131 ms`) | Zero heap fetches for daily collection status counts |

### 6.2 Bottlenecks Found & Fixes Applied
1. **Row-Lock Contention on Shared Cited Domains (Fixed)**:
   - Live `pg_stat_activity` during the baseline 30k run showed worker coroutines (`running=10` stalled on `UPDATE domains`) serializing on `UPDATE domains SET domain_type = 'competitor' WHERE domain_type <> 'owned' ...` for shared competitor/directory domains (`rivalcorp.example`), acquiring exclusive row locks even when `domain_type` was already `'competitor'`.
   - **Fix**: Updated `services/workers/app/worker.py` (`WHERE domain_type NOT IN ('owned', 'competitor')`) so existing competitor domains become a 0-row no-op, freeing all 20 worker slots (`running=20` observed).
2. **Missing Composite Indexes (Fixed in `db/migrations/0020_load_test_indexes.sql`)**:
   - Added partial/composite indexes: `idx_answers_client_run_day_status`, `idx_answers_collected_status`, `idx_answers_batch_id`, `idx_gaps_client_status`, `idx_brand_mentions_client_entity`, `idx_collection_batches_status_day`, and `idx_integrations_client_status`.
3. **Remaining Architectural Ceiling (Documented)**:
   - Single-container throughput stays around `~30 jobs/s` (`~16 min` for `30,000` runs) because each `collect_and_parse` opens 3 separate autocommit transactions and performs sequential per-citation inserts. In production, horizontal `worker` scaling (`4` replicas = `~120 jobs/s`, `~4 min` per 30k batch) plus batching `_store_parsed_answer` inserts stays comfortably inside the `00:00–06:00 UTC` nightly window.
