-- Migration 0012: Competitive Moat Features (M11)
-- 1. Query fan-out capture on answers (answers.search_queries)
-- 2. Brand accuracy & hallucination detection on brand_mentions
-- 3. Live AI crawler telemetry from Edge worker (edge_bot_hits)

ALTER TABLE answers
  ADD COLUMN IF NOT EXISTS search_queries jsonb NOT NULL DEFAULT '[]'::jsonb;

ALTER TABLE brand_mentions
  ADD COLUMN IF NOT EXISTS hallucination_flags jsonb NOT NULL DEFAULT '[]'::jsonb,
  ADD COLUMN IF NOT EXISTS accuracy_status text NOT NULL DEFAULT 'unverified';

CREATE TABLE IF NOT EXISTS edge_bot_hits (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  client_id uuid NOT NULL REFERENCES clients ON DELETE CASCADE,
  bot_name text NOT NULL,
  path text NOT NULL,
  user_agent text,
  status_code int NOT NULL DEFAULT 200,
  cache_hit boolean NOT NULL DEFAULT false,
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_edge_bot_hits_client_time
  ON edge_bot_hits (client_id, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_edge_bot_hits_client_bot
  ON edge_bot_hits (client_id, bot_name);

ALTER TABLE edge_bot_hits ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS tenant_access ON edge_bot_hits;
CREATE POLICY tenant_access ON edge_bot_hits
  USING (has_client_access(client_id)) WITH CHECK (has_client_access(client_id));
