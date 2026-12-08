-- Truvan Lite core schema: multi-tenant, RLS-isolated, versioned, with a tamper-evident audit log.

-- App role: NOT a superuser and cannot bypass RLS. The API connects as this role only.
DO $$ BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'truvan_app') THEN
    CREATE ROLE truvan_app LOGIN PASSWORD 'truvan_app' NOSUPERUSER NOBYPASSRLS;
  END IF;
END $$;

-- The tenant for the current transaction. Set by the API via SET LOCAL / set_config(..., true).
-- Unset or empty -> NULL -> every policy matches nothing (fail closed).
CREATE FUNCTION current_tenant() RETURNS uuid LANGUAGE sql STABLE AS
$$ SELECT nullif(current_setting('app.tenant_id', true), '')::uuid $$;

CREATE TABLE tenants (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  slug text UNIQUE NOT NULL,
  name text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE users (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  email text UNIQUE NOT NULL,
  password_hash text NOT NULL,
  role text NOT NULL CHECK (role IN ('admin', 'consultant', 'client_viewer')),
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE documents (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  filename text NOT NULL,
  kind text NOT NULL DEFAULT 'unknown',            -- policy | register | other
  sha256 text,
  status text NOT NULL DEFAULT 'uploaded',         -- uploaded | parsing | extracted | failed
  uploaded_by uuid REFERENCES users(id),
  trace_id text,
  created_at timestamptz NOT NULL DEFAULT now()
);

-- A logical AI system; its content lives in immutable versions.
CREATE TABLE ai_systems (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  external_key text NOT NULL,                      -- stable key used to match across sources
  current_version int NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, external_key)
);

CREATE TABLE ai_system_versions (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  system_id uuid NOT NULL REFERENCES ai_systems(id),
  version int NOT NULL,
  data jsonb NOT NULL,                             -- normalised record (name, owner, risk tier, ...)
  source text NOT NULL,                            -- document | register | github | manual
  source_ref text,                                 -- document id / repo / etc.
  confidence numeric(4,3),
  created_by uuid REFERENCES users(id),
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (system_id, version)
);

CREATE TABLE findings (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  system_id uuid REFERENCES ai_systems(id),
  document_id uuid REFERENCES documents(id),
  rule_id text NOT NULL,
  origin text NOT NULL CHECK (origin IN ('rule', 'llm')),
  severity text NOT NULL CHECK (severity IN ('low', 'medium', 'high')),
  confidence numeric(4,3) NOT NULL,
  message text NOT NULL,
  evidence jsonb,                                  -- {document_id, page, quote}
  trace_id text,
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE review_items (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  finding_id uuid NOT NULL REFERENCES findings(id),
  status text NOT NULL DEFAULT 'pending'
    CHECK (status IN ('pending', 'approved', 'rejected', 'edited', 'escalated', 'auto_accepted')),
  escalation_level int NOT NULL DEFAULT 0,
  assignee uuid REFERENCES users(id),
  decided_by uuid REFERENCES users(id),
  decided_at timestamptz,
  decision_reason text,
  trace_id text,
  created_at timestamptz NOT NULL DEFAULT now()
);

-- Event outbox doubling as a simple job queue (worker uses FOR UPDATE SKIP LOCKED).
CREATE TABLE events (
  id bigserial PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  type text NOT NULL,
  payload jsonb NOT NULL DEFAULT '{}',
  trace_context text,                              -- W3C traceparent, so worker spans join the request trace
  status text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'processing', 'done', 'failed')),
  attempts int NOT NULL DEFAULT 0,
  run_after timestamptz NOT NULL DEFAULT now(),
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX events_queue_idx ON events (run_after) WHERE status = 'pending';

CREATE TABLE audit_log (
  id bigserial PRIMARY KEY,
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  actor_id uuid,
  action text NOT NULL,
  entity_type text NOT NULL,
  entity_id text,
  before_state jsonb,
  after_state jsonb,
  reason text,
  trace_id text,
  prev_hash text NOT NULL,
  hash text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX audit_log_tenant_idx ON audit_log (tenant_id, id);

-- ---------- Row-level security: every tenant table is isolated ----------
ALTER TABLE tenants ENABLE ROW LEVEL SECURITY;
ALTER TABLE tenants FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON tenants
  USING (id = current_tenant()) WITH CHECK (id = current_tenant());

DO $$ DECLARE t text; BEGIN
  FOREACH t IN ARRAY ARRAY['users', 'documents', 'ai_systems', 'ai_system_versions',
                           'findings', 'review_items', 'events', 'audit_log'] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
    EXECUTE format('CREATE POLICY tenant_isolation ON %I USING (tenant_id = current_tenant()) '
                   'WITH CHECK (tenant_id = current_tenant())', t);
  END LOOP;
END $$;

-- Login happens before a tenant is known, so it goes through one narrow SECURITY DEFINER lookup.
CREATE FUNCTION auth_lookup_user(p_email text)
RETURNS TABLE (id uuid, tenant_id uuid, email text, password_hash text, role text)
LANGUAGE sql SECURITY DEFINER SET search_path = public AS
$$ SELECT u.id, u.tenant_id, u.email, u.password_hash, u.role FROM users u WHERE lower(u.email) = lower(p_email) $$;
REVOKE ALL ON FUNCTION auth_lookup_user(text) FROM PUBLIC;

-- ---------- Append-only enforcement ----------
CREATE FUNCTION block_mutation() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  RAISE EXCEPTION '% is append-only: % is not allowed', TG_TABLE_NAME, TG_OP;
END $$;

CREATE TRIGGER audit_block_mutation BEFORE UPDATE OR DELETE ON audit_log
  FOR EACH ROW EXECUTE FUNCTION block_mutation();
CREATE TRIGGER audit_block_truncate BEFORE TRUNCATE ON audit_log
  FOR EACH STATEMENT EXECUTE FUNCTION block_mutation();
CREATE TRIGGER versions_block_mutation BEFORE UPDATE OR DELETE ON ai_system_versions
  FOR EACH ROW EXECUTE FUNCTION block_mutation();

-- ---------- Tamper-evident hash chain (per tenant) ----------
CREATE FUNCTION audit_compute_hash(
  p_prev text, p_tenant uuid, p_actor uuid, p_action text, p_etype text, p_eid text,
  p_before jsonb, p_after jsonb, p_reason text, p_at timestamptz
) RETURNS text LANGUAGE sql IMMUTABLE AS $$
  SELECT encode(sha256(convert_to(concat_ws('|',
    p_prev, p_tenant::text, coalesce(p_actor::text, ''), p_action, p_etype, coalesce(p_eid, ''),
    coalesce(p_before::text, ''), coalesce(p_after::text, ''), coalesce(p_reason, ''),
    to_char(p_at AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS.US')
  ), 'utf8')), 'hex')
$$;

CREATE FUNCTION audit_chain() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE prev text;
BEGIN
  PERFORM pg_advisory_xact_lock(hashtext(NEW.tenant_id::text));   -- serialise writers per tenant
  SELECT a.hash INTO prev FROM audit_log a WHERE a.tenant_id = NEW.tenant_id ORDER BY a.id DESC LIMIT 1;
  NEW.prev_hash := coalesce(prev, repeat('0', 64));
  NEW.hash := audit_compute_hash(NEW.prev_hash, NEW.tenant_id, NEW.actor_id, NEW.action,
                                 NEW.entity_type, NEW.entity_id, NEW.before_state, NEW.after_state,
                                 NEW.reason, NEW.created_at);
  RETURN NEW;
END $$;

CREATE TRIGGER audit_set_chain BEFORE INSERT ON audit_log
  FOR EACH ROW EXECUTE FUNCTION audit_chain();

-- Recompute the chain for the current tenant; returns the first broken row id, if any.
CREATE FUNCTION audit_verify() RETURNS TABLE (ok boolean, first_bad_id bigint, checked bigint)
LANGUAGE plpgsql AS $$
DECLARE r record; prev text := repeat('0', 64); n bigint := 0;
BEGIN
  FOR r IN SELECT * FROM audit_log a WHERE a.tenant_id = current_tenant() ORDER BY a.id LOOP
    IF r.prev_hash <> prev OR r.hash <> audit_compute_hash(
         r.prev_hash, r.tenant_id, r.actor_id, r.action, r.entity_type, r.entity_id,
         r.before_state, r.after_state, r.reason, r.created_at) THEN
      ok := false; first_bad_id := r.id; checked := n; RETURN NEXT; RETURN;
    END IF;
    prev := r.hash; n := n + 1;
  END LOOP;
  ok := true; first_bad_id := NULL; checked := n; RETURN NEXT;
END $$;

-- ---------- Least-privilege grants for the app role ----------
GRANT USAGE ON SCHEMA public TO truvan_app;
GRANT SELECT ON tenants TO truvan_app;
GRANT SELECT, INSERT, UPDATE ON users, documents, ai_systems, findings, review_items, events TO truvan_app;
GRANT SELECT, INSERT ON ai_system_versions, audit_log TO truvan_app;   -- no UPDATE/DELETE, by grant and by trigger
GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO truvan_app;
GRANT EXECUTE ON FUNCTION auth_lookup_user(text), audit_verify(), current_tenant() TO truvan_app;
