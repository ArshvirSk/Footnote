# Security Policy

## Reporting a Vulnerability

If you discover a security vulnerability, exposed secret, tenant isolation bug (RLS bypass), authentication flaw, or SSRF/injection issue in Footnote:

1. **Do not open a public GitHub issue.**
2. Report privately via GitHub **Security Advisories** (`https://github.com/ArshvirSk/Footnote/security/advisories/new`) or email the repository maintainer directly.
3. Include:
   - Affected file path, route, or workflow step
   - Reproduction steps or proof-of-concept request/payload
   - Expected vs. actual security boundary behavior
4. You will receive an acknowledgement within **72 hours** and a remediation timeline once reproduced.

## Supported Security Guarantees

- **Tenant isolation:** Client-scoped SQL queries + Postgres RLS policies on tenant tables.
- **Encrypted credentials:** CMS passwords and OAuth tokens are encrypted at rest via AES-256-GCM (`services/api/app/crypto.py`) and never returned in plaintext or logs.
- **Production fail-closed startup:** When `ENVIRONMENT=production`, Footnote refuses to boot if `ENCRYPTION_KEY`, `SUPABASE_JWT_SECRET`, or the database password is empty or uses a development placeholder, and `/api/v1/auth/dev-login` returns `404`.
- **Automated secret scanning:** Staged commits (`pre-commit`) and CI runs enforce `gitleaks` using `.gitleaks.toml`.
