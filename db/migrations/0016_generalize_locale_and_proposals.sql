-- Migration 0016: Generalize per-website locale (country, language, city, currency)
-- and add propose-only onboarding + multi-source candidate competitor discovery tables.

ALTER TABLE clients
  ADD COLUMN IF NOT EXISTS language text NOT NULL DEFAULT 'en',
  ADD COLUMN IF NOT EXISTS city text,
  ADD COLUMN IF NOT EXISTS currency text NOT NULL DEFAULT 'USD';

ALTER TABLE clients ALTER COLUMN country SET DEFAULT 'US';
ALTER TABLE answers ALTER COLUMN geo SET DEFAULT 'US';

CREATE TABLE IF NOT EXISTS onboarding_proposals (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  client_id uuid NOT NULL REFERENCES clients(id) ON DELETE CASCADE,
  proposal_type text NOT NULL CHECK (proposal_type IN ('brand_profile', 'persona', 'proof_point', 'competitor')),
  payload jsonb NOT NULL DEFAULT '{}'::jsonb,
  source_url text,
  confidence numeric(4,3) NOT NULL DEFAULT 0.600,
  status text NOT NULL DEFAULT 'proposed' CHECK (status IN ('proposed', 'approved', 'rejected')),
  created_at timestamptz NOT NULL DEFAULT now(),
  reviewed_at timestamptz
);

CREATE INDEX IF NOT EXISTS ix_onboarding_proposals_client_status
  ON onboarding_proposals (client_id, status, proposal_type);

CREATE TABLE IF NOT EXISTS competitor_candidates (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  client_id uuid NOT NULL REFERENCES clients(id) ON DELETE CASCADE,
  name text NOT NULL,
  domain text,
  source_type text NOT NULL CHECK (source_type IN ('answer_citations', 'site_comparison', 'operator', 'onboarding_crawl')),
  source_url text,
  confidence numeric(4,3) NOT NULL DEFAULT 0.500,
  evidence jsonb NOT NULL DEFAULT '{}'::jsonb,
  status text NOT NULL DEFAULT 'proposed' CHECK (status IN ('proposed', 'approved', 'rejected')),
  created_at timestamptz NOT NULL DEFAULT now(),
  reviewed_at timestamptz
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_competitor_candidates_client_name
  ON competitor_candidates (client_id, lower(name));
