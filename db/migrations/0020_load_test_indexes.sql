-- Milestone 5: Load-test & observability query indexes
-- Additive CONCURRENTLY-safe style indexes (run outside concurrent locks via migrate.py).

CREATE INDEX IF NOT EXISTS idx_answers_client_run_day_status
  ON answers (client_id, run_day, status)
  WHERE run_day IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_answers_collected_status
  ON answers (collected_at DESC, status)
  WHERE collected_at IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_answers_batch_id
  ON answers (batch_id)
  WHERE batch_id IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_gaps_client_status
  ON gaps (client_id, status);

CREATE INDEX IF NOT EXISTS idx_brand_mentions_client_entity
  ON brand_mentions (client_id, entity_kind, answer_id);

CREATE INDEX IF NOT EXISTS idx_collection_batches_status_day
  ON collection_batches (status, scheduled_for DESC);

CREATE INDEX IF NOT EXISTS idx_integrations_client_status
  ON integrations (client_id, status);
