# Footnote — Information Architecture Proposal (Step 0)

## Design Principles
1. **Two-click reachability & zero nested tabs:** Every core operator workflow is **1 click** from the left navigation rail (or `Cmd/Ctrl+K` command palette) and at most **2 clicks** to inspect/act on any single item. Remove `TRACK_HUB_TABS`, `CONTENT_HUB_TABS`, and all multi-tab panels inside sub-pages (`/ops/websites/[id]`, `/ops/off-site`, `/ops/site-audit`, `/ops/admin`).
2. **Flat pages composed of titled sections + section jump bars:** Multi-concern destinations (`Visibility`, `Content`, `Settings`) render as scrollable pages with a sticky anchor jump bar and clear section headings (`"What this page/section is for"` + `?` link to `/methodology`).
3. **Honest action taxonomy (`DO` / `DRAFT` / `MARK`):** Every workflow clearly distinguishes automated changes (`DO`), human-applied artifacts (`DRAFT`), and status-label updates (`MARK`).
4. **Portal stays strictly separated:** Operator navigation to `/portal` is explicitly labelled **`Preview as client`** (never mixed with operator settings).

---

## Top-Level Agency Ops Navigation (7 Flat Items)

Every item in the left rail routes directly to one primary destination:

| # | Nav Label | Route | One-line Page Purpose (`subtitle` + `?` help) |
| --- | --- | --- | --- |
| 1 | **Today** | `/ops` | *"What needs your attention right now for the active website, and the single highest-impact next action."* |
| 2 | **Visibility** | `/ops/visibility` | *"Track prompts, run live collections, inspect citations, compare competitors, and monitor detected gaps."* |
| 3 | **Fix** | `/ops/fix` | *"Prioritized remediation queue unifying technical site issues, visibility gaps, failed runs, stale content, and disconnected integrations."* |
| 4 | **Content** | `/ops/content` | *"Manage briefs, 3-pass AI drafts, human approval gates, CMS publishing, and off-site PR outreach."* |
| 5 | **Results** | `/ops/results` | *"Measure visibility attribution, verified closed-gap proof, organic search referrals, and executive memos."* |
| 6 | **Websites** | `/ops/websites` | *"Register client domains and complete the 7-step guided setup calibration."* |
| 7 | **Settings** | `/ops/settings` | *"Manage organization users, per-client safety caps, AI engine keys, drift baselines, daemon maintenance, and audit logs."* |

**Workspace Utility Footer (Left Rail Bottom):**
- **`Preview as client`** -> `/portal` (opens client-scoped view in Operator Preview Mode)
- **`Methodology (?)`** -> `/methodology`

**Global Header Controls (Every Ops Screen):**
- Active Website `<select>` switcher
- **`What happened`** (`ActivityDrawer` trigger — persists recent `ActionReceipt` history per website)
- **`Command Palette (Cmd/Ctrl+K)`** trigger button (lists every page and every DO/DRAFT/MARK action)
- Current user & `Sign out`

---

## Page-by-Page Section Structure

### 1. **Today** (`/ops`)
*Replaces current generic `/ops` overview overload.*
- **Section A — Active Website Loop Tracker:** Horizontal 5-stage bar (`Track -> Diagnose -> Create -> Publish -> Prove`) with live object counts for the selected website + setup completion indicator.
- **Section B — Recommended Next Action:** Single plain-language card spotlighting the highest-leverage next step (e.g., *"Setup 5/7: Connect a publishing target"*, *"3 prompts slipped: Generate content briefs"*, *"12 failed Gemini runs: Re-run failed collection"*) with one `ActionButton` (Preview + Receipt) explaining what clicking it will do.
- **Section C — Priority Triage Snapshot:**
  - **Top 5 Open Issues** (each row explicitly shows *DO / DRAFT / MARK* next step and links straight into `/ops/fix#<id>`)
  - **Pending Approvals Queue** (count + direct links to `/ops/content#approvals`)
  - **Last Collection Result & Recent Wins** (last batch pass/fail summary + verified closed gaps; clicking opens `/ops/visibility#runs` or `/ops/results#won-gaps`)
- **Refinement over baseline:** When setup is incomplete (`< 7/7`), Today keeps the primary CTA pointed at `/ops/websites/[id]` instead of duplicating the entire 7-row checklist on two pages.

### 2. **Visibility** (`/ops/visibility`) + Drill-Down (`/ops/prompts/[id]`)
*Consolidates `/ops/prompts`, `/ops/tracking`, `/ops/gaps` detection view, and edge crawler/llms readiness check.*
- **Sticky Section Jump Bar:** `Prompts` | `Collection Runs` | `Citations` | `Competitors` | `Gaps & Slips`
- **Sections:**
  1. **`#prompts` — Tracked Prompts & Research Queue:** Search/filter table with 14d sparkline, engine dots, Add Prompt, Import/Export CSV (`ActionPreview` + `ActionReceipt`), Research Agent candidates (`Find candidates`, `Accept & track`, `Edit & track`, `Mark as rejected`), and Retire/Reactivate (`MARK`). Clicking a prompt opens `/ops/prompts/[id]` (flat page: KPIs + `Compare Runs` + `AnswerCard` list + single-prompt `Run`/`Simulate`).
  2. **`#runs` — Collection Health & Engine Status:** Last 7-day pass/fail counts, per-engine breakdown, recent failures, and primary **`Run <N> active prompts across <M> engines`** (plus simulated option inside `ActionPreview`).
  3. **`#citations` — Citations by Domain:** Daily visibility trend bars + domain taxonomy table (`owned`, `competitor`, `review_site`, `forum`, etc.) + answer counts & share.
  4. **`#competitors` — Competitor Matrix & Intelligence:** Prompt-by-prompt brand vs. competitor matrix + expandable competitor top-cited pages and gap prompts.
  5. **`#gaps` — Detected Gaps & Slips (Read/Inspect):** Visibility losses & competitor wins with lazy-loaded raw answer `Evidence` and links straight to `Content` brief generation or `Fix` verification. *(Manual status changes live cleanly under explicit MARK controls rather than pretending a gap was won.)*

### 3. **Fix** (`/ops/fix`)
*Replaces fragmented triage on `/ops/site-audit` + `/ops/gaps` + scattered failure tables; separates technical diagnostics & single-issue remediation.*
- **Sticky Section Jump Bar:** `Prioritized Issues` | `Site Crawl & Speed` | `AI Crawlers & llms.txt` | `Audit History`
- **Sections:**
  1. **`#issues` — Unified Prioritized Remediation Queue:** Merges open `audit_findings`, open `gaps` (`slipped` / `competitor_cited`), `failed` collection runs, stale/decaying content (`refresh_proposals`), and disconnected `integrations` sorted by visibility impact. Each row explicitly renders:
     - **What is wrong** + **Why it matters for AI visibility** (1 line) + expandable **Evidence** + **Owner** (`Platform`, `Agency Ops`, `Client Developer`, `Third-Party`).
     - **Honest Action Button (`DO` / `DRAFT` / `MARK`):**
       - *Platform DO:* `"Fix now"` (re-run failed collection, regenerate brief, re-run single rule, sync Edge `/llms.txt` / Feeds metadata) -> `ActionPreview` -> `ActionReceipt`.
       - *Human DRAFT:* `"Generate fix for client developer"` (ready-to-paste JSON-LD / `robots.txt` / meta tags / `.md` dev brief + Copy + Download receipt). **Never labelled "Fix".**
       - *Third-party / Unfixable:* Plain state note (*"Requires external client domain or third-party platform update"*) with `DRAFT` reply/pitch link if applicable.
       - *Status MARK:* `"Mark as in progress"` or `"Mark as ignored (reason required)"` — requires a recorded reason on ignore.
     - **Per-Issue `"Verify this fix"` (`DO`):** Re-checks **only that issue** (single audit rule check or prompt's latest runs) and shows inline badge (`Verified fixed` / `Still present` / `Regressed`).
  2. **`#crawl` — Live Site Crawl & Mobile PageSpeed:** AEO readiness score (`0-100`), `Run full site audit` (`DO` with Preview+Receipt), `Re-run & verify all open findings` (`DO`), Lighthouse mobile metrics (explicitly showing timeout/unconfigured errors).
  3. **`#edge` — AI Crawlers (`robots.txt`), Edge Bot Hits & `/llms.txt`:** `robots.txt` per-bot rule table, Cloudflare Feeds bot telemetry (30d), and `/llms.txt` preview + `Download llms.txt` (`DRAFT` receipt).
  4. **`#history` — Audit Runs & Crawled Pages:** Past audit runs list + inspectable crawled pages table.

### 4. **Content** (`/ops/content`) + Drill-Down (`/ops/content/[id]`)
*Consolidates `/ops/pipeline`, `/ops/off-site`, and inline editorial approvals without nested sub-tabs.*
- **Sticky Section Jump Bar:** `Pipeline` | `Approvals` | `Published & Decay` | `Off-Site Threads` | `PR Outreach`
- **Sections:**
  1. **`#pipeline` — Editorial Kanban (`Gap -> Brief -> Draft -> Review -> Approved -> Published`):** Cards show clear `DRAFT` (`Generate Brief`, `Generate 3-Pass Draft`), Gate (`Signoff Brief` / `Approve Gate`), and honest **real `Publish to CMS` (`DO` calling `POST /publish`)** — fixing the existing defect where Kanban `Publish Now` only flipped DB status via `PATCH`. Includes `New Brief` inline drawer.
  2. **`#approvals` — Human Signoff Queue:** Pending briefs, draft versions, memos, and outreach pitches ready for review/decision with `ActionPreview` & `ActionReceipt`.
  3. **`#decay` — Content Refresh & Decay Monitor:** `Scan published content for decay` (`DO` + Preview/Receipt) + inline Refresh Proposals diff cards (`Approve & Republish` / `Mark as rejected` — fixing the `body.action` vs `body.decision` mismatch).
  4. **`#offsite` — Off-Site Community Threads (Reddit / Quora / HN):** Filterable board + `Add Thread Task` + `Generate Value-First Reply Draft` (`DRAFT`) + `Mark as posted` (`MARK` with permalink receipt).
  5. **`#outreach` — Digital PR Citation Outreach:** `Discover cited domains` (`DO`) + target table + `Draft Pitch` (`DRAFT`) + `Dispatch Pitch Email` (`DO` gated on approval + `ActionPreview` confirming recipient/external email).
- **Content Workspace Drill-Down (`/ops/content/[id]`):** Keeps full Markdown split editor, Claims & Grounding verification (fixing `Verify` to persist via backend API with verifier/timestamp/note and gating approvals), Version Diff, Grounding Brief, and Publications Log — rendered as flat titled sections with `<ActionPreview>`/`<ActionReceipt>`.

### 5. **Results** (`/ops/results`)
*Consolidates `/ops/analytics` and `/ops/memos`.*
- **Sticky Section Jump Bar:** `KPIs & Trends` | `Won Gaps Proof` | `Search & AI Referrals` | `Executive Memos`
- **Sections:**
  1. **`#overview` — Performance KPIs & Engine Attribution:** 5 KPI cards + Brand vs. Competitor Mentions area chart + Citation Share line chart + Engine Breakdown cards.
  2. **`#won-gaps` — Verified Closed Gaps Proof Table:** Shows ONLY gaps closed with live citation proof (`proof_citations` + published URL) alongside an explicit `[Manual Override]` tag if ever manually forced with a reason.
  3. **`#search` — Google Search Console & AI Referrals:** Explicit **`Synthetic Demo Telemetry`** or **`Google OAuth Connected`** badge + `Sync Search Data` (`DO` with Preview + Receipt reporting exact date range, synced row counts, and synthetic/live status).
  4. **`#memos` — Executive Monthly Memos & Dossiers:** Generate 30-Day Memo (`DRAFT`), Approve (`DO` Gate), Request Revision (`MARK`/`DO`), `Publish Memo to Client Portal` (`DO`), `Export .md` (`DRAFT` receipt), and `Export HTML Dossier` (`DO` receipt).

### 6. **Websites** (`/ops/websites`) & **Guided Website Setup** (`/ops/websites/[id]`)
*Replaces tabbed website details with a flat 7-step guided stepper that collapses when complete.*
- **`/ops/websites` (List):** Active vs. demo toggle, portfolio summary table (`Setup x/7`, last collection, 7d visibility, open issues, pending approvals), `Add Website` inline drawer (creating a site and opening the 7-step setup flow with optional immediate auto-calibrate preview).
- **`/ops/websites/[id]` (Guided 7-Step Stepper):**
  - Top bar: Unified **`Set up this website`** action (replaces the two duplicate buttons `Auto-Calibrate` & `Quick Setup + Simulate`; opens `ActionPreview` showing exact steps to seed and offers an explicit **`Use simulated demo runs (no live API cost)`** checkbox).
  - **When `7/7` complete:** Stepper collapses cleanly into a compact **"Website Configuration Summary (7/7 Ready)"** banner with inline **`Expand steps to edit`** toggles so returning operators aren't visually overwhelmed.
  - **The 7 Stepper Steps (inline expandable drawers, zero tabs):**
    1. `Brand Profile & Positioning` (`BrandProfileForm` -> `Save brand profile` receipt)
    2. `Brand Memory & Grounding` (`BrandMemoryPanel` -> `Ingest` / `Delete chunk` receipts)
    3. `Tracked Competitors` (`CompetitorsPanel` -> Add/Edit/Delete receipts)
    4. `Buyer Personas` (`PersonasPanel` -> Add/Edit/Delete receipts)
    5. `Tracked Buyer Prompts` (Inline seed/review summary + link to `/ops/visibility#prompts`)
    6. `Technical Site Audit` (Latest audit score + `Run site audit` / jump to `/ops/fix`)
    7. `Publishing Targets` (`PublishTargetsPanel` -> Add/Test Connection/Delete with Preview & Receipt)

### 7. **Settings & Admin** (`/ops/settings`)
*Consolidates `/ops/admin`'s 5 nested tabs onto one flat sectioned page with section jump bar.*
- **Sticky Section Jump Bar:** `Users & Roles` | `Safety Caps` | `Engines & Drift` | `Daemon & Retention` | `Audit Trail`
- **Sections:**
  1. **`#users` — Team & Client Access Roster:** Invite/provision (`DO`), revoke (`DO` with Preview & Receipt, replacing `window.confirm`).
  2. **`#caps` — Client Safety Caps & Billing Limits:** Fixes hardcoded `$500/1000/50` bug so table and modal display real saved `billing_limits` per client and `Update Caps` shows before/after receipt.
  3. **`#engines` — AI Engine Keys, Re-parse & Model Drift:** Provider configuration status, `Reparse historical answers` (`DO` with exact count preview), `Scan engine releases` (`DO`), `Re-baseline prompts` (`DO`).
  4. **`#daemon` — Background Worker & Data Retention:** Task counts, `Run maintenance cycle` (`DO` with exact sub-task preview), DB table row counts, `Prune expired data` (`DO` with irreversible row-count `ActionPreview`).
  5. **`#audit-log` — Immutable Audit Trail & Activity Log:** Filterable `audit_log` explorer + JSON metadata drawer.

---

## Client Portal (Separate Experience)

Remains separate under `/portal` (`/portal`, `/portal/approvals`, `/portal/content`, `/portal/settings`), preserving strict `client_viewer` / `client_approver` boundaries:
- Operator entry links in Ops read **`Preview as client`**; Portal displays **`Exit Preview -> Return to Ops`**.
- **UX & Defect Fixes Included in Roadmap:**
  - Replace all `window.alert()` calls on `/portal` (`Export Executive Dossier`) and 1-line notices on `/portal/approvals` with shared `<ActionPreview>` / `<ActionReceipt>` showing what approval triggers next (e.g., *"You approved X; it is now ready to publish to WordPress / Client Portal"*).
  - Fix `/portal/settings` `copyKey` bug (actual `navigator.clipboard.writeText` with fallback) and mask `fn_edge_...` bearer key by default with explicit **Reveal / Hide** toggle.

---

## Before / After Navigation Map

| Current Route / Component | Current Location | Proposed Destination | Notes / Migration |
| --- | --- | --- | --- |
| `/ops` | Ops Overview | **Today** (`/ops`) | Streamlined to Loop Bar + Single Next Best Action + Triage Snapshots |
| `/ops/clients` | Redirect to `/ops/websites` | *Deleted (redirect `/ops/websites`)* | Remove redundant route file |
| `/ops/prompts` | Prompts (under Track Hub tabs) | **Visibility -> `#prompts` & `#runs`** (`/ops/visibility`) | Removes `TRACK_HUB_TABS` |
| `/ops/prompts/[id]` | Prompt Detail | **Prompt Detail** (`/ops/prompts/[id]`) | Reached in 1 click from `Visibility -> Prompts`; breadcrumb points back to `Visibility` |
| `/ops/tracking` | Tracking (under Track Hub tabs) | **Visibility -> `#citations` & `#competitors`** (`/ops/visibility`) | Old `/ops/tracking` redirects cleanly to `/ops/visibility#citations` |
| `/ops/gaps` | Gaps (under Content Hub tabs) | **Visibility -> `#gaps`** (detect) + **Fix -> `#issues`** (remediate) | Separates detection signal from prioritized fix workflow; old route redirects to `/ops/fix` |
| `/ops/site-audit` | Site Audit (3 inner tabs) | **Fix -> `#crawl`, `#edge`, `#history`** (`/ops/fix`) | Old `/ops/site-audit` redirects cleanly to `/ops/fix` |
| `/ops/pipeline` | Content Pipeline (under Content Hub tabs) | **Content -> `#pipeline`, `#approvals`, `#decay`** (`/ops/content`) | Old `/ops/pipeline` redirects cleanly to `/ops/content` |
| `/ops/content/[id]` | Content Workspace (5 inner tabs) | **Content Item Workspace** (`/ops/content/[id]`) | Reached in 1 click from `Content -> Pipeline`; retains flat sections / editor |
| `/ops/off-site` | Off-Site & PR (under Content Hub tabs + 2 inner tabs) | **Content -> `#offsite` & `#outreach`** (`/ops/content`) | Old `/ops/off-site` redirects cleanly to `/ops/content#offsite` |
| `/ops/analytics` | Analytics (under Track Hub tabs) | **Results -> `#overview`, `#won-gaps`, `#search`** (`/ops/results`) | Old `/ops/analytics` redirects cleanly to `/ops/results` |
| `/ops/memos` | Executive Memos | **Results -> `#memos`** (`/ops/results`) | Old `/ops/memos` redirects cleanly to `/ops/results#memos` |
| `/ops/websites` | Websites List | **Websites** (`/ops/websites`) | Unchanged top-level destination |
| `/ops/websites/[id]` | Website Setup (4 nested tabs + 5 panels) | **Websites -> Guided 7-Step Stepper** (`/ops/websites/[id]`) | Nested tabs removed; converted to collapsible 7-step stepper with inline drawers |
| `/ops/admin` | Admin Console (5 nested tabs) | **Settings** (`/ops/settings`) | Nested tabs flattened into sectioned page; old `/ops/admin` redirects cleanly to `/ops/settings` |
| `/portal/*` | Client Portal (4 pages) | **Client Portal** (`/portal/*`, reached via **`Preview as client`**) | Role boundaries preserved; alerts/copy bug fixed; receipts added |
| `/methodology` | Public Methodology | **Methodology** (`/methodology`, opened via `?` links) | Unchanged |

## Improvements Added (With Reasons)
1. **Unifying `/ops/prompts`, `/ops/tracking`, `/ops/gaps` into `/ops/visibility` + `/ops/fix`:** Previously, failed prompt runs, competitor gaps, and site audit findings lived in three separate hubs (`AI Tracking`, `Content & PR`, `Site & Edge`), forcing operators to hunt across 4 screens to see what is broken. Splitting read-only telemetry (`Visibility`) from action-first remediation (`Fix`) cleanly honors the 2-click rule and eliminates every nested hub tab bar.
2. **Keeping `/ops/prompts/[id]` and `/ops/content/[id]` as 1-click drill-downs rather than stuffing full markdown editors & diff tables into `Visibility` / `Content`:** Embedding a split-pane Markdown editor and multi-engine answer diff accordion inside already-rich overview pages would bloat scroll height and hurt usability; keeping them as clean 1-click detail pages with direct breadcrumbs satisfies the two-click rule (`Left Nav -> Content -> Open Workspace`) with zero tab bars.
3. **Permanent Redirects for legacy `/ops/*` URLs:** Retaining lightweight Next.js `redirect()` stubs on `/ops/tracking`, `/ops/gaps`, `/ops/pipeline`, `/ops/off-site`, `/ops/site-audit`, `/ops/analytics`, `/ops/memos`, `/ops/admin` ensures existing bookmarks and backend `ChecklistItem.href` / `needs_attention.href` links transition smoothly without 404s until all backend links are updated in Milestone 3.
