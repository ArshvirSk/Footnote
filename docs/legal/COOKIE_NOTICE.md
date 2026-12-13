> **DRAFT, needs legal review (I am not a lawyer).**

# Cookie Notice Template — Footnote

**Effective Date:** `[YYYY-MM-DD]`

## 1. Strictly Necessary Cookies

Footnote uses only **strictly necessary**, first-party functional cookies required to keep authenticated users logged in and protected against Cross-Site Request Forgery (CSRF):

| Cookie Name | Purpose | Attributes | Typical Duration |
|---|---|---|---|
| `footnote_access` | Short-lived signed session token (JWT) authenticating API requests | `HttpOnly`, `Secure` (production/HTTPS), `SameSite=Lax` | 15 minutes (`ACCESS_TOKEN_TTL_MINUTES`) |
| `footnote_refresh` | Rotating refresh token used to renew expired sessions and support logout-everywhere | `HttpOnly`, `Secure` (production/HTTPS), `SameSite=Lax`, scoped to `/api/v1/auth` | 14 days (`REFRESH_TOKEN_TTL_DAYS`) |
| `footnote_csrf` | Double-submit CSRF token validated on state-changing cookie-authenticated requests | `SameSite=Lax`, `Secure` (production/HTTPS) | Matches refresh session |

## 2. Analytics & Advertising Cookies

By default, Footnote sets **no third-party advertising, retargeting, or cross-site tracking cookies**. Customer-connected Google Analytics 4 properties only pull aggregated server-side metrics via API and do not inject GA tracking scripts into the Footnote application.

## 3. Local Browser Cache

Footnote may store non-sensitive UI state (such as selected website ID or per-client cached preview history) in browser `localStorage` for convenience. Logging out clears active authentication cookies.

## 4. Questions

Contact `[PRIVACY_EMAIL]` regarding cookie usage.
