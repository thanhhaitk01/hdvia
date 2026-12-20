-- QA-only candidate task checkpoints. No claim publication or source access
-- rights are granted by this store. Provision and grant explicitly in QA.
CREATE TABLE IF NOT EXISTS hdvia_knowledge.task_checkpoint_revision (
    task_key text NOT NULL CHECK (length(task_key) BETWEEN 1 AND 240),
    revision integer NOT NULL CHECK (revision > 0),
    payload jsonb NOT NULL CHECK (jsonb_typeof(payload) = 'object'),
    PRIMARY KEY (task_key, revision),
    CHECK (octet_length(payload::text) <= 262144)
);

CREATE OR REPLACE FUNCTION hdvia_knowledge.append_task_checkpoint(
    p_task_key text, p_expected_revision integer, p_payload jsonb
) RETURNS text
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog
AS $$
DECLARE
    latest hdvia_knowledge.task_checkpoint_revision%ROWTYPE;
BEGIN
    IF p_task_key IS NULL OR length(btrim(p_task_key)) NOT BETWEEN 1 AND 240
       OR p_task_key <> btrim(p_task_key)
       OR p_expected_revision IS NULL OR p_expected_revision NOT BETWEEN 0 AND 2147483646
       OR p_payload IS NULL OR jsonb_typeof(p_payload) <> 'object'
       OR octet_length(p_payload::text) > 262144 THEN
        RAISE EXCEPTION 'Invalid task checkpoint' USING ERRCODE = '22023';
    END IF;
    PERFORM pg_advisory_xact_lock(hashtextextended('hdvia.task-checkpoint:' || p_task_key, 0));
    SELECT * INTO latest FROM hdvia_knowledge.task_checkpoint_revision
        WHERE task_key = p_task_key ORDER BY revision DESC LIMIT 1;
    IF latest.revision = p_expected_revision + 1 AND latest.payload = p_payload THEN
        RETURN 'ALREADY_CURRENT';
    END IF;
    IF coalesce(latest.revision, 0) <> p_expected_revision THEN
        RETURN 'STALE_REVISION';
    END IF;
    INSERT INTO hdvia_knowledge.task_checkpoint_revision (task_key, revision, payload)
        VALUES (p_task_key, p_expected_revision + 1, p_payload);
    RETURN 'STAGED';
END;
$$;

REVOKE ALL ON hdvia_knowledge.task_checkpoint_revision FROM PUBLIC;
REVOKE ALL ON FUNCTION hdvia_knowledge.append_task_checkpoint(text, integer, jsonb) FROM PUBLIC;
