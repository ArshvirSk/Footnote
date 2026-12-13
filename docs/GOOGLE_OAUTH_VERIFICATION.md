# Google OAuth Verification Checklist & Submission Pack

> **Important:** Google Cloud OAuth verification policies, sensitive/restricted scope classifications, and demo-video requirements change periodically. **Verify current Google Cloud OAuth API Verification requirements and the Google API Services User Data Policy directly in Google Cloud Console before submitting.**

---

## 1. Testing vs. In-Production Note (7-Day Refresh Token Expiration)

- While your Google Cloud OAuth Consent Screen is in **Testing** publishing status:
  - Only explicitly listed **Test Users** (up to 100 emails) can complete the OAuth flow.
  - **Google automatically expires OAuth refresh tokens after 7 days** for external apps in Testing mode (`TESTING_MODE_EXPIRE_NOTE` in `services/api/app/google_client.py`). Footnote detects revoked/expired tokens (`GoogleReconnectRequiredError`), sets `auth_status = 'reconnect_required'`, and displays a **"Reconnect"** banner in Website Settings.
  - **Alternative for operator-managed agencies**: Service Account mode (`GOOGLE_SERVICE_ACCOUNT_JSON` / `GOOGLE_SERVICE_ACCOUNT_JSON_PATH`) does not expire after 7 days, provided the client adds the service account email as a Read-Only / Restricted user in Search Console (and optionally Viewer in GA4). Moving the OAuth app to **In production** removes the 7-day forced expiration for self-serve SaaS clients.

---

## 2. Pre-Submission Checklist

Verify every item below before clicking **Publish App / Prepare for Verification** in **Google Cloud Console → APIs & Services → OAuth consent screen**:

- [ ] **Google Cloud Project & APIs Enabled**:
  - Enable **Google Search Console API** (`searchconsole.googleapis.com`).
  - Enable **Google Analytics Admin API** (`analyticsadmin.googleapis.com`) and **Google Analytics Data API** (`analyticsdata.googleapis.com`).
- [ ] **Verified Domain Ownership**:
  - Verify your SaaS apex domain (`yourdomain.com`) in **Google Search Console** under the **same Google account / organization** that owns the OAuth project.
- [ ] **Public Homepage & Branding** (must load without login wall on the verified domain):
  - Homepage URL: `https://yourdomain.com` (or `https://app.yourdomain.com` if public landing lives there), clearly describing **Footnote** and why it integrates with Search Console / GA4.
  - App name (`Footnote`), App logo (`120x120` PNG/JPG), User support email (`support@yourdomain.com`), Developer contact email (`engineering@yourdomain.com`).
- [ ] **Public Legal URLs on Verified Domain**:
  - Privacy Policy URL: `https://yourdomain.com/privacy` — host a lawyer-reviewed version of [docs/legal/PRIVACY_POLICY.md](legal/PRIVACY_POLICY.md) explicitly listing Google scopes accessed (`webmasters.readonly`, `analytics.readonly`), read-only usage, AES-256-GCM storage, deletion controls, and Limited Use adherence.
  - Terms of Service URL: `https://yourdomain.com/terms` (from [docs/legal/TERMS_OF_SERVICE.md](legal/TERMS_OF_SERVICE.md)).
- [ ] **Authorized Domains & Redirect URI**:
  - Authorized domain: `yourdomain.com` (must match Privacy Policy, Homepage, and Redirect URI!).
  - Authorized redirect URI in **OAuth 2.0 Client ID**: `https://app.yourdomain.com/ops/websites` (matching `GOOGLE_OAUTH_REDIRECT_URI`).
- [ ] **Exact Minimal Read-Only Scopes Configured**:
  - Only request `https://www.googleapis.com/auth/webmasters.readonly` and `https://www.googleapis.com/auth/analytics.readonly` (`GOOGLE_READONLY_SCOPES` in `services/api/app/google_client.py`). Never add write/admin scopes or unused APIs.
- [ ] **App Live & Test Account Ready**:
  - Staging or production URL deployed with valid TLS; prepare one non-privileged reviewer test credential if requested (for Google reviewers to inspect the login + Settings UI).

---

## 3. Scope Justification Text (Copy/Paste Draft for Consent Screen Form)

### Scope 1: `https://www.googleapis.com/auth/webmasters.readonly`
> Footnote is an AI search visibility and SEO analytics platform. Users connect their own verified Google Search Console properties via `webmasters.readonly` so Footnote can list their accessible sites and read daily organic search metrics (total clicks, impressions, CTR, average position, and top search queries/landing pages). Footnote uses this strictly read-only data to chart search traffic trends alongside content publication dates and match tracked brand prompts to real search impressions. Footnote never modifies Search Console settings, sitemaps, or verification records.

### Scope 2: `https://www.googleapis.com/auth/analytics.readonly`
> Users optionally grant `analytics.readonly` so Footnote can list their GA4 properties and query aggregated daily traffic counts by `sessionSource` and `sessionMedium` (sessions, engaged sessions, and key events). Footnote classifies referrals from AI assistants (such as `chatgpt.com`, `perplexity.ai`, and `gemini.google.com`) to display AI-driven traffic inside the customer's Results dashboard. Footnote never alters GA4 configuration, goals, or account permissions and only stores aggregated daily source/medium totals.

*(Explain any additional rationale if Google asks why Service Account vs OAuth both exist: OAuth lets self-serve website owners grant 1-click read-only access without manually copying service-account emails into Search Console/GA4.)*

---

## 4. Demo Video Script (YouTube Unlisted, 90–120 Seconds)

Record in English at 1080p showing the **live production/staging domain URL bar** cleanly throughout:

1. **Scene 1 — App Identity & Login (0:00–0:20)**:
   - Show browser address bar at `https://app.yourdomain.com`.
   - Briefly show the public homepage + Privacy Policy link, then sign in to an operator account and open **Websites → [Example Website] → Setup**.
2. **Scene 2 — OAuth Consent Screen & Exact Scopes (0:20–0:55)**:
   - Click **Connect Google (OAuth)**.
   - **Pause clearly on Google's OAuth consent screen URL bar** so the `client_id=...` query parameter and `scope=...webmasters.readonly...analytics.readonly` are legible.
   - Show the consent checkboxes/permissions naming Footnote and read-only Search Console + Analytics access, then click **Continue / Allow**.
3. **Scene 3 — Property Selection & Sync (0:55–1:25)**:
   - Back inside Footnote, pick the verified Search Console property (`sc-domain:...`) and optional GA4 property ID from the dropdowns (`integrations.account_ref`).
   - Click **Sync now**, show the **Action Preview** (date window + API call estimate), execute sync, and show the **Receipt** (`rows synced`, `is_synthetic=false`).
4. **Scene 4 — Where Data Appears & Disconnect (1:25–1:50)**:
   - Navigate to `/ops/results` to display the real Search Console clicks/impressions chart and AI referral breakdown.
   - Return to Website Settings and click **Disconnect** (`DELETE .../integrations/{provider}`) to demonstrate user-initiated revocation.

---

## 5. Final Verification Reminder

Before submitting in Google Cloud Console:
1. Confirm your production domain's SSL cert, homepage, and Privacy Policy return `HTTP 200` to anonymous visitors (no auth redirect!).
2. Double-check Google's latest **OAuth App Verification Help Center** requirements (particularly whether `analytics.readonly` / `webmasters.readonly` currently trigger sensitive-scope review, CASA requirements, or updated Limited Use wording).
