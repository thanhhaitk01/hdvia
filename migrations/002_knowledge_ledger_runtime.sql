-- Apply after 001 on the isolated database. The operator imports reviewed history
-- before marking the ledger ready. Runtime credentials cannot initialize it.
ALTER TABLE hdvia_knowledge.ledger_version
    ADD COLUMN IF NOT EXISTS epoch uuid NOT NULL DEFAULT gen_random_uuid(),
    ADD COLUMN IF NOT EXISTS ready boolean NOT NULL DEFAULT false;

CREATE OR REPLACE VIEW hdvia_knowledge.current_claim AS
SELECT DISTINCT ON (claim_id) claim_id, revision, payload
FROM hdvia_knowledge.claim_revision
ORDER BY claim_id, (payload->>'status' = 'REVOKED') DESC, revision DESC;

CREATE OR REPLACE FUNCTION hdvia_knowledge.bump_generation() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog
AS $$
BEGIN
    UPDATE hdvia_knowledge.ledger_version SET generation = generation + 1 WHERE singleton;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Knowledge ledger version is missing';
    END IF;
    RETURN NULL;
END;
$$;

DROP TRIGGER IF EXISTS refresh_ledger_generation ON hdvia_knowledge.claim_revision;
CREATE TRIGGER refresh_ledger_generation
AFTER INSERT OR UPDATE OR DELETE OR TRUNCATE ON hdvia_knowledge.claim_revision
FOR EACH STATEMENT EXECUTE FUNCTION hdvia_knowledge.bump_generation();

CREATE OR REPLACE FUNCTION hdvia_knowledge.append_revision(
    p_claim_id text, p_expected_revision integer, p_payload jsonb
) RETURNS text
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog
AS $$
DECLARE
    latest hdvia_knowledge.claim_revision%ROWTYPE;
BEGIN
    IF p_claim_id IS NULL OR length(btrim(p_claim_id)) NOT BETWEEN 1 AND 160 OR
       p_expected_revision IS NULL OR p_expected_revision NOT BETWEEN 0 AND 2147483646 OR
       p_payload IS NULL OR jsonb_typeof(p_payload) <> 'object' OR
       p_payload->>'status' IS NULL OR p_payload->>'status' NOT IN
           ('VERIFIED','CANDIDATE','REFERENCE','PENDING_REVIEW','REJECTED','EXPIRED','REVOKED') OR
       p_payload ? 'knowledge_id' OR p_payload ? 'revision' THEN
        RAISE EXCEPTION 'Invalid knowledge revision' USING ERRCODE = '22023';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM hdvia_knowledge.ledger_version WHERE singleton AND ready) THEN
        RETURN 'LEDGER_NOT_READY';
    END IF;
    PERFORM pg_advisory_xact_lock(hashtextextended('hdvia.knowledge:' || p_claim_id, 0));
    SELECT * INTO latest FROM hdvia_knowledge.claim_revision
    WHERE claim_id = p_claim_id ORDER BY revision DESC LIMIT 1;
    IF latest.revision = p_expected_revision + 1 AND latest.payload = p_payload THEN
        RETURN 'ALREADY_CURRENT';
    END IF;
    IF coalesce(latest.revision, 0) <> p_expected_revision THEN
        RETURN 'STALE_REVISION';
    END IF;
    IF p_payload->>'status' <> 'REVOKED' AND EXISTS (
        SELECT 1 FROM hdvia_knowledge.claim_revision WHERE claim_id=p_claim_id AND payload->>'status'='REVOKED'
    ) THEN
        RETURN 'REVOKED_REQUIRES_REVIEW';
    END IF;
    INSERT INTO hdvia_knowledge.claim_revision (claim_id, revision, payload)
    VALUES (p_claim_id, p_expected_revision + 1, p_payload);
    IF NOT EXISTS (SELECT 1 FROM hdvia_knowledge.ledger_version WHERE singleton AND ready) THEN
        RAISE EXCEPTION 'Knowledge ledger readiness changed';
    END IF;
    RETURN 'STAGED';
END;
$$;

REVOKE ALL ON FUNCTION hdvia_knowledge.append_revision(text, integer, jsonb) FROM PUBLIC;
REVOKE ALL ON FUNCTION hdvia_knowledge.bump_generation() FROM PUBLIC;
