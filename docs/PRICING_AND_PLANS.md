# Pricing, Plan Limits & Usage Metering Design

> **Design Document Only:** Stripe Checkout/Billing Portal UI and automated subscription provisioning are intentionally **not** implemented yet (`services/api/app/routes/billing.py` contains only the signature-verified webhook listener updating `clients.settings.billing_limits`).

---

## 1. Proposed Plan Tiers & Limits

| Dimension | Starter | Growth | Agency | Enterprise |
|---|---|---|---|---|
| **Websites (`clients`)** | `1` | `3` | `15` | `Custom (50+)` |
| **Active Prompts / Website (`max_prompts`)** | `25` | `125` | `250` per site (`1,000` default org ceiling) | `1,000+` |
| **AI Engines Tracked** | `2` (e.g., ChatGPT, Perplexity) | `4` (ChatGPT, Gemini, Perplexity, Grok) | All configured (`4–6`) | All configured + custom SLA |
| **Max Daily Collection Runs / Website (`max_runs_per_day`)** | `150` (`25 x 2 x k=3`) | `1,500` (`125 x 4 x k=3`) | `3,000` (`250 x 4 x k=3`) | `Custom` (`>3,000`) |
| **Included Monthly AI/Collection Spend Cap (`max_monthly_spend_usd`)** | `$40.00 / site` | `$150.00 / site` | `$500.00 / site` | `Custom ($2,500+)` |
| **Content Briefs & Drafts / Month** | `4` | `15` | `60` | `Unlimited (soft rate-limited)` |
| **Team & Client Portal Seats** | `2` internal, `2` client | `5` internal, `10` client | `20` internal, unlimited viewers | Custom SSO / RBAC |
| **Search Console & GA4 Sync** | Included (daily + 90d backfill) | Included | Included | Included |
| **Retention Window** | `90 days` raw answers | `180 days` raw answers | `365 days` raw answers | Custom retention |

---

## 2. Mapping Existing Code Caps to Plans

Every core resource limit in the table above maps directly onto fields already enforced in the codebase:

| Plan Limit | Existing Storage / Config Field | Where Enforced Today |
|---|---|---|
| **Active Prompts** | `clients.settings->'billing_limits'->>'max_prompts'` (`DEFAULT_BILLING_LIMITS["max_prompts"] = 1000` in `services/api/app/routes/admin.py`; `billing.py` maps basic=`25`, pro=`125`, enterprise=`500`) | `routes/prompts.py` (create & CSV import), `onboarding.py` (apply proposals), `research.py` (accept candidates) |
| **Daily Runs / Website** | `clients.settings->'billing_limits'->>'max_runs_per_day'` (default `50` in `DEFAULT_BILLING_LIMITS`) and `max_daily_calls` (`settings.default_daily_call_cap = 2000`) | `services/workers/app/worker.py` (`schedule_collection` budget check), `services/api/app/preview.py` |
| **Monthly Spend Cap (Website)** | `clients.settings->'billing_limits'->>'max_monthly_spend_usd'` (default `$500.00`) | `services/api/app/cost_breaker.py` (`evaluate_cost_circuit_breaker` blocks `collection/run` with `429` & stops `schedule_collection`) |
| **Global Monthly Platform Safety Cap** | `settings.global_monthly_cost_cap_usd` (`GLOBAL_MONTHLY_COST_CAP_USD = 2500.0`) | `services/api/app/cost_breaker.py` |
| **Content / Website Counts** | *(Not yet enforced at org level)* Add `organizations.plan_limits` jsonb (`max_websites`, `max_content_items_monthly`, `allowed_engines`) in future billing migration | Gate `POST /api/v1/clients`, `POST .../content/drafts/generate`, and prompt engine arrays when plan limits ship |

---

## 3. Usage Metering Plan (Before Billing Automation)

1. **Source-of-Truth Queries (Zero Estimated Numbers)**:
   - **Collection calls / day**: `COUNT(*) FROM answers WHERE client_id = :cid AND run_day = :day AND status IN ('queued','running','succeeded')` (mock runs tagged `raw_json->>'mock' = 'true'` and `is_demo = true` websites are excluded from paid meters).
   - **LLM / Agent Spend**: `SUM(cost_usd) FROM agent_runs WHERE client_id = :cid AND started_at >= month_start` + live `answers` engine calls priced from `Settings.engine_price_per_call_usd`.
   - **Content Items**: `COUNT(*) FROM content_items WHERE client_id = :cid AND created_at >= month_start`.
2. **Soft Warning vs. Hard Stop**:
   - **80% threshold (`COST_ALERT_THRESHOLD_PCT = 0.80`)**: surfaces `alerts.spend_near_cap` on `GET /api/v1/admin/metrics` for operator intervention.
   - **100% threshold**: `evaluate_cost_circuit_breaker` blocks additional live collections cleanly and surfaces the exact spend vs cap reason in dry-run previews and receipts.
3. **Future Stripe Integration Path**:
   - Map `organizations.stripe_customer_id` + Stripe Price IDs -> upsert `organizations.plan_tier` and sync `max_prompts`, `max_runs_per_day`, and `max_monthly_spend_usd` into `clients.settings.billing_limits` via `services/api/app/routes/billing.py`.
