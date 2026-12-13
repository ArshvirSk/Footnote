-- Migration 0017: Real Google Search Console & GA4 integration hygiene,
-- credential metadata, synthetic archival on non-demo sites, editable AI
-- referral rules, and the computed ai_referral_daily view.

-- 1. Extend integrations with auth mode, auth status, property label, and service account email
ALTER TABLE integrations
  ADD COLUMN IF NOT EXISTS auth_mode text NOT NULL DEFAULT 'oauth',
  ADD COLUMN IF NOT EXISTS auth_status text NOT NULL DEFAULT 'disconnected',
  ADD COLUMN IF NOT EXISTS account_label text,
  ADD COLUMN IF NOT EXISTS service_account_email text,
  ADD COLUMN IF NOT EXISTS token_expires_at timestamptz,
  ADD COLUMN IF NOT EXISTS is_synthetic boolean NOT NULL DEFAULT false;

-- 2. Track real vs synthetic provenance on GSC / GA4 telemetry rows
ALTER TABLE gsc_daily
  ADD COLUMN IF NOT EXISTS is_synthetic boolean NOT NULL DEFAULT false;

ALTER TABLE gsc_query_daily
  ADD COLUMN IF NOT EXISTS is_synthetic boolean NOT NULL DEFAULT false;

ALTER TABLE ga4_daily
  ADD COLUMN IF NOT EXISTS is_synthetic boolean NOT NULL DEFAULT false;

-- 3. Soft-archive tables for synthetic search rows previously written on real (is_demo = false) websites
CREATE TABLE IF NOT EXISTS archived_synthetic_gsc_daily (LIKE gsc_daily INCLUDING DEFAULTS);
ALTER TABLE archived_synthetic_gsc_daily
  ADD COLUMN IF NOT EXISTS archived_at timestamptz NOT NULL DEFAULT now(),
  ADD COLUMN IF NOT EXISTS archive_reason text;

CREATE TABLE IF NOT EXISTS archived_synthetic_gsc_query_daily (LIKE gsc_query_daily INCLUDING DEFAULTS);
ALTER TABLE archived_synthetic_gsc_query_daily
  ADD COLUMN IF NOT EXISTS archived_at timestamptz NOT NULL DEFAULT now(),
  ADD COLUMN IF NOT EXISTS archive_reason text;

CREATE TABLE IF NOT EXISTS archived_synthetic_ga4_daily (LIKE ga4_daily INCLUDING DEFAULTS);
ALTER TABLE archived_synthetic_ga4_daily
  ADD COLUMN IF NOT EXISTS archived_at timestamptz NOT NULL DEFAULT now(),
  ADD COLUMN IF NOT EXISTS archive_reason text;

CREATE TABLE IF NOT EXISTS archived_synthetic_search_receipts (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  client_id uuid NOT NULL REFERENCES clients(id) ON DELETE CASCADE,
  archived_gsc_daily int NOT NULL DEFAULT 0,
  archived_gsc_query_daily int NOT NULL DEFAULT 0,
  archived_ga4_daily int NOT NULL DEFAULT 0,
  disabled_demo_integrations int NOT NULL DEFAULT 0,
  summary jsonb NOT NULL DEFAULT '{}'::jsonb,
  executed_at timestamptz NOT NULL DEFAULT now()
);

-- Archive any existing synthetic/demo search rows on non-demo websites
DO $$
DECLARE
  v_client RECORD;
  v_gsc_cnt int := 0;
  v_q_cnt int := 0;
  v_ga4_cnt int := 0;
  v_int_cnt int := 0;
  v_has_real boolean := false;
BEGIN
  FOR v_client IN
    SELECT DISTINCT c.id, c.org_id, c.name
    FROM clients c
    WHERE c.is_demo = false
      AND (
        EXISTS (SELECT 1 FROM gsc_daily g WHERE g.client_id = c.id)
        OR EXISTS (SELECT 1 FROM gsc_query_daily q WHERE q.client_id = c.id)
        OR EXISTS (SELECT 1 FROM ga4_daily ga WHERE ga.client_id = c.id)
        OR EXISTS (
          SELECT 1 FROM integrations i
          WHERE i.client_id = c.id
            AND i.provider IN ('gsc', 'ga4')
            AND (
              COALESCE(i.account_ref, '') LIKE 'demo_%'
              OR COALESCE(i.account_ref, '') LIKE 'mock_%'
              OR COALESCE(i.account_ref, '') = 'demo-seeded'
              OR i.auth_mode = 'demo'
              OR i.is_synthetic = true
            )
        )
      )
  LOOP
    SELECT EXISTS (
      SELECT 1 FROM integrations i
      WHERE i.client_id = v_client.id
        AND i.provider IN ('gsc', 'ga4')
        AND i.status = 'active'
        AND i.auth_mode IN ('service_account', 'oauth')
        AND COALESCE(i.account_ref, '') <> ''
        AND i.account_ref NOT LIKE 'demo_%'
        AND i.account_ref NOT LIKE 'mock_%'
        AND i.account_ref <> 'demo-seeded'
        AND i.is_synthetic = false
    ) INTO v_has_real;

    v_gsc_cnt := 0;
    v_q_cnt := 0;
    v_ga4_cnt := 0;
    v_int_cnt := 0;

    INSERT INTO archived_synthetic_gsc_daily
    SELECT g.*, now(), 'Non-demo synthetic search hygiene migration 0017'
    FROM gsc_daily g
    WHERE g.client_id = v_client.id AND (g.is_synthetic = true OR NOT v_has_real);
    GET DIAGNOSTICS v_gsc_cnt = ROW_COUNT;

    DELETE FROM gsc_daily g
    WHERE g.client_id = v_client.id AND (g.is_synthetic = true OR NOT v_has_real);

    INSERT INTO archived_synthetic_gsc_query_daily
    SELECT q.*, now(), 'Non-demo synthetic search hygiene migration 0017'
    FROM gsc_query_daily q
    WHERE q.client_id = v_client.id AND (q.is_synthetic = true OR NOT v_has_real);
    GET DIAGNOSTICS v_q_cnt = ROW_COUNT;

    DELETE FROM gsc_query_daily q
    WHERE q.client_id = v_client.id AND (q.is_synthetic = true OR NOT v_has_real);

    INSERT INTO archived_synthetic_ga4_daily
    SELECT ga.*, now(), 'Non-demo synthetic search hygiene migration 0017'
    FROM ga4_daily ga
    WHERE ga.client_id = v_client.id AND (ga.is_synthetic = true OR NOT v_has_real);
    GET DIAGNOSTICS v_ga4_cnt = ROW_COUNT;

    DELETE FROM ga4_daily ga
    WHERE ga.client_id = v_client.id AND (ga.is_synthetic = true OR NOT v_has_real);

    UPDATE integrations i
    SET status = 'disconnected',
        auth_status = 'disconnected',
        sync_status = 'idle',
        sync_error = NULL,
        account_ref = NULL,
        account_label = NULL,
        tokens_enc = NULL,
        is_synthetic = false
    WHERE i.client_id = v_client.id
      AND i.provider IN ('gsc', 'ga4')
      AND (
        COALESCE(i.account_ref, '') LIKE 'demo_%'
        OR COALESCE(i.account_ref, '') LIKE 'mock_%'
        OR COALESCE(i.account_ref, '') = 'demo-seeded'
        OR i.auth_mode = 'demo'
        OR i.is_synthetic = true
      );
    GET DIAGNOSTICS v_int_cnt = ROW_COUNT;

    IF v_gsc_cnt > 0 OR v_q_cnt > 0 OR v_ga4_cnt > 0 OR v_int_cnt > 0 THEN
      INSERT INTO archived_synthetic_search_receipts (
        client_id, archived_gsc_daily, archived_gsc_query_daily,
        archived_ga4_daily, disabled_demo_integrations, summary
      )
      VALUES (
        v_client.id, v_gsc_cnt, v_q_cnt, v_ga4_cnt, v_int_cnt,
        jsonb_build_object(
          'reason', 'Removed synthetic search telemetry from non-demo website',
          'archived_gsc_daily', v_gsc_cnt,
          'archived_gsc_query_daily', v_q_cnt,
          'archived_ga4_daily', v_ga4_cnt,
          'disabled_demo_integrations', v_int_cnt
        )
      );
    END IF;
  END LOOP;
END $$;

-- 4. Editable AI referral detection regex rules (global defaults + optional per-client overrides)
CREATE TABLE IF NOT EXISTS ai_referral_rules (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  client_id uuid REFERENCES clients(id) ON DELETE CASCADE,
  engine text NOT NULL,
  pattern text NOT NULL,
  is_enabled boolean NOT NULL DEFAULT true,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_ai_referral_rules_global_engine
  ON ai_referral_rules (engine) WHERE client_id IS NULL;

CREATE UNIQUE INDEX IF NOT EXISTS uq_ai_referral_rules_client_engine
  ON ai_referral_rules (client_id, engine) WHERE client_id IS NOT NULL;

ALTER TABLE ai_referral_rules ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS tenant_access ON ai_referral_rules;
CREATE POLICY tenant_access ON ai_referral_rules
  USING (client_id IS NULL OR has_client_access(client_id))
  WITH CHECK (client_id IS NOT NULL AND has_client_access(client_id));

INSERT INTO ai_referral_rules (client_id, engine, pattern, is_enabled)
VALUES
  (NULL, 'chatgpt', '(chatgpt\.com|chat\.openai\.com|ios\.chatgpt\.com|android\.chatgpt\.com)', true),
  (NULL, 'perplexity', '(perplexity\.ai|pplx\.ai)', true),
  (NULL, 'gemini', '(gemini\.google\.com|bard\.google\.com)', true),
  (NULL, 'claude', '(claude\.ai)', true),
  (NULL, 'grok', '(grok\.com|x\.ai)', true),
  (NULL, 'copilot', '(copilot\.microsoft\.com|bing\.com/chat)', true),
  (NULL, 'you', '(you\.com)', true)
ON CONFLICT DO NOTHING;

-- 5. Computed AI referral attribution view driven by ai_referral_rules + ga4_daily
CREATE OR REPLACE VIEW ai_referral_daily AS
SELECT
  ga.client_id,
  ga.day,
  matched.engine,
  ga.source,
  ga.medium,
  ga.sessions,
  ga.engaged_sessions,
  ga.conversions,
  ga.is_synthetic
FROM ga4_daily ga
JOIN LATERAL (
  SELECT r.engine
  FROM ai_referral_rules r
  WHERE r.is_enabled = true
    AND (r.client_id = ga.client_id OR r.client_id IS NULL)
    AND COALESCE(ga.source, '') ~* r.pattern
  ORDER BY (r.client_id IS NOT NULL) DESC, r.engine ASC
  LIMIT 1
) matched ON true;
