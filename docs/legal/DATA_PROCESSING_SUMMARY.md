> **DRAFT, needs legal review (I am not a lawyer).** Replace bracketed fields and attach executed SCCs / DPAs with each vendor before offering to enterprise customers.

# Data Processing Summary & Subprocessor List — Footnote

**Last Updated:** `[YYYY-MM-DD]`  
**Processor:** `[COMPANY_NAME]`  
**Data Protection Contact:** `[DPO_OR_PRIVACY_EMAIL]`

---

## 1. Roles & Scope

- **Customer** acts as **Data Controller** (or agency processor acting for its end-client) for workspace domains, stakeholder portal accounts, and analytics properties.
- **`[COMPANY_NAME]`** acts as **Data Processor** processing Customer data only upon documented instructions (running audits, prompt collections, content generation, and search/analytics syncs).

## 2. Technical & Organizational Measures (Summary)

- **Multi-Tenant Isolation**: Organization and website scoping (`org_members`, `client_members`, parameterized tenant filters, and `NOBYPASSRLS` migration support in `0019_rls_defense_in_depth.sql`).
- **Encryption**: TLS 1.2+ in transit; AES-256-GCM versioned encryption (`v2:<kid>:`) for stored CMS credentials and Google OAuth/Service Account secrets; scrypt password hashing.
- **Access & Audit**: RBAC (`owner`..`client_viewer`), `httpOnly`/`SameSite` cookies + CSRF validation, per-IP/account rate limits and lockouts, immutable `audit_log` events for logins, invitations, approvals, exports, and deletions.
- **Deletion & Portability**: Self-service JSON/CSV export and topological DB + storage/screenshot/feeds deletion (`DELETE /api/v1/clients/{client_id}`).

## 3. Authorized Subprocessors

*(Only AI providers configured with API keys receive prompt strings; Google APIs are used only when Customer connects GSC/GA4.)*

| Subprocessor | Purpose / Data Processed | Categories of Data | Hosting Region |
|---|---|---|---|
| **Vercel Inc.** | Web frontend hosting & CDN (`apps/web`) | HTTP metadata, UI assets | Global Edge / `[VERCEL_REGION]` |
| **Fly.io Inc.** *(or Railway)* | API, Worker, and Scheduler containers | API requests, logs (scrubbed), job payloads | `[FLY_REGION, e.g., iad]` |
| **Neon Inc.** *(or Supabase)* | Managed PostgreSQL (`pgvector`) database | Account, workspace, answers, metrics tables | `[NEON_REGION]` |
| **Upstash Inc.** | Managed Redis job queue & slot locks | Queued job IDs, rate-limit counters | `[UPSTASH_REGION]` |
| **Cloudflare Inc.** | DNS, TLS, R2 object storage, `/feeds` proxy Worker | Static feeds HTML, report artifacts, DNS/HTTP headers | Global Edge / R2 |
| **Google LLC** | Optional GSC (`webmasters.readonly`) & GA4 (`analytics.readonly`); Gemini engine API (if enabled) | Read-only search/analytics metrics; prompt queries sent to Gemini | US / Global |
| **OpenAI, LLC** | AI engine collection, LLM judge, draft/brief generation (when `OPENAI_API_KEY` set) | Prompt text, brand/brief context (no end-user passwords or Google tokens) | US |
| **Perplexity AI** | AI engine collection (when `PERPLEXITY_API_KEY` set) | Prompt text & country code | US |
| **xAI Corp.** | AI engine collection (when `XAI_API_KEY` set) | Prompt text | US |
| **Anthropic, PBC** | Optional AI engine / Claude adapter (when `ANTHROPIC_API_KEY` set) | Prompt text | US |
| **Functional Software, Inc. (Sentry)** | Optional PII-scrubbed error telemetry (when `SENTRY_DSN` set) | Scrubbed stack traces & anonymized request metadata | US / EU |
| **`[SMTP_PROVIDER]`** | Transactional auth emails (verification, password reset, invites) | Recipient email, one-time link | `[SMTP_REGION]` |
| **Stripe, Inc.** *(Future / Webhook)* | Billing subscriptions & webhook events (when enabled) | Billing customer ID & plan tier | US / Global |

## 4. Subprocessor Updates & Deletion SLA

Provider maintains an updated list at `[SUBPROCESSORS_URL]` and gives `[NOTICE_DAYS, e.g., 30]` days' advance notice before onboarding new subprocessors. Upon written termination or self-service deletion, production database/storage records are removed immediately and backup snapshots age out within `[BACKUP_RETENTION_DAYS]`.
