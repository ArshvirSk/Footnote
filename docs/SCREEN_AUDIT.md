# Footnote — Full Screen & Button Audit (Post-M1–M4 UX & Action-Semantics Rework)

Audit of Footnote's flattened operator IA (**7 top-level navigation items** + detail workspaces) and Client Portal (**4 routes**), updated after completion of Milestones 1–4.

## Executive Summary

| Area | Routes | Action Proof & Preview Coverage |
| --- | --- | --- |
| Public & Auth (`/`, `/login`, `/methodology`) | 3 | Navigation links, JWT dev-login form (`POST /api/v1/auth/dev-login`), interactive metric sliders, methodology formulas (`?` linked across all workspace headers). |
| Ops Today & Flat 7-Item IA (`/ops`, `/ops/visibility`, `/ops/fix`, `/ops/content`, `/ops/results`, `/ops/websites`, `/ops/settings`) | 7 | **All consequential actions reworked to `ActionButton` / `ActionPreview` / `ActionReceipt` + `ActivityDrawer`.** Eliminated nested hub tabs (`OpsWorkflowNav` and old duplicate `/ops/clients`, `/ops/tracking`, `/ops/gaps`, `/ops/site-audit`, `/ops/prompts`, `/ops/pipeline`, `/ops/off-site`, `/ops/analytics`, `/ops/memos`, `/ops/admin`), all `window.alert`/`confirm` dialogs (`0` remaining), and added global `Cmd/Ctrl+K` `CommandPalette`. |
| Detail Workspaces (`/ops/websites/[id]`, `/ops/prompts/[id]`, `/ops/content/[id]`) | 3 | Guided 7-step setup stepper with single `"Set up this website"` preview (`Include simulated data` checkbox), single-prompt collection preview/receipt, persisted claim `Verify Claim` (`DO`) & `Waive (reason)` (`MARK`) blocking signoff until cleared, plus `Save Revision` / `Review Signoff Gate` / `Publish` previews & receipts. |
| Client Portal (`/portal`, `/portal/approvals`, `/portal/content`, `/portal/settings`) | 4 | Zero `alert()`/`confirm()`. Approvals and Dossier Export show `<ActionReceipt>` (`You approved ...`), and `/portal/settings` Bearer API Key is masked by default (`••••••••`) with `Reveal`/`Hide` toggle and real `navigator.clipboard.writeText` + fallback (`Copied` only on success, `role="alert"` on blocked clipboard). |

### Audit Defects Resolved in Milestones 1–4

1. **RESOLVED (`/portal/settings` Copy Key & Secret Exposure):** `copyKey` now calls `navigator.clipboard.writeText` with `<textarea>`/`document.execCommand("copy")` fallback, renders `"Copied"` only on verified clipboard write success, shows an error alert if blocked, and masks the Bearer key (`••••••••`) by default behind a `Reveal`/`Hide` toggle.
2. **RESOLVED (`/ops/content/[id]` Claim Verification & Gate):** Added `POST /api/v1/clients/{cid}/content/items/{iid}/versions/{vid}/claims/{idx}/verify` (`decision: "verify" | "waive"`, mandatory >= 5-char `note`) storing `verified_by`, `verified_at`, and `verification_note` on `content_versions.claims`. `action_approval(action="approve")` enforces all claims are verified or waived (HTTP 409 otherwise) and surfaces the blocker cleanly in the Signoff Gate modal; `Save Revision`, `Signoff`, and `Publish` use `ActionPreview` + `ActionReceipt`.
3. **RESOLVED (`/ops/settings#caps` Client Safety Caps):** Added `GET /api/v1/admin/billing-limits`, `GET /api/v1/admin/clients/{cid}/billing-limits`, and `PATCH ...?dry_run=true`; the `#caps` table and Edit Caps modal read and persist real saved `billing_limits` (`Saved` vs `Default` badge) and return before/after values in `ActionReceipt`.
4. **RESOLVED (`/ops/content#pipeline` Kanban Publish Defect):** Replaced direct status-flip `PATCH` with real `POST /api/v1/clients/{cid}/content-items/{iid}/publish` (`ActionPreview` + `ActionReceipt`).
5. **RESOLVED (`Fix` Honesty & Automatic Won-Gap Proof):** Unified 5-source Issues queue (`/ops/fix`) separates `DO` (`Fix now`), `DRAFT` (`Generate fix for client developer` + Copy + Download dev brief, never labelled `Fix now`), and `MARK` (`Mark as in progress / ignored` with mandatory reason), with single-issue `Verify this fix` (`audit_rule_on_target` / collection check) and automatic won-gap detection backed by citation evidence runs.
6. **RESOLVED (Search Sync Receipt & Portal Receipts):** `POST /analytics/search/sync-now` returns exact `date_from`–`date_to`, `gsc_rows_synced`, `ga4_rows_synced`, `total_rows_synced`, and `is_synthetic`; GSC/GA4 remain clearly labelled synthetic/unconnected. Remaining form/CRUD panels (`BrandProfileForm`, `BrandMemoryPanel`, `CompetitorsPanel`, `PersonasPanel`, `PromptsSection`, `MemosSection`, `OffSiteSection`, `/ops/websites`) emit explicit `<ActionReceipt>` proof.

---

## Reworked Route Inventory (17 App Routes + Portal)

1. `/` — Landing Page (`apps/web/src/app/page.tsx`) + `<LandingPreview />`
2. `/login` — Dev JWT Sign In (`apps/web/src/app/login/page.tsx`)
3. `/methodology` — Measurement Formulas & Simulator (`apps/web/src/app/methodology/page.tsx`)
4. `/ops` — Today Next-Best-Action Home (`apps/web/src/app/(ops)/ops/page.tsx`)
5. `/ops/visibility` — Unified Prompts, Runs, Citations, Competitors & Gaps (`apps/web/src/app/(ops)/ops/visibility/page.tsx`)
6. `/ops/fix` — Unified Prioritised Issues Queue (`apps/web/src/app/(ops)/ops/fix/page.tsx`)
7. `/ops/content` — Unified Pipeline, Drafts, Approvals & Off-Site Outreach (`apps/web/src/app/(ops)/ops/content/page.tsx`)
8. `/ops/results` — Unified Search/AI Analytics, Won-Gap Proof & Memos (`apps/web/src/app/(ops)/ops/results/page.tsx`)
9. `/ops/websites` — Websites Registry (`apps/web/src/app/(ops)/ops/websites/page.tsx`)
10. `/ops/websites/[id]` — Guided 7-Step Website Setup Stepper (`apps/web/src/app/(ops)/ops/websites/[id]/page.tsx`) + Brand Profile/Memory, Competitors, Personas & Publish Targets panels
11. `/ops/prompts/[id]` — Prompt Inspection & Run Diff (`apps/web/src/app/(ops)/ops/prompts/[id]/page.tsx`)
12. `/ops/content/[id]` — Content Item Workspace, Claim Verification & Publish (`apps/web/src/app/(ops)/ops/content/[id]/page.tsx`)
13. `/ops/settings` — Team, Audit Log, Spend, Safety Caps, Engines & Maintenance (`apps/web/src/app/(ops)/ops/settings/page.tsx`)
14. `/portal` — Client Overview & Dossier Export (`apps/web/src/app/(portal)/portal/page.tsx`)
15. `/portal/approvals` — Client Content Approvals (`apps/web/src/app/(portal)/portal/approvals/page.tsx`)
16. `/portal/content` — Shipped Content (`apps/web/src/app/(portal)/portal/content/page.tsx`)
17. `/portal/settings` — Client Brand Settings & Masked Edge API Key (`apps/web/src/app/(portal)/portal/settings/page.tsx`)
