-- Document processing results. The original file stays on local disk (the client's environment);
-- the database only holds the REDACTED extraction and counts, never raw text or PII.
ALTER TABLE documents
  ADD COLUMN extraction jsonb,
  ADD COLUMN redaction_stats jsonb,
  ADD COLUMN stored_path text,
  ADD COLUMN size_bytes integer,
  ADD COLUMN error text,
  ADD COLUMN processed_at timestamptz;
