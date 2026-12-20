-- Staging migration for a shared PostgreSQL/Neon knowledge ledger.
-- The web runtime still uses the reviewed file snapshot until an approved cutover.
CREATE SCHEMA IF NOT EXISTS hdvia_knowledge;

CREATE TABLE IF NOT EXISTS hdvia_knowledge.claim_revision (
    claim_id text NOT NULL CHECK (length(claim_id) BETWEEN 1 AND 160),
    revision integer NOT NULL CHECK (revision > 0),
    payload jsonb NOT NULL CHECK (jsonb_typeof(payload) = 'object'),
    PRIMARY KEY (claim_id, revision),
    CHECK (payload ? 'status' AND payload->>'status' IS NOT NULL)
);

CREATE TABLE IF NOT EXISTS hdvia_knowledge.ledger_version (
    singleton boolean PRIMARY KEY CHECK (singleton),
    generation bigint NOT NULL CHECK (generation >= 0)
);
INSERT INTO hdvia_knowledge.ledger_version VALUES (true, 0) ON CONFLICT DO NOTHING;

CREATE OR REPLACE VIEW hdvia_knowledge.current_claim AS
SELECT DISTINCT ON (claim_id) claim_id, revision, payload
FROM hdvia_knowledge.claim_revision
ORDER BY claim_id, revision DESC;

CREATE OR REPLACE FUNCTION hdvia_knowledge.append_revision(
    p_claim_id text, p_expected_revision integer, p_payload jsonb
) RETURNS text
LANGUAGE plpgsql
SET search_path = pg_catalog
AS $$
DECLARE
    latest hdvia_knowledge.claim_revision%ROWTYPE;
BEGIN
    IF p_expected_revision IS NULL OR p_expected_revision < 0 OR
       p_payload IS NULL OR jsonb_typeof(p_payload) <> 'object' OR
       p_payload->>'status' IS NULL OR p_payload ? 'knowledge_id' OR p_payload ? 'revision' THEN
        RAISE EXCEPTION 'Invalid knowledge revision';
    END IF;
    -- A transactional lock works across instances and connection pools.
    PERFORM pg_advisory_xact_lock(hashtextextended('hdvia.knowledge:' || p_claim_id, 0));
    SELECT * INTO latest FROM hdvia_knowledge.claim_revision
    WHERE claim_id = p_claim_id ORDER BY revision DESC LIMIT 1;
    IF latest.revision = p_expected_revision + 1 AND latest.payload = p_payload THEN
        RETURN 'ALREADY_CURRENT';
    END IF;
    IF coalesce(latest.revision, 0) <> p_expected_revision THEN
        RETURN 'STALE_REVISION';
    END IF;
    IF latest.payload->>'status' = 'REVOKED' AND p_payload->>'status' <> 'REVOKED' THEN
        RETURN 'REVOKED_REQUIRES_REVIEW';
    END IF;
    INSERT INTO hdvia_knowledge.claim_revision (claim_id, revision, payload)
    VALUES (p_claim_id, p_expected_revision + 1, p_payload);
    UPDATE hdvia_knowledge.ledger_version SET generation = generation + 1 WHERE singleton;
    RETURN 'STAGED'; -- A caller can acknowledge durability only after commit.
END;
$$;

REVOKE ALL ON SCHEMA hdvia_knowledge FROM PUBLIC;
REVOKE ALL ON ALL TABLES IN SCHEMA hdvia_knowledge FROM PUBLIC;
REVOKE ALL ON FUNCTION hdvia_knowledge.append_revision(text, integer, jsonb) FROM PUBLIC;
