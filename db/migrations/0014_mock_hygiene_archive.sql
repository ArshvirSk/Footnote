-- Migration 0014: Mock data hygiene & soft-archival for non-demo websites
-- Never silently deletes: moves simulated (-mock) answers, citations, mentions,
-- daily_metrics, and gaps derived solely from simulated runs on is_demo = false
-- clients into archive tables, keeping mock rows only on demo clients (is_demo = true),
-- recomputes daily_metrics from real succeeded non-mock runs only, and persists
-- structured receipts in archived_mock_receipts and audit_log.

CREATE TABLE IF NOT EXISTS archived_mock_answers (LIKE answers INCLUDING DEFAULTS);
ALTER TABLE archived_mock_answers
  ADD COLUMN IF NOT EXISTS archived_at timestamptz NOT NULL DEFAULT now(),
  ADD COLUMN IF NOT EXISTS archive_reason text;

CREATE TABLE IF NOT EXISTS archived_mock_answer_citations (LIKE answer_citations INCLUDING DEFAULTS);
ALTER TABLE archived_mock_answer_citations
  ADD COLUMN IF NOT EXISTS archived_at timestamptz NOT NULL DEFAULT now();

CREATE TABLE IF NOT EXISTS archived_mock_brand_mentions (LIKE brand_mentions INCLUDING DEFAULTS);
ALTER TABLE archived_mock_brand_mentions
  ADD COLUMN IF NOT EXISTS archived_at timestamptz NOT NULL DEFAULT now();

CREATE TABLE IF NOT EXISTS archived_mock_daily_metrics (LIKE daily_metrics INCLUDING DEFAULTS);
ALTER TABLE archived_mock_daily_metrics
  ADD COLUMN IF NOT EXISTS archived_at timestamptz NOT NULL DEFAULT now();

CREATE TABLE IF NOT EXISTS archived_mock_gaps (LIKE gaps INCLUDING DEFAULTS);
ALTER TABLE archived_mock_gaps
  ADD COLUMN IF NOT EXISTS archived_at timestamptz NOT NULL DEFAULT now();

CREATE TABLE IF NOT EXISTS archived_mock_receipts (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  client_id uuid NOT NULL REFERENCES clients(id) ON DELETE CASCADE,
  archived_answers int NOT NULL DEFAULT 0,
  archived_citations int NOT NULL DEFAULT 0,
  archived_mentions int NOT NULL DEFAULT 0,
  archived_daily_metrics int NOT NULL DEFAULT 0,
  archived_gaps int NOT NULL DEFAULT 0,
  recomputed_daily_metrics int NOT NULL DEFAULT 0,
  summary jsonb NOT NULL DEFAULT '{}'::jsonb,
  executed_at timestamptz NOT NULL DEFAULT now()
);

DO $$
DECLARE
  v_client RECORD;
  v_mock_ids uuid[];
  v_ans_cnt int := 0;
  v_cite_cnt int := 0;
  v_ment_cnt int := 0;
  v_dm_cnt int := 0;
  v_gap_cnt int := 0;
  v_recomp_cnt int := 0;
  v_summary jsonb;
BEGIN
  FOR v_client IN
    SELECT DISTINCT c.id, c.org_id, c.name
    FROM clients c
    JOIN answers a ON a.client_id = c.id
    WHERE c.is_demo = false
      AND (
        COALESCE(a.model_label, '') LIKE '%-mock'
        OR COALESCE((a.raw_json->>'mock')::boolean, false) = true
        OR a.mode::text = 'mock'
      )
  LOOP
    SELECT array_agg(a.id)
    INTO v_mock_ids
    FROM answers a
    WHERE a.client_id = v_client.id
      AND (
        COALESCE(a.model_label, '') LIKE '%-mock'
        OR COALESCE((a.raw_json->>'mock')::boolean, false) = true
        OR a.mode::text = 'mock'
      );

    IF v_mock_ids IS NULL OR array_length(v_mock_ids, 1) IS NULL THEN
      CONTINUE;
    END IF;

    -- 1. Archive dependent citations & mentions before removing mock answers
    INSERT INTO archived_mock_answer_citations
    SELECT ac.*, now()
    FROM answer_citations ac
    WHERE ac.answer_id = ANY(v_mock_ids);
    GET DIAGNOSTICS v_cite_cnt = ROW_COUNT;

    INSERT INTO archived_mock_brand_mentions
    SELECT bm.*, now()
    FROM brand_mentions bm
    WHERE bm.answer_id = ANY(v_mock_ids);
    GET DIAGNOSTICS v_ment_cnt = ROW_COUNT;

    -- 2. Archive mock answers and remove them from active non-demo answers
    INSERT INTO archived_mock_answers
    SELECT a.*, now(), 'mock_hygiene_non_demo_archive'
    FROM answers a
    WHERE a.id = ANY(v_mock_ids);
    GET DIAGNOSTICS v_ans_cnt = ROW_COUNT;

    DELETE FROM answers WHERE id = ANY(v_mock_ids);

    -- 3. Archive non-demo gaps derived without any real succeeded non-mock answer
    INSERT INTO archived_mock_gaps
    SELECT g.*, now()
    FROM gaps g
    WHERE g.client_id = v_client.id
      AND NOT EXISTS (
        SELECT 1 FROM answers a
        WHERE a.client_id = v_client.id
          AND a.prompt_id = g.prompt_id
          AND a.status = 'succeeded'
          AND COALESCE(a.model_label, '') NOT LIKE '%-mock'
          AND COALESCE((a.raw_json->>'mock')::boolean, false) = false
          AND a.mode::text != 'mock'
      );
    GET DIAGNOSTICS v_gap_cnt = ROW_COUNT;

    DELETE FROM gaps g
    WHERE g.client_id = v_client.id
      AND NOT EXISTS (
        SELECT 1 FROM answers a
        WHERE a.client_id = v_client.id
          AND a.prompt_id = g.prompt_id
          AND a.status = 'succeeded'
          AND COALESCE(a.model_label, '') NOT LIKE '%-mock'
          AND COALESCE((a.raw_json->>'mock')::boolean, false) = false
          AND a.mode::text != 'mock'
      );

    -- 4. Archive old daily_metrics and recompute strictly from real succeeded runs
    INSERT INTO archived_mock_daily_metrics
    SELECT dm.*, now()
    FROM daily_metrics dm
    WHERE dm.client_id = v_client.id;
    GET DIAGNOSTICS v_dm_cnt = ROW_COUNT;

    DELETE FROM daily_metrics WHERE client_id = v_client.id;
    DELETE FROM domain_citation_daily WHERE client_id = v_client.id;

    WITH real_answers AS (
      SELECT a.*,
             COALESCE(a.run_day, (a.collected_at AT TIME ZONE 'UTC')::date) AS eff_day
      FROM answers a
      WHERE a.client_id = v_client.id
        AND a.status = 'succeeded'
        AND COALESCE(a.model_label, '') NOT LIKE '%-mock'
        AND COALESCE((a.raw_json->>'mock')::boolean, false) = false
        AND a.mode::text != 'mock'
        AND (a.run_day IS NOT NULL OR a.collected_at IS NOT NULL)
    ),
    runs AS (
      SELECT a.client_id, a.eff_day AS day, a.prompt_id, a.engine,
             COUNT(*) AS runs,
             COUNT(*) FILTER (WHERE EXISTS (
               SELECT 1 FROM brand_mentions bm
               WHERE bm.answer_id = a.id AND bm.entity_kind = 'brand'
             )) AS mentioned
      FROM real_answers a
      GROUP BY 1, 2, 3, 4
    ),
    mention_stats AS (
      SELECT a.client_id, a.eff_day AS day, a.engine,
             COUNT(*) AS mentions,
             COUNT(*) FILTER (WHERE bm.linked) AS linked,
             AVG(CASE bm.sentiment WHEN 'positive' THEN 1.0
                     WHEN 'mixed' THEN 0.5
                     WHEN 'negative' THEN -1.0
                     ELSE 0.0 END) AS avg_sentiment
      FROM brand_mentions bm
      JOIN real_answers a ON a.id = bm.answer_id
      WHERE bm.entity_kind = 'brand'
      GROUP BY 1, 2, 3
    ),
    voice AS (
      SELECT a.client_id, a.eff_day AS day, a.engine,
             COUNT(*) FILTER (WHERE bm.entity_kind = 'brand') AS brand,
             COUNT(*) FILTER (WHERE bm.entity_kind = 'competitor') AS competitor
      FROM brand_mentions bm
      JOIN real_answers a ON a.id = bm.answer_id
      GROUP BY 1, 2, 3
    ),
    cites AS (
      SELECT a.client_id, a.eff_day AS day, a.engine,
             COUNT(*) AS total,
             COUNT(*) FILTER (WHERE ac.is_brand_owned) AS brand
      FROM answer_citations ac
      JOIN real_answers a ON a.id = ac.answer_id
      GROUP BY 1, 2, 3
    )
    INSERT INTO daily_metrics (
      client_id, day, engine, prompts_tracked, prompts_visible,
      mention_rate, linked_rate, brand_citations, total_citations,
      citation_share, share_of_voice, avg_sentiment
    )
    SELECT
      r.client_id, r.day, r.engine,
      COUNT(*)::int,
      COUNT(*) FILTER (WHERE r.mentioned * 2 >= r.runs)::int,
      COALESCE(SUM(r.mentioned)::numeric / NULLIF(SUM(r.runs), 0), 0),
      COALESCE(ms.linked::numeric / NULLIF(ms.mentions, 0), 0),
      COALESCE(ct.brand, 0),
      COALESCE(ct.total, 0),
      COALESCE(ct.brand::numeric / NULLIF(ct.total, 0), 0),
      COALESCE(v.brand::numeric / NULLIF(v.brand + v.competitor, 0), 0),
      COALESCE(ms.avg_sentiment, 0)
    FROM runs r
    LEFT JOIN mention_stats ms ON ms.client_id = r.client_id AND ms.day = r.day AND ms.engine = r.engine
    LEFT JOIN voice v ON v.client_id = r.client_id AND v.day = r.day AND v.engine = r.engine
    LEFT JOIN cites ct ON ct.client_id = r.client_id AND ct.day = r.day AND ct.engine = r.engine
    GROUP BY r.client_id, r.day, r.engine,
             ms.linked, ms.mentions, ms.avg_sentiment,
             v.brand, v.competitor, ct.brand, ct.total;
    GET DIAGNOSTICS v_recomp_cnt = ROW_COUNT;

    INSERT INTO domain_citation_daily (client_id, day, domain_id, citations, is_brand)
    SELECT a.client_id,
           COALESCE(a.run_day, (a.collected_at AT TIME ZONE 'UTC')::date),
           ac.domain_id,
           COUNT(*)::int,
           BOOL_OR(ac.is_brand_owned)
    FROM answer_citations ac
    JOIN answers a ON a.id = ac.answer_id
    WHERE a.client_id = v_client.id
      AND a.status = 'succeeded'
      AND ac.domain_id IS NOT NULL
      AND (a.run_day IS NOT NULL OR a.collected_at IS NOT NULL)
    GROUP BY 1, 2, 3
    ON CONFLICT (client_id, day, domain_id) DO UPDATE SET
      citations = EXCLUDED.citations,
      is_brand = EXCLUDED.is_brand;

    v_summary := jsonb_build_object(
      'client_name', v_client.name,
      'reason', 'Soft-archived simulated (-mock) collection rows from non-demo website and recomputed daily_metrics from real runs only.',
      'archived_answers', v_ans_cnt,
      'archived_citations', v_cite_cnt,
      'archived_mentions', v_ment_cnt,
      'archived_daily_metrics', v_dm_cnt,
      'archived_gaps', v_gap_cnt,
      'recomputed_daily_metrics', v_recomp_cnt
    );

    INSERT INTO archived_mock_receipts (
      client_id, archived_answers, archived_citations, archived_mentions,
      archived_daily_metrics, archived_gaps, recomputed_daily_metrics, summary
    ) VALUES (
      v_client.id, v_ans_cnt, v_cite_cnt, v_ment_cnt,
      v_dm_cnt, v_gap_cnt, v_recomp_cnt, v_summary
    );

    INSERT INTO audit_log (org_id, action, entity, entity_id, meta)
    VALUES (
      v_client.org_id,
      'data_hygiene.mock_archived',
      'client',
      v_client.id,
      jsonb_build_object(
        'client_id', v_client.id::text,
        'client_name', v_client.name,
        'counts', jsonb_build_object(
          'archived_answers', v_ans_cnt,
          'archived_citations', v_cite_cnt,
          'archived_mentions', v_ment_cnt,
          'archived_daily_metrics', v_dm_cnt,
          'archived_gaps', v_gap_cnt,
          'recomputed_daily_metrics', v_recomp_cnt
        )
      )
    );
  END LOOP;
END $$;
