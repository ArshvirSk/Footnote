# Footnote Operator Runbook

Operational procedures for daily monitoring, incident response, failed collection recovery, secret rotation, and backup restoration.

---

## 1. Daily Checks (5 Minutes)

1. **Service Health & Readiness**:
   ```bash
   curl -fsS https://api.yourdomain.com/health
   curl -fsS https://api.yourdomain.com/ready
   # Expect HTTP 200 {"status":"ready","database":"ok","redis":"ok",...}
   ```
2. **Metrics & Alert Dashboard (`GET /api/v1/admin/metrics`)**:
   - Inspect `alerts`:
     - `collection_failure_rate.triggered` (`> 20%`)
     - `dead_letter_queue.triggered` (`failed_answers_24h > 0` or `failed_batches_7d > 0`)
     - `spend_near_cap.triggered` (`>= 80%` of website or global monthly cap)
     - `integration_auth_failures.triggered` (`integrations` with `error` or `reconnect_required`)
     - `queue_depth_high.triggered` (`> 1000` queued jobs)
   - Check `queue_depth.redis_arq_queue` has drained cleanly after nightly collection (`00:00–06:00 UTC`).
3. **Database & Worker Process Check** (`Fly.io`):
   ```bash
   fly status -a footnote-api-prod
   # Confirm api >= 2, worker >= 2, and scheduler == 1 (never >1 scheduler)
   ```

---

## 2. Incident Response Procedures

### 2.1 `GET /ready` Returns `503` (DB or Redis Unavailable)
1. Read JSON fields (`database`, `redis`) — secrets are never printed.
2. Check Neon Console (DB compute status / connection pool exhaustion) and Upstash Console (Redis health/memory).
3. Inspect structured logs (`fly logs -a footnote-api-prod`) filtering by `request_id` or `readiness_db_check_failed` / `readiness_redis_check_failed`.
4. If Neon pool is saturated, verify no runaway queries in `pg_stat_activity` and confirm workers (`scheduler` count = `1`) are not spawning duplicate batches.

### 2.2 Collection Failure Spike (`collection_failure_rate` or `dead_letter_queue`)
1. Open `/ops/visibility` or query `GET /api/v1/clients/{client_id}/collection/health` to view `failures[]` (`engine`, `error`, `attempts`).
2. Run **Engine check** (`POST /api/v1/clients/{client_id}/collection/engine-check`) to verify live provider key validity, HTTP `402`/`429` credit exhaustion, or upstream outage.
3. Top up exhausted provider credits (OpenAI / Gemini / Perplexity / xAI) — subsequent **Engine check** or scheduled runs recover engine availability automatically.

### 2.3 Monthly Cost Circuit Breaker Tripped (`HTTP 429` / `monthly_cost_cap_exceeded`)
1. Inspect `client_monthly_spend_usd` vs `client_monthly_cap_usd` and `global_monthly_spend_usd` vs `global_monthly_cap_usd` from `GET /api/v1/admin/metrics` or `collection_batches.stats`.
2. Verify no prompt misconfiguration or stuck loop caused excess runs (`GET /api/v1/admin/spend`).
3. Only after customer approval, raise `max_monthly_spend_usd` via `PATCH /api/v1/admin/clients/{client_id}/billing-limits` (or adjust `GLOBAL_MONTHLY_COST_CAP_USD` on Fly secrets).

### 2.4 Integration Auth Failures (`GSC` / `GA4` / `WordPress`)
- **OAuth 7-Day Expiry (`reconnect_required`)**: Ask the client or operator to re-authorize in Website Settings → Integrations (or move the Google OAuth app out of Testing mode per [docs/GOOGLE_OAUTH_VERIFICATION.md](GOOGLE_OAUTH_VERIFICATION.md)).
- **GA4 Permission Denied / Wrong ID**: Run **Test GA4 access** (`POST /api/v1/clients/{client_id}/integrations/ga4/test`) and apply the exact remediation returned (Service Account Viewer email or numeric Property ID vs `G-...` Measurement ID). Note GSC continues syncing cleanly even while GA4 is disconnected.

---

## 3. How to Re-Run Failed Collections

1. Ensure the root cause (provider key, credits, or cost cap) is fixed and verified with `POST /api/v1/clients/{client_id}/collection/engine-check`.
2. Preview scope & estimated cost (`dry_run=true`):
   ```bash
   POST /api/v1/clients/{client_id}/collection/run?dry_run=true
   ```
3. Execute manual collection (`mock: false` on non-demo websites):
   ```bash
   POST /api/v1/clients/{client_id}/collection/run
   ```
   *(Idempotency key `(client_id, prompt_id, engine, run_index, run_day)` increments `run_index` cleanly without overwriting earlier raw answers.)*
4. Confirm queued runs drain to `succeeded` in `GET .../collection/health` and roll up into `daily_metrics`.

---

## 4. How to Rotate Secrets

### 4.1 AES-256-GCM `ENCRYPTION_KEY` (Zero-Downtime Versioned Rotation)
Full architecture in [docs/SECURITY_REVIEW.md](SECURITY_REVIEW.md#6-encryption-key-rotation-procedure-servicesapiappcryptopy):
1. Move current `ENCRYPTION_KEY` into `ENCRYPTION_PREVIOUS_KEYS="v1:<OLD_BASE64_KEY>"`.
2. Set new 32-byte key (`openssl rand -base64 32`) as `ENCRYPTION_KEY` and bump `ENCRYPTION_KEY_ID="v2"` on both API and Worker containers:
   ```bash
   fly secrets set -a footnote-api-prod ENCRYPTION_KEY="<NEW>" ENCRYPTION_KEY_ID="v2" ENCRYPTION_PREVIOUS_KEYS="v1:<OLD>"
   ```
3. Preview rows needing re-encryption (`owner`/`admin`):
   `POST /api/v1/admin/maintenance/reencrypt?dry_run=true`
4. Re-wrap all `publish_targets.config_enc` and `integrations.tokens_enc`:
   `POST /api/v1/admin/maintenance/reencrypt`
5. Confirm `dry_run=true` now reports `0` pending rows, then unset `ENCRYPTION_PREVIOUS_KEYS`.

### 4.2 Other Critical Secrets
- **`SUPABASE_JWT_SECRET`**: Rotating invalidates all active JWT access tokens; users re-authenticate or refresh if `auth_sessions` remain valid, or call `logout-all` / truncate `auth_sessions` on incident containment.
- **`EDGE_SERVICE_TOKEN`**: Update simultaneously on Fly API secrets and Cloudflare Worker (`wrangler secret put SERVICE_TOKEN`).
- **Database / Redis Credentials**: Rotate password in Neon/Upstash, update `DATABASE_URL`, `DATABASE_URL_UNPOOLED`, `REDIS_URL` secrets (`fly secrets set`), and verify `GET /ready` returns `200`.

---

## 5. How to Restore from Backup

1. **Automated Restore Verification Drill (Non-Destructive)**:
   ```bash
   DATABASE_URL_UNPOOLED="postgresql://..." python scripts/restore_drill.py
   ```
   Confirms `pg_dump` restores cleanly into an isolated scratch DB with `vector` extension and exact table counts intact.
2. **Neon Point-in-Time Recovery (PITR) for Production Incident**:
   - Identify UTC timestamp right before the accidental write/deletion.
   - Create an instant recovery branch in Neon:
     ```bash
     neon branches create --project-id <PROJECT_ID> --parent production --name recovery-$(date +%Y%m%d%H%M) --timestamp "YYYY-MM-DDTHH:MM:SSZ"
     ```
   - Point staging API / `scripts/restore_drill.py` at the recovery branch, verify critical tables (`clients`, `content_items`, `answers`, `publications`), then either switch `DATABASE_URL` or `pg_dump` / selectively restore affected rows into `production`.
3. **Object Storage Version Restore (Cloudflare R2 / S3)**:
   - List object versions in the `footnote-artifacts-prod` bucket for the affected key (`reports/{cid}/...`) and restore the prior non-deleted version marker.
