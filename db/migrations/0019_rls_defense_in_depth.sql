-- Migration 0019: Defense-in-depth non-bypass DB role and complete RLS policy coverage.

DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'footnote_app') THEN
    CREATE ROLE footnote_app NOLOGIN NOSUPERUSER NOCREATEROLE NOBYPASSRLS;
  END IF;
END $$;

GRANT USAGE ON SCHEMA public TO footnote_app;
GRANT USAGE ON SCHEMA auth TO footnote_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO footnote_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO footnote_app;
GRANT SELECT, INSERT, UPDATE ON auth.users TO footnote_app;

-- Ensure every base/partitioned tenant-scoped client_id table enforces RLS.
DO $$
DECLARE r record;
BEGIN
  FOR r IN
    SELECT DISTINCT c.relname AS table_name
    FROM pg_class c
    JOIN pg_namespace n ON n.oid = c.relnamespace
    JOIN pg_attribute a ON a.attrelid = c.oid
    WHERE n.nspname = 'public'
      AND c.relkind IN ('r', 'p')
      AND c.relispartition = false
      AND a.attname = 'client_id'
      AND NOT a.attisdropped
      AND c.relname NOT IN ('clients')
  LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', r.table_name);
    EXECUTE format('DROP POLICY IF EXISTS tenant_access ON %I', r.table_name);
    EXECUTE format(
      'CREATE POLICY tenant_access ON %I USING (has_client_access(client_id)) WITH CHECK (has_client_access(client_id))',
      r.table_name
    );
  END LOOP;
END $$;

-- Ensure views respect underlying RLS of the querying role rather than view owner.
DO $$
BEGIN
  IF EXISTS (
    SELECT 1 FROM pg_class c
    JOIN pg_namespace n ON n.oid = c.relnamespace
    WHERE n.nspname = 'public' AND c.relname = 'ai_referral_daily' AND c.relkind = 'v'
  ) THEN
    ALTER VIEW public.ai_referral_daily SET (security_invoker = true);
  END IF;
END $$;

-- Scope user_invitations by org_id for org members.
ALTER TABLE user_invitations ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS org_invitations_access ON user_invitations;
CREATE POLICY org_invitations_access ON user_invitations
  USING (
    EXISTS (
      SELECT 1 FROM org_members m
      WHERE m.org_id = user_invitations.org_id AND m.user_id = auth.uid()
    )
  )
  WITH CHECK (
    EXISTS (
      SELECT 1 FROM org_members m
      WHERE m.org_id = user_invitations.org_id AND m.user_id = auth.uid()
    )
  );
