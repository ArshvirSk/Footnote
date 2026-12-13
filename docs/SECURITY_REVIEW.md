# Footnote Security Review

> Scope: Multi-tenant agency and client-portal security architecture, Milestone 3 hardening controls, automated isolation verification, key rotation procedure, dependency scanning policy, and known gaps.

---

## 1. Threat Model Summary

Footnote operates as a multi-tenant B2B SaaS platform with two distinct user planes:

1. **Agency / Operator Plane (`/api/v1/clients/*`, `/api/v1/admin/*`, `/api/v1/reports/*`, `/api/v1/storage/*`)**:
   - Roles: `owner`, `admin`, `strategist`, `editor` bound to an `organization_id` via `org_members`.
   - Operators manage multiple client websites belonging to **their organization**, configure integrations (Google OAuth / Service Account, WordPress / CMS / Feeds), run audits, draft/verify content, and inspect org-scoped admin logs and spend.
2. **Client Portal Plane (`/api/v1/portal/*`)**:
   - Roles: `client_approver`, `client_viewer` bound to specific `client_id` rows via `client_members`.
   - External client stakeholders must never view or mutate agency-level `/clients` lists, admin endpoints, or sibling clients (`client A1` vs `client A2` or `org B`). `client_viewer` is strictly read-only; `client_approver` may only act on approval decisions for their assigned `client_id`.
3. **Public & Service-to-Service Plane**:
   - Auth flows (`/api/v1/auth/*`), health endpoints (`/health`, `/ready`), Stripe billing webhooks (`/api/v1/billing/webhook` signed via `Stripe-Signature`), public Feeds serving (`/feeds/{client_id}/{filename}`), and edge service-token endpoints (`/api/v1/edge/search`, `/api/v1/edge/bot-hit`).

Primary threats addressed:
- **Cross-organization / cross-client IDOR**: supplying another tenant's `client_id`, `artifact_key`, or nested `item_id` / `version_id` / `target_id` / `approval_id` / `report_id` under an attacker's valid `client_id`.
- **Privilege escalation**: `client_viewer` calling mutation endpoints (such as Search Console sync or `/clients`), `editor`/`strategist` calling `admin`/`owner` maintenance endpoints, or `dev-login` / default secrets left active in `production`.
- **Server-Side Request Forgery (SSRF)**: outbound fetches triggered by site onboarding/crawling, domain discovery, brand ingestion, WordPress/webhook publishing, or post-publish verification targeting cloud metadata (`169.254.169.254`), loopback (`127.0.0.1`, `::1`), RFC1918 private networks, or IPv4-mapped IPv6 (`::ffff:127.0.0.1`).
- **Secret leakage & stale key exposure**: CMS passwords, Google service-account JSONs, OAuth refresh tokens, JWT secrets, or DSN passwords appearing in structured logs, error responses, or unrotated ciphertext.
- **Unpublished content exposure**: draft/unapproved HTML written to `/feeds` storage being readable prior to explicit publication.

---

## 2. Authentication, Sessions & CSRF Controls

Documented in detail in [docs/AUTH.md](AUTH.md). Key controls enforced in code:
- **Password & Token Auth**: Salted scrypt hashes; short-lived HS256 JWT access tokens + database-backed rotating refresh tokens stored in `httpOnly`, `SameSite` cookies (`EFFECTIVE_COOKIE_SECURE` auto-enabled when `ENVIRONMENT=production`).
- **CSRF Protection**: State-changing authenticated requests backed by auth cookies require matching `X-CSRF-Token` double-submit validation (`services/api/app/auth.py`).
- **Production Fail-Closed Guards**: `Settings.assert_production_safe()` refuses API startup if `ENVIRONMENT=production` with default/empty `SUPABASE_JWT_SECRET`, `ENCRYPTION_KEY`, default dev DB passwords, or `ALLOW_MOCK_ENGINES=true`; `/api/v1/auth/dev-login` returns `404` when `ENVIRONMENT=production`.
- **Abuse Controls & Audit Trail**: Per-IP/email rate limiting and temporary account lockout on auth endpoints (`auth_rate_limit_max`, `auth_lockout_threshold`, `auth_lockout_minutes`), `Cache-Control: no-store` on `/api/v1/auth/*`, and `audit_log` entries for login, invitation, and role changes.

---

## 3. Tenant Isolation & PostgreSQL RLS Architecture

### 3.1 Enforcement Layers (Honest Architecture Statement)

Tenant isolation currently relies on **two complementary layers**:

1. **Primary Enforcement — Application Layer (`services/api/app/auth.py` + route queries)**:
   - Every tenant-scoped route verifies `has_client_access(user, client_id, db)` (checking `org_members` ownership of the client's `org_id` for internal roles, or `client_members` membership for portal roles) and role gates (`require_roles(...)`).
   - Nested resource routes filter `WHERE id = :nested_id AND client_id = :client_id` so foreign nested UUIDs under a valid `client_id` return `404` instead of leaking or mutating cross-tenant rows.
   - `/api/v1/admin/*` endpoints scope `audit_log`, `agent_runs`, spend summaries, `rebaseline_prompts`, and `prune_database_records` to `user.org_id`, and validate `has_client_access` when a specific `client_id` is supplied.
   - `/api/v1/storage/*` (`_authorize_artifact_key`) parses `reports/{cid}/...`, `clients/{cid}/...`, and `orgs/{oid}/...` keys before signing URLs or returning files.

2. **Database Layer — PostgreSQL Row-Level Security (`db/migrations/` + `0019_rls_defense_in_depth.sql`)**:
   - **Important PostgreSQL role reality**: By default, the database connection roles used by local dev (`postgres` superuser) and managed Neon (`neondb_owner`, table owner) **bypass RLS** (`rolsuper = true`, `rolbypassrls = true`, or owning the tables without `FORCE ROW LEVEL SECURITY`).
   - `db/migrations/0019_rls_defense_in_depth.sql` adds:
     - Dedicated `footnote_app` database role with `NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS`.
     - Explicit `tenant_access` RLS policies across all base/partitioned tables containing `client_id`, `security_invoker = true` on `ai_referral_daily`, and `org_invitations_access` on `user_invitations`.
   - `RLS_ENFORCE_NON_BYPASS_ROLE=true` causes `get_current_user` (`services/api/app/auth.py`) to run `SET LOCAL ROLE footnote_app` alongside `set_config('request.jwt.claim.sub', ...)`.

### 3.2 Known RLS Gap (`SET LOCAL` + Mid-Request `commit()`)

- Setting `RLS_ENFORCE_NON_BYPASS_ROLE=true` is **off by default** (`rls_enforce_non_bypass_role: bool = False`) because several API handlers call `await db.commit()` and then perform follow-up queries on the same SQLAlchemy session. In PostgreSQL, `SET LOCAL` and `set_config(..., is_local=true)` reset automatically at transaction end (`COMMIT`), which clears both `request.jwt.claim.sub` and `ROLE footnote_app` on subsequent queries in the same request unless re-applied at transaction start (`after_begin`) or refactored to single-transaction boundaries.
- **Status**: Single-transaction non-bypass RLS isolation under `footnote_app` is verified by automated test `test_footnote_app_non_bypass_rls_enforces_tenant_boundary` in `services/api/tests/test_security_hardening_m3.py`. Connecting production runtime directly as a dedicated non-owner `NOBYPASSRLS` application role with session-level claim propagation (or single-commit handlers) remains tracked as a post-M3 infrastructure hardening item.

---

## 4. SSRF Protection (`services/api/app/ssrf.py`)

Every server-side HTTP fetch passes through `safe_fetch` / `validate_outbound_url`:
- **Protocol Restriction**: Allows `http://` and `https://` only (`file://`, `ftp://`, `gopher://`, etc. rejected).
- **IP & DNS Validation**: Resolves hostnames via `socket.getaddrinfo` before connecting and rejects loopback, RFC1918 private, link-local (`169.254.0.0/16` incl. AWS/GCP/Azure metadata), multicast, reserved/unspecified ranges, and IPv4-mapped IPv6 addresses (`::ffff:*` unwrapped to IPv4 checks).
  - Non-production test convenience: `SSRF_ALLOW_LOOPBACK_NON_PROD=true` permits loopback in dev/test (e.g., local WordPress sandbox / local test HTTP fixtures), and is ignored when `ENVIRONMENT=production` (always blocked).
- **Redirect Re-validation**: Disables automatic HTTP client redirects and re-validates every `3xx` `Location` target (bounded by `max_redirects`, default `5`) before following.
- **Resource Bounds & Robots**: Enforces strict connect/read timeouts and streaming response byte caps (default `2 MiB`) and respects `robots.txt` (`check_robots_allowed`) for crawling/onboarding/audit/discovery paths.
- **Covered Call Sites**: `routes/brand.py`, `onboarding.py`, `discovery.py`, `audit.py`, `routes/publishing.py`, `services/workers/app/publisher.py`, `services/workers/app/cms_adapters.py`, `services/workers/app/wordpress_client.py`.

---

## 5. HTTP Hardening, Feeds Exposure & Secret Log Redaction

- **Security Headers & Body Limits (`services/api/app/main.py`)**:
  - Enforces `MAX_REQUEST_BODY_BYTES` (default `2,097,152` bytes / `2 MiB`) on both `Content-Length` and streamed/chunked bodies (`413 Request Entity Too Large`).
  - Attaches `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`, `Permissions-Policy: camera=(), microphone=(), geolocation=()`, `Content-Security-Policy` (`default-src 'none'; frame-ancestors 'none'` on API JSON routes; self/inline style profile with `frame-ancestors 'none'` on `/feeds/*`), and `Strict-Transport-Security: max-age=31536000; includeSubDomains` when `ENVIRONMENT=production` or HTTPS (`X-Forwarded-Proto: https`).
  - Unhandled exceptions log stack traces internally and return generic `{"detail": "Internal server error"}` (`500`).
- **CORS Allowlist**: Configured from `CORS_ORIGINS` env var (`allow_credentials=True`, explicit methods/headers allowlist).
- **Public Feeds Guard (`services/api/app/routes/edge.py`)**:
  - `GET /feeds/{client_id}/{filename}` verifies `client_id` exists AND `content_items` has a matching `status = 'published'` record before serving stored HTML (`404` otherwise, even if a draft file exists on disk).
  - `POST /api/v1/edge/search` and `POST /api/v1/edge/bot-hit` require constant-time comparison against `EDGE_SERVICE_TOKEN` via `X-Internal-Service` (fail-closed `503` if unset).
- **Secret Log Redaction (`services/api/app/logging.py`)**:
  - `structlog` processor (`redact_sensitive_processor`) recursively scrubs keys matching sensitive names (`password`, `token`, `secret`, `api_key`, `authorization`, `cookie`, `credential`, `private_key`, etc.) and regex-redacts inline `Bearer` tokens, Basic auth URLs (`postgresql://user:***@...`), OpenAI/Anthropic `sk-*`, Google `AIza*`, Perplexity `pplx-*`, xAI `xai-*`, GitHub `ghp_*`/`github_pat_*`, and PEM private key blocks.
  - Logs emit JSON lines when `ENVIRONMENT=production`.

---

## 6. Encryption Key Rotation Procedure (`services/api/app/crypto.py`)

Encrypted columns (`publish_targets.config_enc`, `integrations.tokens_enc`) support AES-256-GCM versioned ciphertexts:
- **Ciphertext formats**:
  - Legacy unversioned: `<12-byte nonce><ciphertext+tag>` (still readable during migration; flagged by `needs_reencryption()`).
  - Versioned (v2+): `b"v2:<key_id>:" + <12-byte nonce><ciphertext+tag>`.
- **Environment variables**:
  - `ENCRYPTION_KEY`: active secret (or Fernet/raw string hashed/decoded to 32-byte AES-256 key).
  - `ENCRYPTION_KEY_ID`: active key identifier (default `v1`; set e.g. `v2` on rotation).
  - `ENCRYPTION_PREVIOUS_KEYS`: comma-separated older keys for decryption fallback (`v1:oldsecret,legacysecret`).
- **Rotation steps**:
  1. Move current `ENCRYPTION_KEY` into `ENCRYPTION_PREVIOUS_KEYS` as `<old_id>:<old_key>` (e.g., `v1:<old_secret>`).
  2. Set new `ENCRYPTION_KEY` and bump `ENCRYPTION_KEY_ID=v2`.
  3. Deploy API & workers (all new writes encrypt under `v2`, existing ciphertexts decrypt transparently via fallback keyring).
  4. Preview impact (`owner`/`admin` only): `POST /api/v1/admin/maintenance/reencrypt?dry_run=true`.
  5. Execute re-encryption: `POST /api/v1/admin/maintenance/reencrypt` — re-wraps all `publish_targets.config_enc` and `integrations.tokens_enc` under the active key and returns per-table counts (never logs plaintext).
  6. Confirm `dry_run=true` reports `0` pending rows, then remove the retired key from `ENCRYPTION_PREVIOUS_KEYS`.

---

## 7. Dependency Scanning Policy (`.github/workflows/ci.yml`)

- **Python (`services/api/requirements.txt`, `services/workers/requirements.txt`)**:
  - CI runs `pip-audit -r services/api/requirements.txt -r services/workers/requirements.txt` on every push/PR to `main` and **fails the build on any known vulnerability**.
  - Milestone 3 replaced `python-jose` (and transitive `ecdsa` CVEs) with `PyJWT>=2.10,<3.0` and bumped `pytest>=9.0.3,<10.0` / `pytest-asyncio>=1.0,<2.0`.
- **Node.js (`apps/web/package.json`)**:
  - CI runs `npm audit --omit=dev --audit-level=high` on every push/PR to `main` and **fails the build on any high/critical runtime vulnerability**.
  - Milestone 3 upgraded `next` and `eslint-config-next` to `16.5.1` (0 high/critical runtime vulnerabilities).
  - Policy exception for dev-only test dependencies: `npm audit --omit=dev` intentionally excludes `devDependencies` (currently `vitest@3.2.7` pulls transitive moderate/high `tinypool` without runtime exposure in the Next.js production bundle); dev-only major upgrades (`vitest`) are tracked on regular maintenance cadences rather than blocking prod builds.
- **Secrets Scanning**: Gitleaks runs both as a local pre-commit hook and in CI (`secret-scan` job) across full commit history (`.gitleaks.toml`).

---

## 8. Automated Security & Isolation Verification

- **`services/api/tests/test_tenant_isolation_exhaustive.py`**:
  - `test_openapi_schema_has_no_uncovered_routes`: dynamically enumerates **every** FastAPI OpenAPI `(METHOD, path)` route and **fails the build** if any route is missing from `ROUTE_SPECS` or `PUBLIC_ALLOWLIST`.
  - `test_public_routes_enforce_signatures_and_service_tokens`: verifies `/api/v1/billing/webhook` signature rejection, `/api/v1/edge/search` & `/api/v1/edge/bot-hit` `X-Internal-Service` enforcement, and `dev-login` production block.
  - `test_exhaustive_cross_tenant_and_rbac_isolation`: provisions Org A (`Client A1`, `Client A2`) and Org B (`Client B1`, `Client B2`) across all 6 roles (`owner`, `admin`, `strategist`, `editor`, `client_approver`, `client_viewer`), verifying:
    - Cross-org reads/mutations (`owner_a` -> `B1`) return `403`/`404`.
    - Cross-client portal access (`viewer_a1`/`approver_a1` -> `A2`/`B1`) returns `403`/`404`.
    - Nested IDOR pairs (`Client A1` URL + `Client B1` nested ID across versions, briefs, gaps, outreach targets/messages, prompts, publish targets, memos, refresh proposals, third-party tasks) return `403`/`404` (never `200`/`201` leaks).
    - `client_viewer` is blocked (`403`) on all mutations and `/clients`; `client_approver` is scoped to approvals only.
    - Admin audit/agent-runs/spend/rebaseline/prune endpoints isolate orgs; storage artifact endpoints isolate tenants.
- **`services/api/tests/test_security_hardening_m3.py`**:
  - Unit and integration tests for SSRF IP/scheme/redirect/size/robots enforcement, versioned key rotation + `/admin/maintenance/reencrypt`, log secret redaction, `413` body limits, security headers, published-only `/feeds` serving, and `footnote_app` `NOBYPASSRLS` row isolation.

---

## 9. Remaining Known Gaps (Tracked for M4–M5)

1. **Non-bypass DB runtime role (`footnote_app`)**: Tested in isolation; default API pool still connects as owner role until multi-commit endpoints are refactored or per-transaction claim re-binding (`after_begin`) is wired.
2. **Error monitoring & alerting**: Sentry PII-scrubbed SDK wiring and cost/failure circuit breakers are deferred to Milestone 5.
3. **Auth rate limiter store**: Current rate limiting uses in-memory/process sliding state (documented in [docs/AUTH.md](AUTH.md)); Redis-backed distributed limiter recommended once horizontally scaling multiple API containers (Milestone 4).
