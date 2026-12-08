# Footnote — Exhaustive Action Catalog (`apps/web`)

Every interactive button, form submission, and mutating/actionable link in `apps/web` audited against its actual API handler and database effects.

## Legend & Classification Rules
- **Kind**:
  - **DO**: System performs a real state mutation, external API/LLM run, or external publish/dispatch.
  - **DRAFT**: System generates/exports content or a technical artifact that a human or client developer must apply elsewhere.
  - **MARK**: System only changes a workflow/triage status label or boolean flag (never call these "Fix").
  - **NAV**: Navigation, modal open/close, filter/tab toggle, or pure client-side read/copy helper.
- **Flags**:
  - **[FLAG: MARK-AS-FIX]** — A `MARK` or navigation control whose label or context suggests fixing/winning/publishing rather than a label change.
  - **[FLAG: UNCLEAR-LABEL]** — Button label does not clearly state verb + object, scope/cost, or actual effect.
  - **[FLAG: DEFECT]** — Behavior in UI does not match user expectation / fails silently / sends mismatched payload / fakes clipboard.

---

## Global Shells, Navigation & Public Routes

| page | button label | API call | tables/rows changed | external side effects (LLM/API cost, publishing, emails) | kind (DO/DRAFT/MARK/NAV) | reversible? | currently has preview? receipt? |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `/` (`apps/web/src/app/page.tsx`) | `Sign in`, `Open Console`, `Launch Workspace`, `View Measurement Formulas`, `Workflow`, `Capabilities`, `Security`, `Open Agency Ops Console`, `Client Approval Portal`, `Methodology`, `Ops Console`, `Client Portal` | None | None | None | NAV | Yes | No / No |
| `/` (`LandingPreview.tsx`) | Stage tabs (`1. Track`, `2. Diagnose`, `3. Optimize`, `4. Edge Serve`, `5. Prove`) | None (React state) | None | None | NAV | Yes | No / No |
| `/login` | `Continue to workspace` (form submit) | `POST /api/v1/auth/dev-login`, `GET /api/v1/auth/me` | Reads `auth.users`, `org_members`, `client_members`; sets `localStorage.footnote_token` | None | DO (Auth) | Yes (`Sign out`) | No / No (redirects; inline error only) |
| `/login` | `Use operator@footnote.dev` | None (sets email input) | None | None | NAV | Yes | No / No |
| `/login` | `Back to overview`, `Measurement methodology` | None | None | None | NAV | Yes | No / No |
| `/methodology` | 4 Metric Simulator sliders, `Ops Console`, `Sign In`, `Home`, `Client Portal` | None | None | None | NAV | Yes | No / No |
| `(ops)/OpsHeader` | Website `<select>` switcher | Dispatches `CLIENT_CHANGED_EVENT` (triggers active page reads) | Sets `localStorage.footnote_client_id` | None | NAV | Yes | No / No |
| `(ops)/OpsHeader` | `Sign out` | None | Clears `localStorage.footnote_token` | None | DO (Auth) | Yes (`/login`) | No / No |
| `(ops)/OpsHeader` | Mobile menu open (`Menu`), `Close navigation menu`, overlay close | None | None | None | NAV | Yes | No / No |
| `(ops)/OpsSidebar` | Workflow & Workspace links (`/ops`, `/ops/prompts`, `/ops/gaps`, `/ops/site-audit`, `/ops/memos`, `/ops/websites`, `/ops/admin`, `/portal`, `/methodology`) | None | None | None | NAV | Yes | No / No (**[FLAG: UNCLEAR-LABEL]** `/portal` should be `Preview as client`) |
| `(ops)/ModelDriftBanner` | `Calibrate & Re-baseline ->` | None (navigates `/ops/admin`) | None | None | NAV | Yes | No / No |
| `(ops)/ModelDriftBanner` | Dismiss (`X`) | None (React state) | None | None | NAV | Yes (refresh) | No / No |
| `(portal)/PortalHeader` | Client dropdown toggle + client switch buttons | None (sets `localStorage.footnote_client_id`, `window.location.reload()`) | None | None | NAV | Yes | No / No |
| `(portal)/PortalHeader` | `Exit to Ops Console ->` | None | None | None | NAV | Yes | No / No |
| `(portal)/PortalHeader` | `Sign out` | None | Clears `localStorage.footnote_token` | None | DO (Auth) | Yes | No / No |
| `(portal)/PortalNav` | `Overview`, `Approvals`, `Shipped Content`, `Settings` | None | None | None | NAV | Yes | No / No |

---

## Agency Ops Console — Overview, Websites & Setup

| page | button label | API call | tables/rows changed | external side effects (LLM/API cost, publishing, emails) | kind (DO/DRAFT/MARK/NAV) | reversible? | currently has preview? receipt? |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `/ops` | `Finish Setup (x/7)` / `Collect Answers` / `Website Settings` / `Go to Prompts` / `How formulas work ->` / Attention queue rows / `Connected ->` | None | None | None | NAV | Yes | No / No |
| `/ops` (`SetupChecklist`) | `Fix ->` (per incomplete checklist item) | None (navigates to `/ops/websites/{id}#section` or `/ops/prompts` or `/ops/site-audit`) | None | None | NAV | Yes | No / No (**[FLAG: MARK-AS-FIX]** & **[FLAG: UNCLEAR-LABEL]** says `Fix ->` when it only navigates to setup/prompts/audit) |
| `/ops` | `Export Dossier` | `POST /api/v1/reports/{client_id}/generate` + `GET /api/v1/reports/{id}/export?format=html` | Inserts `executive_reports` (+1), `audit_log` (+1) | Opens new browser tab with HTML export | DO | Soft (record kept) | **No / Yes** (`ActionReceipt`; **[FLAG: UNCLEAR-LABEL]** creates & persists report + opens export) |
| `/ops` | `Seed Demo GSC` | `POST /api/v1/clients/{client_id}/integrations/connect-demo` | Upserts `integrations`, `gsc_daily`, `gsc_query_daily`, `ga4_daily` (synthetic demo rows) | None | DO | Overwritten on sync | **No / No** (silent reload; **[FLAG: UNCLEAR-LABEL]** also seeds synthetic GA4 + search queries) |
| `/ops/websites` | `Show demo data` checkbox | `GET /api/v1/clients?include_demo=...` | None | None | NAV (filter) | Yes | No / No |
| `/ops/websites` | `Add website` (toolbar) / `Cancel` | None (toggles form) | None | None | NAV | Yes | No / No |
| `/ops/websites` | `Create & Auto-Calibrate` (form submit with `autoSetup=true`) | `POST /api/v1/clients` + `POST /api/v1/clients/{id}/onboarding/auto-calibrate` | Inserts `clients`, `brand_profiles`, `brand_memory_chunks`, `personas`, `prompts`, `audits`, `audit_findings`, `site_pages`, optional mock `collection_batches`/`answers`/`agent_runs` | Live HTTP crawl of homepage + site pages; PageSpeed API; optional LLM/embedding cost if live | DO | Partial (prompts/items editable) | **No / Yes** (`sessionStorage` handoff to `/ops/websites/[id]`) |
| `/ops/websites` | `Add website` (form submit with `autoSetup=false`) | `POST /api/v1/clients` | Inserts `clients` (+1) | None | DO | No UI delete | **No / No** (silent reload) |
| `/ops/websites` | `Audit now` | `POST /api/v1/clients/{id}/audits` | Inserts `audits`, `audit_findings`, upserts `site_pages` | Live HTTP crawls + Google PageSpeed Insights API call | DO | New audit appended | **No / Yes** (`sessionStorage` handoff to `/ops/site-audit`; **[FLAG: UNCLEAR-LABEL]** doesn't say redirects) |
| `/ops/websites` | Row click / `Open` | None | Selects active website in `localStorage`, opens `/ops/websites/{id}` | None | NAV | Yes | No / No |
| `/ops/websites/[id]` | `All websites`, `Open live site`, `Open site audit ->` | None | None | None | NAV | Yes | No / No |
| `/ops/websites/[id]` | `Auto-Calibrate (25 Prompts + Audit)` | `POST /api/v1/clients/{id}/onboarding/auto-calibrate` (`run_mock_baseline: false`) | Upserts/inserts `brand_profiles`, `brand_memory_chunks`, `personas`, `prompts`, `audits`, `audit_findings`, `site_pages` | Live HTTP homepage & site crawl + PageSpeed API | DO | Partial | **No / Yes** (`ActionReceipt` with itemized steps) |
| `/ops/websites/[id]` | `Quick Setup + Simulate` | `POST /api/v1/clients/{id}/onboarding/auto-calibrate` (`run_mock_baseline: true`) | Same as above + simulated `collection_batches`, `answers`, `daily_metrics` | Live crawl/audit + synthetic mock baseline runs | DO | Partial | **No / Yes** (**[FLAG: UNCLEAR-LABEL]** duplicates Auto-Calibrate button rather than one option) |
| `/ops/websites/[id]` | Tab buttons (`Setup`, `Brand Identity & Memory`, `Competitors & Personas`, `Publishing Targets`) | None | None | None | NAV | Yes | No / No (nested tabs to remove) |
| `/ops/websites/[id]` (`BrandProfileForm`) | `Add product`, `Add proof point`, `Remove product`, `Remove proof point` | None (local form rows until `Save`) | None | None | NAV (form) | Yes | No / No |
| `/ops/websites/[id]` (`BrandProfileForm`) | `Save brand profile` | `PUT /api/v1/clients/{id}/brand-profile` | Upserts `brand_profiles`, replaces `brand_aliases` | None | DO | Yes | **No / No** (3s temporary `"Saved"` text only) |
| `/ops/websites/[id]` (`BrandMemoryPanel`) | `From URL` / `Paste document` toggle | None | None | None | NAV | Yes | No / No |
| `/ops/websites/[id]` (`BrandMemoryPanel`) | `Ingest into brand memory` | `POST /api/v1/clients/{id}/brand-memory/ingest` | Deletes matching `brand_memory_chunks`, inserts chunks + `agent_runs` | HTTP fetch (if URL) + OpenAI embedding API cost | DO | Yes (can delete chunks) | **No / No** (inline green text only) |
| `/ops/websites/[id]` (`BrandMemoryPanel`) | `Delete chunk` (`Trash2`) | `DELETE /api/v1/clients/{id}/brand-memory/{chunkId}` | Deletes 1 `brand_memory_chunks` row | None | DO | **No** | **No / No** (silent) |
| `/ops/websites/[id]` (`CompetitorsPanel`) | `Add`, `Edit -> Save`, `Delete` (`Trash2`) | `POST` / `PATCH` / `DELETE /api/v1/clients/{id}/competitors` | Inserts / updates / deletes `competitors` row | None | DO | Create/Edit: Yes; Delete: **No** | **No / No** (all silent) |
| `/ops/websites/[id]` (`PersonasPanel`) | `Add`, `Edit -> Save`, `Delete` (`Trash2`) | `POST` / `PATCH` / `DELETE /api/v1/clients/{id}/personas` | Inserts / updates / deletes `personas` row | None | DO | Create/Edit: Yes; Delete: **No** | **No / No** (all silent) |
| `/ops/websites/[id]` (`PublishTargetsPanel`) | `Add Target` -> `Save Target` | `POST /api/v1/clients/{id}/publish-targets` | Inserts `publish_targets` (+ optional `feeds_sites`), encrypts credentials AES-256-GCM | None | DO | Yes | **No / No** (silent) |
| `/ops/websites/[id]` (`PublishTargetsPanel`) | `Test Connection` | `POST /api/v1/clients/{id}/publish-targets/{tid}/test` | Updates `publish_targets.last_tested_at`, `last_test_status`, `last_test_error` | Outbound HTTP request to WP / Webhook / Feeds endpoint | DO | Yes | **No / No** (inline box, no `ActionReceipt`) |
| `/ops/websites/[id]` (`PublishTargetsPanel`) | `Delete target` (`Trash2`) | `DELETE /api/v1/clients/{id}/publish-targets/{tid}` | Deletes `publish_targets` row | None | DO | **No** | **No / No** (uses `window.confirm` & `window.alert`) |

---

## Agency Ops Console — AI Tracking & Analytics

| page | button label | API call | tables/rows changed | external side effects (LLM/API cost, publishing, emails) | kind (DO/DRAFT/MARK/NAV) | reversible? | currently has preview? receipt? |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `/ops/prompts` | `HubTabBar` links, Prompt text link, `New Prompt` / `Import CSV` / `Cancel` toggles, Engine selector pills | None | None | None | NAV | Yes | No / No |
| `/ops/prompts` | `Simulate Demo Run` | `POST /api/v1/clients/{id}/collection/run` (`{ mock: true }`) | Inserts `collection_batches`, `answers` (up to active prompts × engines × k=3) | Background worker execution (`mock=true`, $0 LLM cost) | DO | No (runs stored) | **No / Yes** (`ActionReceipt` + auto-refresh) |
| `/ops/prompts` | `Run live now` | `POST /api/v1/clients/{id}/collection/run` (`{ mock: false }`) | Inserts `collection_batches`, `answers` (active prompts × engines × k=3) | **Live LLM & web search API cost** across configured engines | DO | No | **No / Yes** (**[FLAG: UNCLEAR-LABEL]** does not state prompt/engine/run count or cost) |
| `/ops/prompts` | Row `Play` ("Collect this prompt now") | `POST /api/v1/clients/{id}/collection/run` (`{ prompt_id, mock: false }`) | Inserts `collection_batches`, `answers` for 1 prompt | **Live LLM API cost** for 1 prompt × engines × k=3 | DO | No | **No / Yes** (**[FLAG: UNCLEAR-LABEL]** icon-only button hides engine/cost scope) |
| `/ops/prompts` | `Import CSV` -> `Import Rows` | `POST /api/v1/clients/{id}/prompts/import-csv` | Inserts `prompts` rows | None | DO | Soft (can retire) | **No / Yes** |
| `/ops/prompts` | `Export CSV` | `GET /api/v1/clients/{id}/prompts/export-csv` | None (read-only) | Downloads `footnote-prompts.csv` | NAV (Export) | Yes | **No / Yes** |
| `/ops/prompts` | `Create prompt` | `POST /api/v1/clients/{id}/prompts` | Inserts 1 `prompts` row | None | DO | Yes (retire) | **No / No** (silent) |
| `/ops/prompts` | Row `Pencil` -> `Save` | `PATCH /api/v1/clients/{id}/prompts/{pid}` | Updates `prompts.text` | None | DO | Yes | **No / No** (silent) |
| `/ops/prompts` | Row `RotateCcw` (`Retire` / `Reactivate`) | `PATCH /api/v1/clients/{id}/prompts/{pid}` | Updates `prompts.is_active`, `retired_at` | None | MARK | Yes | **No / No** (silent) |
| `/ops/prompts` (`ResearchPanel`) | `Find candidates` | `POST /api/v1/clients/{id}/research/generate` (`{ limit: 20 }`) | Inserts `prompt_candidates` + `agent_runs` | **Live LLM API call/cost** if OpenAI/Gemini key configured (else template) | DRAFT | Yes (can reject) | **No / No** (1-line notice only) |
| `/ops/prompts` (`ResearchPanel`) | Candidate `Check` (Track as-is) / `Save & track` | `POST /api/v1/clients/{id}/research/candidates/{cid}/accept` | Inserts `prompts`, updates `prompt_candidates.status='accepted'` | None | DO | Yes (retire prompt) | **No / No** (1-line notice only) |
| `/ops/prompts` (`ResearchPanel`) | Candidate `X` (Reject) | `POST /api/v1/clients/{id}/research/candidates/{cid}/reject` | Updates `prompt_candidates.status='rejected'` | None | MARK | No UI unreject | **No / No** (silent) |
| `/ops/prompts/[id]` | `Simulate Demo` | `POST /api/v1/clients/{id}/collection/run` (`{ prompt_id, mock: true }`) | Inserts `collection_batches`, `answers` | Mock background runs ($0) | DO | No | **No / Yes** |
| `/ops/prompts/[id]` | `Run now` | `POST /api/v1/clients/{id}/collection/run` (`{ prompt_id, mock: false }`) | Inserts `collection_batches`, `answers` | **Live LLM API cost** for prompt engines | DO | No | **No / Yes** (**[FLAG: UNCLEAR-LABEL]** missing engine & k=3 run count) |
| `/ops/prompts/[id]` | `Edit` -> `Save` | `PATCH /api/v1/clients/{id}/prompts/{pid}` | Updates `prompts.text` | None | DO | Yes | **No / No** (silent) |
| `/ops/prompts/[id]` | `Retire` / `Reactivate` (`RotateCcw`) | `PATCH /api/v1/clients/{id}/prompts/{pid}` | Updates `prompts.is_active`, `retired_at` | None | MARK | Yes | **No / No** (silent) |
| `/ops/prompts/[id]` | `Refresh`, `7d`/`14d`/`30d`, `Compare Runs`, AnswerCard toggles | `GET .../answers` | None | None | NAV | Yes | No / No |
| `/ops/tracking` | `7d`/`14d`/`30d`, Competitor intelligence accordions | `GET .../metrics/daily`, `/citations/domains`, `/competitors/...` | None | None | NAV | Yes | No / No |
| `/ops/analytics` | `Refresh`, Time range `<select>`, `View items` (`/ops/pipeline`) | `GET /analytics/*`, `/analytics/search/*` | None | None | NAV | Yes | No / No |
| `/ops/analytics` | `Sync Search Data` | `POST /api/v1/clients/{id}/analytics/search/sync-now?days=14` | Upserts `gsc_daily`, `gsc_query_daily`, `ga4_daily`, `integrations` | Calls Google GSC/GA4 APIs if OAuth connected, else seeds/refreshes synthetic demo data | DO | Overwritten on next sync | **No / No** (1-line notice hides synced counts & synthetic vs live status; **[FLAG: UNCLEAR-LABEL]**) |

---

## Agency Ops Console — Gaps, Content, Off-Site, Site Audit, Memos & Admin

| page | button label | API call | tables/rows changed | external side effects (LLM/API cost, publishing, emails) | kind (DO/DRAFT/MARK/NAV) | reversible? | currently has preview? receipt? |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `/ops/gaps` | Filter pills (`All`/`Open`/`In progress`/`Won`/`Dismissed`), `Evidence` accordion | `GET /api/v1/clients/{id}/gaps/{gid}` | None | None | NAV | Yes | No / No |
| `/ops/gaps` | `Start` | `PATCH /api/v1/clients/{id}/gaps/{gid}` (`{ status: "in_progress" }`) | Updates `gaps.status` | None | MARK | Yes | **No / No** (silent; **[FLAG: UNCLEAR-LABEL]** `"Start"` implies creating a brief/task) |
| `/ops/gaps` | `Mark won` (`Check`) | `PATCH /api/v1/clients/{id}/gaps/{gid}` (`{ status: "won" }`) | Updates `gaps.status`, `closed_at` | None | MARK | Yes | **No / No** (silent; **[FLAG: MARK-AS-FIX]** closes gap without verification runs or reason) |
| `/ops/gaps` | `Dismiss` (`X`) | `PATCH /api/v1/clients/{id}/gaps/{gid}` (`{ status: "dismissed" }`) | Updates `gaps.status` | None | MARK | Yes | **No / No** (silent disappearance, no reason captured) |
| `/ops/gaps` | `Reopen` (`RotateCcw`) | `PATCH /api/v1/clients/{id}/gaps/{gid}` (`{ status: "open" }`) | Updates `gaps.status` | None | MARK | Yes | **No / No** (silent) |
| `/ops/pipeline` | `Scan Decay` | `POST /api/v1/clients/{id}/refresh/scan` | Inserts `refresh_proposals`, `approvals` for decaying items | None (reads metrics) | DO | Yes | **No / Yes** |
| `/ops/pipeline` | `Refresh Proposals (N)` modal -> `Approve Diff & Republish` / `Reject` | `POST /api/v1/clients/{id}/refresh/proposals/{pid}/decide` | Updates `refresh_proposals`, `approvals`, (`approve` triggers republish helper) | May republish content on approve | DO / MARK | Partial | **No / Yes** (**[FLAG: DEFECT]** `api.ts` sends `{ decision, notes }` while `refresh.py` validates `body.action`) |
| `/ops/pipeline` | Card `Generate Brief` | `POST /api/v1/clients/{id}/content/briefs/generate` | Inserts `content_briefs`, `content_brief_prompts`, `approvals`, `agent_runs` | **Live LLM API call/cost** | DRAFT (writes DB brief) | Yes | **No / Yes** |
| `/ops/pipeline` | Card `Generate Draft` | `POST /api/v1/clients/{id}/content/drafts/generate` | Inserts `content_items`, `content_versions`, `content_prompt_map`, `approvals`, `agent_runs` | **3-pass LLM API cost** (Strategist -> Writer -> Editor) | DRAFT (writes DB draft) | Yes | **No / Yes** |
| `/ops/pipeline` | Card `Approve Gate` / `Reject` / Brief signoff icons | `POST /api/v1/clients/{id}/content/approvals/{aid}/action` | Updates `approvals.status`, `content_items.status` or `content_briefs.status` | None | DO (Gate) | Partial (new version resets) | **No / Yes** |
| `/ops/pipeline` | Card `Publish Now` | `PATCH /api/v1/clients/{id}/content/items/{iid}` (`{ status: "published" }`) | Updates `content_items.status`, `published_at` ONLY | **Does NOT push to CMS or create `publications`!** | MARK | Yes | **No / Yes** (**[FLAG: DEFECT]** & **[FLAG: MARK-AS-FIX]** calls `PATCH` status-flip rather than `POST /publish`) |
| `/ops/pipeline` | `New Brief` -> `Create Brief` | `POST /api/v1/clients/{id}/content/briefs` | Inserts `content_briefs`, `approvals` | None | DO | Yes | **No / Yes** |
| `/ops/pipeline` | `Refresh`, `Open Workspace ->`, `View live URL` | None / `GET /content/pipeline` | None | None | NAV | Yes | No / No |
| `/ops/content/[id]` | Tabs (`Draft Editor`, `Claims`, `Version Diff`, `Grounding Brief`, `Publications`), `Edit`/`Split`/`Preview`, `Generate Diff`, `/ops/pipeline` back link, `View Live URL` | `GET .../diff` | None | None | NAV | Yes | No / No |
| `/ops/content/[id]` | `Save Revision (New Version)` | `POST /api/v1/clients/{id}/content/items/{iid}/versions` | Inserts `content_versions`, updates `content_items.current_version_id` & `status`, inserts `approvals` | None | DO | Prior versions kept | **No / No** (1-line notice) |
| `/ops/content/[id]` | `Signoff Gate` -> Modal (`Approve` / `Revisions` / `Reject`) -> `Confirm Decision` | `POST /api/v1/clients/{id}/content/approvals/{aid}/action` | Updates `approvals`, `content_items.status` | None | DO (Gate) | Partial | **No / No** (1-line notice) |
| `/ops/content/[id]` | `Publish Content` -> Modal -> `Execute Publication` | `POST /api/v1/clients/{id}/content-items/{iid}/publish` | Inserts `publications`, updates `content_items.status='published'`, `published_url` | **External CMS publish** (WordPress POST / Webhook POST / Feeds HTML+JSON-LD) + live URL verify | DO | External post live | **No / No** (1-line notice) |
| `/ops/content/[id]` | `Verify` (per extracted claim card) | **None** | **None (local React state notice only)** | None | MARK | Yes | **No / No** (**[FLAG: DEFECT]** fake UI verification; not persisted or enforced at approval gate) |
| `/ops/off-site` | `Third-Party Board` / `Digital PR Outreach` tabs, filters, `View Draft`, `View Target`, `Copy Draft`, `Copy` | None / `GET` | None | None | NAV | Yes | No / No |
| `/ops/off-site` | `Add Thread Task` -> `Create Task` | `POST /api/v1/clients/{id}/third-party/tasks` | Inserts `third_party_tasks` | None | DO | Yes (can delete) | **No / Yes** |
| `/ops/off-site` | `AI Draft` / `Re-Draft` / `Regenerate Draft` | `POST /api/v1/clients/{id}/third-party/tasks/{tid}/draft` | Updates `third_party_tasks.draft`, `status`, inserts `agent_runs` | **LLM API cost** (human must copy & post externally) | DRAFT | Yes | **No / Yes** |
| `/ops/off-site` | `Confirm Live Post` | `PATCH /api/v1/clients/{id}/third-party/tasks/{tid}` | Updates `third_party_tasks.status='posted'`, `posted_url` | None | MARK | Yes | **No / Yes** |
| `/ops/off-site` | `Delete task` (`Trash2`) | `DELETE /api/v1/clients/{id}/third-party/tasks/{tid}` | Deletes `third_party_tasks` row | None | DO | **No** | **No / No** (uses `window.confirm`, silent reload) |
| `/ops/off-site` | `Discover Citation Targets` | `POST /api/v1/clients/{id}/outreach/discover` | Inserts `outreach_targets` | None (mines existing `answer_citations`) | DO | Yes | **No / Yes** |
| `/ops/off-site` | `Draft Pitch` / `Generate Pitch Draft` | `POST /api/v1/clients/{id}/outreach/targets/{tid}/draft-pitch` | Inserts `outreach_messages`, `approvals`, `agent_runs` | **LLM API cost** | DRAFT | Yes | **No / Yes** |
| `/ops/off-site` | `Dispatch Pitch` | `POST /api/v1/clients/{id}/outreach/messages/{mid}/dispatch` | Updates `outreach_messages.sent_at`, `outreach_targets.status='contacted'` | **External outbound email** when mail provider configured | DO | **No** (sent email) | **No / Yes** |
| `/ops/site-audit` | Website `<select>`, Tabs (`Audit & Fix Queue`, `Crawlers, Edge & llms.txt`, `Pages & History`), Audit history row clicks | `GET /audits/{aid}` | None | None | NAV | Yes | No / No |
| `/ops/site-audit` | `Run audit` | `POST /api/v1/clients/{id}/audits` | Inserts `audits`, `audit_findings`, upserts `site_pages` | Live HTTP site crawl + PageSpeed API | DO | Historical kept | **No / Yes** |
| `/ops/site-audit` | `Verify fixes (re-run)` | `POST /api/v1/clients/{id}/audits/{aid}/rerun` | Inserts `audits`, updates prior `audit_findings` (`fixed`/`last_seen_at`), upserts `site_pages` | Live HTTP site re-crawl + PageSpeed API | DO | Historical kept | **No / Yes** (**[FLAG: UNCLEAR-LABEL]** re-runs entire audit, not single rule) |
| `/ops/site-audit` | `Dev brief` | `GET /api/v1/clients/{id}/audits/{aid}/brief` | None (read-only generation) | Downloads markdown ticket (`*.md`) | DRAFT | Yes | **No / No** (silent download) |
| `/ops/site-audit` | `Download llms.txt` | None (local blob from `edgeApi.llmsTxt`) | None | Downloads `llms.txt` | DRAFT | Yes | **No / No** (silent download) |
| `/ops/site-audit` | Finding `Start` / `Ignore` / `Reopen` | `PATCH /api/v1/clients/{id}/audits/{aid}/findings/{fid}` | Updates `audit_findings.status` | None | MARK | Yes | **No / No** (silent; **[FLAG: MARK-AS-FIX]** `"Start"` suggests starting remediation when it only sets status label; `Ignore` collects no reason) |
| `/ops/memos` | Status filter, Memo list select, `Copy Markdown` | `GET /memos` | None | None | NAV | Yes | No / No |
| `/ops/memos` | `Generate New 30-Day Memo` | `POST /api/v1/clients/{id}/memos/generate` | Inserts `memos`, `approvals`, `agent_runs` | **LLM API cost** | DRAFT (creates memo) | Yes | **No / Yes** |
| `/ops/memos` | `Approve Memo` | `POST /api/v1/clients/{id}/memos/{mid}/decide` (`approve`) | Updates `memos.status='approved'`, `approvals` | None | DO (Gate) | Partial | **No / Yes** |
| `/ops/memos` | `Request Revision` -> `Submit Feedback` | `POST /api/v1/clients/{id}/memos/{mid}/decide` | Updates `memos.status`, `approvals` | None | DO (Gate) | Yes | **No / Yes** |
| `/ops/memos` | `Publish to Client Portal` | `POST /api/v1/clients/{id}/memos/{mid}/publish` | Updates `memos.status='published'`, `published_at` | Visible in Client Portal | DO | Partial | **No / Yes** |
| `/ops/memos` | `Export .md` | `GET /api/v1/clients/{id}/memos/{mid}/export` | None | Downloads `<title>.md` | DRAFT | Yes | **No / No** (silent download) |
| `/ops/admin` | `Refresh Console`, 5 Admin tabs, Audit Trail `Filter`, `View Meta` | `GET /admin/*` | None | None | NAV | Yes | No / No |
| `/ops/admin` | `Add / Invite User` -> `Save Member` | `POST /api/v1/admin/users` | Inserts `auth.users`, `org_members` / `client_members`, `audit_log` | None | DO | Yes (can delete) | **No / Yes** |
| `/ops/admin` | `Revoke access` (`Trash2`) | `DELETE /api/v1/admin/users/{uid}` | Deletes `org_members`, `client_members`, inserts `audit_log` | None | DO | Re-invite needed | **No / Yes** (uses `window.confirm`) |
| `/ops/admin` | `Edit Caps` -> `Update Caps` | `PATCH /api/v1/admin/clients/{cid}/billing-limits` | Updates `clients.settings.billing_limits`, `audit_log` | None | DO | Yes | **No / Yes** (**[FLAG: DEFECT]** table & modal show hardcoded `$500/1000/50` instead of saved values) |
| `/ops/admin` | `Dispatch Re-parse` | `POST /api/v1/admin/reparse` | Updates `brand_mentions` / `answers` accuracy metadata, inserts `audit_log` | None ($0 LLM cost) | DO | Re-runnable | **No / Yes** (**[FLAG: UNCLEAR-LABEL]** omits record count to be reparsed) |
| `/ops/admin` | `Scan Engine Releases` | `POST /api/v1/admin/model-releases/check` | Inserts `model_release_events`, `audit_log` | Optional model catalog probe | DO | Append-only log | **No / Yes** |
| `/ops/admin` | `Re-baseline All Prompts` / `Re-baseline <engine>` | `POST /api/v1/admin/model-releases/rebaseline` or `.../{rid}/rebaseline` | Updates `prompts` baseline fields, `audit_log` | None | DO | Overwrites baseline | **No / Yes** |
| `/ops/admin` | `Run Maintenance Cycle` | `POST /api/v1/admin/daemon/trigger` | Executes queued batch, rollup, decay scan, model check, pruning + `audit_log` | **May run LLM calls + prune expired rows** | DO | **Partial (prune irreversible)** | **No / Yes** (**[FLAG: UNCLEAR-LABEL]** generic label hides multi-task cycle + pruning) |
| `/ops/admin` | `Prune Expired Data` | `POST /api/v1/admin/maintenance/prune` | Permanently deletes old `answers`, `agent_runs`, `audit_log` rows + inserts `audit_log` | None | DO | **No (destructive)** | **No / Yes** |

---

## Client Portal

| page | button label | API call | tables/rows changed | external side effects (LLM/API cost, publishing, emails) | kind (DO/DRAFT/MARK/NAV) | reversible? | currently has preview? receipt? |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `/portal` | `Review pending drafts` / `View approvals queue` | None | None | None | NAV | Yes | No / No |
| `/portal` | `Export Executive Dossier` | `GET /api/v1/reports/{cid}` + `GET /api/v1/reports/{id}/export?format=html` | None | Opens HTML tab | NAV (Export) | Yes | **No / No** (uses `window.alert` when empty or on error) |
| `/portal/approvals` | `Refresh`, `Pending Signoff` / `All Activity` tabs | `GET /api/v1/portal/approvals` | None | None | NAV | Yes | No / No |
| `/portal/approvals` | `Approve` | `POST /api/v1/portal/approvals/{aid}/decide` (`approved`) | Updates `approvals`, `content_items`/`memos`, inserts `audit_log` | None | **DO with preview+receipt: yes** (`ActionPreview` + `ActionReceipt` stating next publish status) | Partial | Yes / Yes |
| `/portal/approvals` | `Feedback` -> Modal (`Request Revisions` / `Reject`) -> `Submit Decision` | `POST /api/v1/portal/approvals/{aid}/decide` | Updates `approvals`, `content_items`/`memos`, inserts `audit_log` | None | **DO/MARK with preview+receipt: yes** | Yes | Yes / Yes |
| `/portal/content` | Search input, `View Live Article` | None | None | External tab open | NAV | Yes | No / No |
| `/portal/settings` | `Reveal`/`Hide`, `Copy key` (`copyKey` bearer API key) | None (`navigator.clipboard.writeText` + `execCommand` fallback) | None | Copies revealed or hidden API key to OS clipboard on explicit click; masked `••••` by default; shows `role="alert"` if blocked | **NAV (Clipboard) with verified feedback: yes** | Yes | Masked by default / `"Copied"` or error |

---

## Milestone 1–4 Action Semantics Completion Matrix (Verified Updated State)

Every mutating, drafting, and triage action in `apps/web` has been migrated to the flat 7-item IA and classified explicitly (`DO`, `DRAFT`, `MARK`) with preview + receipt behavior verified:

| New Route / Component | Action Control | Classification & Preview+Receipt Status |
| --- | --- | --- |
| Global Header (`OpsHeader`) | `What happened` (`ActivityDrawer`), `Cmd/Ctrl+K` (`CommandPalette`), `Preview as client` | Read-only drawer / NAV + persistent client activity history (`GET /clients/{cid}/activity`) |
| `/ops` (`Today`) | Primary Next-Best-Action CTA, `Run All Active Prompts`, `Sync Search Data (Demo)`, `Seed Demo GSC`, `Export Dossier` | **DO with preview+receipt: yes** (`dry_run=true` preview + `ActionReceipt`) |
| `/ops/websites` & `/ops/websites/[id]` | `Add website`, `Set up this website` (`Include simulated data` checkbox), `Save brand profile`, `BrandMemory` ingest/delete, `Competitors` CRUD, `Personas` CRUD, `PublishTargets` create/test/delete | **DO with preview+receipt: yes** (`dry_run=true` on Auto-Calibrate & Target Delete + `ActionReceipt` on all saves/deletes) |
| `/ops/visibility#prompts` & `/ops/prompts/[id]` | `Run N Prompts`, `Simulate Demo Run`, Single Prompt `Collect Now`, `Import CSV`, `Export CSV`, `Find Prompt Candidates`, Candidate `Accept`/`Reject`, Prompt Create/Edit/Retire | **DO/DRAFT/MARK with preview+receipt: yes** (`dry_run=true` on collection/CSV import/research + `ActionReceipt`) |
| `/ops/visibility#gaps` | Automatic Gap Closure (`evidence_runs`), Manual `Mark Won` / `Dismiss` (reason required) | **MARK with preview+receipt: yes** (requires recorded reason; manual win explicitly labelled manual override) |
| `/ops/fix` (`IssuesQueue`) | Auto-remediable `Fix now` (`re-run failed`, `re-check audit rule`, `apply edge/feeds`), `Generate fix for client developer` (`Copy` + `Download dev brief`), `Verify this fix`, `Mark as in progress / ignored` (reason required) | **DO/DRAFT/MARK with preview+receipt: yes** (never labels `DRAFT` or `MARK` as `Fix now`; persisted verification badge `Verified fixed` / `Still present` / `Regressed`) |
| `/ops/content` (`#pipeline`, `#offsite`) | `Generate Brief`, `Generate Draft`, `Scan Decay`, `Approve Refresh Diff & Republish`, `Approve Gate`, `Publish to Target` (`POST /publish`), `Add Task`, `AI Draft`, `Confirm Live Post`, `Delete Task`, `Discover Targets`, `Draft Pitch`, `Dispatch Pitch`, `Copy` | **DO/DRAFT/MARK with preview+receipt: yes** |
| `/ops/content/[id]` | `Save Revision`, `Verify Claim` (`DO`), `Waive (reason)` (`MARK`), `Review Signoff Gate` (`Approve`/`Revisions`/`Reject`, gated on claims), `Choose Target & Publish` | **DO/MARK with preview+receipt: yes** (persists `verified_by`, `verified_at`, `verification_note`; backend HTTP 409 approval gate) |
| `/ops/results` (`#analytics`, `#memos`) | `Sync Search Data` (receipt shows `date_from`–`date_to`, `gsc_rows_synced`, `ga4_rows_synced`, `is_synthetic`), `Generate 30-Day Memo`, `Approve Memo`, `Request Revision`, `Publish Memo`, `Export .md`, `Copy` | **DO/DRAFT with preview+receipt: yes** |
| `/ops/settings` (`#users`, `#caps`, `#engines`, `#maintenance`) | `Save Member`, `Revoke Access`, `Edit Caps` -> `Update Caps` (real saved `billing_limits`, before/after receipt), `Reparse All Answers`, `Scan Engine Releases`, `Re-baseline Prompts`, `Run Maintenance Cycle`, `Prune Expired Data` | **DO with preview+receipt: yes** |
| `/portal`, `/portal/approvals`, `/portal/settings` | `Export Executive Dossier`, `Approve` / `Feedback`, `Reveal`/`Hide` + `Copy key` | **DO/MARK/NAV with preview+receipt: yes** (zero `window.alert`/`confirm`) |
