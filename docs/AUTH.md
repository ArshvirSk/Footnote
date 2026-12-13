# Authentication, Sessions & Invitations Architecture

Footnote uses **self-hosted HS256 JWT + database-backed rotating refresh sessions** built on the `auth.users` schema (`db/migrations/0000_auth.sql` + `db/migrations/0018_auth_sessions_invites.sql`), rather than requiring an external Supabase GoTrue instance. Existing `auth.uid()` PostgreSQL RLS helpers continue to work identically.

## Session & Token Storage

- **Browser sessions use `httpOnly` cookies instead of `localStorage`**:
  - `footnote_access`: `HttpOnly`, `SameSite=Lax`, `Secure` when `ENVIRONMENT=production` (or `COOKIE_SECURE=true`), short-lived (`ACCESS_TOKEN_TTL_MINUTES=15`), `Path=/`.
  - `footnote_refresh`: `HttpOnly`, `SameSite=Lax`, `Secure` in production, opaque 256-bit token stored SHA-256 hashed in `auth_sessions`, rotated on every `/api/v1/auth/refresh`, scoped to `Path=/api/v1/auth`.
  - **Refresh reuse detection**: replaying a previously rotated refresh token immediately revokes all sessions for that user and bumps `auth.users.session_version`.
- **CSRF protection**:
  - `footnote_csrf` cookie (`HttpOnly=False`, `SameSite=Lax`) carries a random double-submit token.
  - All state-changing requests (`POST`, `PUT`, `PATCH`, `DELETE`) authenticated via cookies must present a matching `X-CSRF-Token` header and a valid allowed `Origin` (when `Origin` is sent).
  - Non-browser API callers presenting `Authorization: Bearer <jwt>` do not rely on cookies and bypass cookie CSRF checks.
- **Instant global revocation ("Log out everywhere")**:
  - `POST /api/v1/auth/logout-all` and password resets increment `auth.users.session_version` and revoke all `auth_sessions` rows, causing outstanding access JWTs (`sv` claim) and refresh cookies to fail immediately with `401`.

## Account Lifecycle & Security Controls

- **Passwords**: hashed with per-user 128-bit salts via Python stdlib `hashlib.scrypt` (`N=16384, r=8, p=1`), minimum length 8 characters.
- **Email verification & password reset**: `POST /api/v1/auth/signup`, `/verify-email`, `/resend-verification`, `/forgot-password`, and `/reset-password` use single-use SHA-256 hashed tokens in `auth_tokens` (24h verification TTL, 1h reset TTL) sent via `SMTP_*` (or captured in-memory in `DEV_MAIL_OUTBOX` when `SMTP_HOST` is unset in non-production environments).
- **Rate limiting & lockout**: Postgres-backed `auth_rate_limits` throttles auth endpoints (`429 Retry-After`); consecutive failed sign-ins increment `failed_login_attempts` and lock accounts (`423 Locked`) for `AUTH_LOCKOUT_MINUTES` after `AUTH_LOCKOUT_THRESHOLD` failures.
- **Invitations**: operators (`owner`, `admin`, and `strategist` for client roles only) issue signed, expiring, single-use links via `POST /api/v1/auth/invitations`. Accepted invitations bind the exact server-side `role` and `client_ids` via `/api/v1/auth/invitations/accept`.
- **Dev login gate**: `POST /api/v1/auth/dev-login` returns `404` whenever `ENVIRONMENT=production`, and the `/login` UI hides the local dev quick sign-in card in production.
- **Audit logging**: `audit_log` records `auth.signup`, `auth.email_verified`, `auth.login`, `auth.login_failed`, `auth.account_locked`, `auth.logout`, `auth.logout_all`, `auth.password_reset_requested`, `auth.password_reset`, `user.invited`, `user.invite_revoked`, `user.invite_accepted`, and `user.role_changed`.
