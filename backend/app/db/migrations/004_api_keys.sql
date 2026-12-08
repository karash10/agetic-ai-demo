-- Ingest API keys for the monitoring SDK and connectors. Only a SHA-256 hash is stored; the plaintext key is
-- shown once at creation. Keys are tenant-scoped and revocable. Lookup happens before a tenant is known, so it
-- goes through one narrow SECURITY DEFINER function (same pattern as login).
CREATE TABLE api_keys (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id uuid NOT NULL REFERENCES tenants(id),
  name text NOT NULL,
  prefix text NOT NULL,                 -- first chars, so people can tell keys apart without seeing them
  key_hash text NOT NULL UNIQUE,
  created_by uuid REFERENCES users(id),
  created_at timestamptz NOT NULL DEFAULT now(),
  revoked_at timestamptz,
  last_used_at timestamptz
);
ALTER TABLE api_keys ENABLE ROW LEVEL SECURITY;
ALTER TABLE api_keys FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON api_keys
  USING (tenant_id = current_tenant()) WITH CHECK (tenant_id = current_tenant());

CREATE FUNCTION auth_lookup_key(p_hash text) RETURNS TABLE (id uuid, tenant_id uuid)
LANGUAGE sql SECURITY DEFINER SET search_path = public AS
$$ SELECT k.id, k.tenant_id FROM api_keys k WHERE k.key_hash = p_hash AND k.revoked_at IS NULL $$;
REVOKE ALL ON FUNCTION auth_lookup_key(text) FROM PUBLIC;

GRANT SELECT, INSERT, UPDATE ON api_keys TO truvan_app;
GRANT EXECUTE ON FUNCTION auth_lookup_key(text) TO truvan_app;
