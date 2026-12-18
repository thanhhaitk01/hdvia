-- QA-only migration candidate. No grants, data import or runtime cutover.
-- Index historical scope candidates; the lookup must still honor the
-- authoritative current revision, including permanent withdrawals.
CREATE INDEX IF NOT EXISTS claim_revision_scope_lookup_idx
ON hdvia_knowledge.claim_revision
((payload->>'entity_id'), (payload->>'topic_id'), claim_id, revision DESC);

-- Reviewed edge candidates, incrementally maintained by PostgreSQL.
CREATE INDEX IF NOT EXISTS claim_revision_relation_links_idx
ON hdvia_knowledge.claim_revision USING gin ((payload->'relation_links') jsonb_path_ops);
