-- Findings are de-duplicated by a content fingerprint, so re-running the checker never creates duplicates,
-- and a finding whose condition no longer holds can be marked 'superseded' instead of lingering.
ALTER TABLE findings
  ADD COLUMN fingerprint text,
  ADD COLUMN conflict boolean NOT NULL DEFAULT false,   -- sources disagree -> a human must look
  ADD COLUMN requirement jsonb;                         -- the policy requirement this finding is based on
CREATE UNIQUE INDEX findings_fingerprint_idx ON findings (tenant_id, fingerprint);

ALTER TABLE review_items
  ADD COLUMN routing_reason text,                       -- why the router chose this status/level
  ADD COLUMN edited_value jsonb;                        -- what a reviewer changed on 'edit'

ALTER TABLE review_items DROP CONSTRAINT IF EXISTS review_items_status_check;
ALTER TABLE review_items ADD CONSTRAINT review_items_status_check
  CHECK (status IN ('pending', 'approved', 'rejected', 'edited', 'escalated', 'auto_accepted', 'superseded'));
CREATE INDEX review_items_open_idx ON review_items (status) WHERE status IN ('pending', 'escalated');
