-- Migration 0015: Engine health probes (minimal live engine-check receipts & availability)
-- Tracks explicit live probe outcomes ("Engine check" action) separately from
-- historical collection failures so previews never mark engines "no credits" from
-- stale failed runs alone and automatically recover on probe or run success.

CREATE TABLE IF NOT EXISTS engine_health_probes (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  engine text NOT NULL,
  status text NOT NULL CHECK (status IN ('ok', 'no_credits', 'missing_key', 'error')),
  model_label text,
  error text,
  latency_ms int,
  probed_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS ix_engine_health_probes_eng_ts
  ON engine_health_probes (engine, probed_at DESC);
