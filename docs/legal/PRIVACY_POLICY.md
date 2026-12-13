> **DRAFT, needs legal review (I am not a lawyer).** Replace bracketed placeholders (`[COMPANY_NAME]`, `[DOMAIN]`, `[PRIVACY_EMAIL]`, `[JURISDICTION]`, etc.) and have qualified counsel review before publishing.

# Privacy Policy Template — Footnote

**Effective Date:** `[YYYY-MM-DD]`  
**Controller / Operator:** `[COMPANY_NAME]` (`[LEGAL_ADDRESS]`, `[CONTACT_EMAIL]`)

---

## 1. Overview

This Privacy Policy explains how `[COMPANY_NAME]` ("we", "us") collects, uses, stores, and deletes information when operators and client users access the Footnote application (`https://app.[DOMAIN]`) or connect websites, CMS targets, or Google Search Console / Google Analytics 4 properties.

## 2. Information We Collect

1. **Account & Authentication Data**: Email address, display name, organization and client role (`owner`, `admin`, `strategist`, `editor`, `client_approver`, `client_viewer`), salted scrypt password hashes, email verification / password reset token metadata, session refresh records, and login/invitation audit events.
2. **Website, Brand & Content Data**: Domain URLs, public crawled HTML pages (respecting `robots.txt`), operator-approved brand profiles, competitor names, tracked prompts, AI engine responses, citations, draft/published articles, and third-party CMS target metadata.
3. **Google User Data (When Connected by Customer)**:
   - **Scopes Accessed (Strictly Read-Only)**:
     - Google Search Console (`https://www.googleapis.com/auth/webmasters.readonly`): lists verified Search Console sites and retrieves daily site totals, queries, landing pages, clicks, impressions, CTR, and average position.
     - Google Analytics 4 (`https://www.googleapis.com/auth/analytics.readonly`, optional): lists accessible GA4 properties and retrieves daily traffic aggregates (`date`, `sessionSource`, `sessionMedium`, sessions, engaged sessions, key events) to compute AI referral traffic.
   - **No Write Access & Limited Use**: Footnote never modifies your Search Console properties, GA4 settings, or Google Ads/Drive/Gmail data. Footnote does **not** sell Google user data, use it for advertising, or submit Google Search Console / GA4 data to third-party AI model training.
   - **Storage & Encryption**: OAuth refresh/access tokens and optional Google Service Account credentials are encrypted at rest with versioned AES-256-GCM (`integrations.tokens_enc`) and transmitted exclusively over TLS.
   - **Revocation & Deletion**: You can disconnect an integration at any time in **Website Settings → Integrations** (`DELETE /api/v1/clients/{client_id}/integrations/{provider}`), revoke access from your Google Account Security permissions, or permanently erase all synced metrics (`gsc_daily`, `gsc_query_daily`, `ga4_daily`) and credentials via website deletion (`DELETE /api/v1/clients/{client_id}`).
4. **Operational Logs & Error Telemetry**: Structured application logs (`request_id`, HTTP method/path, `client_id` with secrets and auth headers scrubbed) and PII-scrubbed error reports (when Sentry is enabled).

## 3. How We Use Information

- Provide AI visibility tracking, site audits, content drafting/approval workflows, publishing verification, and Search Console / GA4 performance attribution inside your workspace.
- Enforce multi-tenant isolation, authentication, rate limiting, and cost safety caps.
- Maintain security audit trails (`audit_log`), uptime monitoring, and database backups.

## 4. Data Sharing & Subprocessors

We do not sell personal data. Data is processed only by vetted infrastructure and AI subprocessors listed in our [Data Processing Summary](DATA_PROCESSING_SUMMARY.md) under contractual confidentiality and security obligations.

## 5. Retention & Deletion

- Failed collection logs, historical raw engine answers, `agent_runs`, and `audit_log` records follow configurable retention schedules (`docs/OBSERVABILITY_AND_BACKUPS.md`).
- Account/website owners can export all non-secret website data as JSON or CSV (`GET /api/v1/clients/{client_id}/export`) and permanently delete a website—removing database rows, raw answers, screenshots, report artifacts, and hosted feeds files (`DELETE /api/v1/clients/{client_id}`).
- Encrypted database backups follow `[BACKUP_RETENTION_DAYS]` retention before automatic expiration.

## 6. Security

Controls include password hashing, `httpOnly`/`SameSite` cookies, CSRF protection, AES-256-GCM credential encryption, SSRF protections, TLS in transit, and tenant-scoped access controls (`docs/SECURITY_REVIEW.md`).

## 7. Your Rights & Contact

Depending on your jurisdiction (`[JURISDICTION]` / GDPR / CCPA), you may request access, correction, portability (export), or deletion of your personal data by emailing `[PRIVACY_EMAIL]`.

## 8. Google API Services User Data Policy Statement

Footnote's use and transfer of information received from Google APIs will adhere to the **Google API Services User Data Policy**, including the **Limited Use** requirements. *(Verify exact current wording required by Google prior to OAuth submission.)*
