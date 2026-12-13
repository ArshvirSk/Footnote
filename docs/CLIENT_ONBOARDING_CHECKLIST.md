# Client Onboarding Checklist

Use this checklist whenever onboarding a new paying website onto Footnote (non-demo `is_demo = false`).

---

## 1. Pre-Flight & Authorization (Before Connecting Accounts)
- [ ] Confirm Customer signed MSA / Terms ([docs/legal/TERMS_OF_SERVICE.md](legal/TERMS_OF_SERVICE.md)) and authorized crawling + publishing for the target domain.
- [ ] Verify AI provider keys configured (`OPENAI_API_KEY`, `GEMINI_API_KEY`, `PERPLEXITY_API_KEY`, `XAI_API_KEY`) and **Engine check** passes.
- [ ] Confirm plan caps agreed (`max_prompts`, `max_runs_per_day`, `max_monthly_spend_usd`).

## 2. Website Creation & 7-Step Setup (`/ops/websites/{id}`)
- [ ] **Create Website**: Add brand name, primary domain (`https://...`), industry, `country`, `language`, optional `city`, and `currency`.
- [ ] **Safety Caps**: Set `billing_limits` (`max_prompts`, `max_runs_per_day`, `max_monthly_spend_usd`) in Website Settings / Admin Safety Caps.
- [ ] **URL Onboarding Crawl ("Set up this website")**:
  - Run crawl (respects `robots.txt` + SSRF checks).
  - Operator reviews every **proposed** item before saving: Brand Profile (voice, positioning, products), Proof Points (verify exact source URL), Personas, and Candidate Competitors.
- [ ] **Tracked Prompts**:
  - Generate/review intent-diverse prompts or import via CSV; confirm target engines match funded providers.
- [ ] **Google Integration (GSC Required for Search Metrics; GA4 Optional)**:
  - Choose Service Account (add `footnote@...iam.gserviceaccount.com` as Restricted/Read-Only user in Search Console, optional Viewer in GA4) **or** OAuth Connect.
  - Pick GSC property + optional GA4 numeric Property ID; run **Test GA4 access** if GA4 is attached; run initial **Sync now** (90-day backfill).
- [ ] **Publish Target & Feeds Proxy**:
  - Configure WordPress Application Password, Ghost/Webflow/Shopify/Webhook, or Static Edge Feeds target and run **Test connection**.
  - For hosted Feeds on client domain: attach Cloudflare Worker route (`*clientdomain.com/feeds/*`) or DNS CNAME (`feeds.clientdomain.com`), then verify live HTTP `200`.

## 3. Baseline & Client Portal Handoff
- [ ] **Run Engine Check**: `POST .../collection/engine-check` (DO preview -> receipt) to verify live provider health.
- [ ] **Run Baseline Collection**: Preview estimated cost (`dry_run=true`), execute first baseline run, and verify `answers` + `daily_metrics` + initial `gaps` on `/ops/visibility`.
- [ ] **Run Technical Site Audit**: Execute initial site crawl/audit and review high-impact `audit_findings` in `/ops/fix`.
- [ ] **Invite Client Stakeholders**: Send single-use invitation (`client_approver` / `client_viewer`) from Settings; confirm stakeholder logs in to `/portal` and sees **only** their assigned website.
