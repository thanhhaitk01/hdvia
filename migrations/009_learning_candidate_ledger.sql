-- Separately approved candidate retention. No grants to the web runtime or QA
-- knowledge role. Run as the dedicated, non-login schema owner.
BEGIN;
CREATE SCHEMA IF NOT EXISTS hdvia_learning;
REVOKE ALL ON SCHEMA hdvia_learning FROM PUBLIC;

CREATE TABLE IF NOT EXISTS hdvia_learning.candidate_run (
    run_id bigint PRIMARY KEY CHECK (run_id > 0),
    base_sha text NOT NULL CHECK (base_sha ~ '^[0-9a-f]{40}$'),
    state text NOT NULL CHECK (state IN ('STARTED', 'HOLD_RECONCILE', 'PENDING_REVIEW', 'RECONCILED')),
    started_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    settled_at timestamptz,
    bundle bytea CHECK (octet_length(bundle) BETWEEN 1 AND 8388608),
    bundle_sha256 text GENERATED ALWAYS AS (encode(sha256(bundle), 'hex')) STORED,
    CHECK ((state = 'PENDING_REVIEW') = (bundle IS NOT NULL)),
    CHECK ((state = 'STARTED') = (settled_at IS NULL))
);
CREATE UNIQUE INDEX IF NOT EXISTS candidate_run_one_unresolved
    ON hdvia_learning.candidate_run ((1)) WHERE state IN ('STARTED', 'HOLD_RECONCILE');
REVOKE ALL ON hdvia_learning.candidate_run FROM PUBLIC;

CREATE OR REPLACE FUNCTION hdvia_learning.claim_run(p_run_id bigint, p_base_sha text)
RETURNS text LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
BEGIN
    INSERT INTO hdvia_learning.candidate_run(run_id, base_sha, state)
        VALUES (p_run_id, p_base_sha, 'STARTED') ON CONFLICT DO NOTHING;
    IF FOUND THEN RETURN 'STARTED'; END IF;
    IF EXISTS (SELECT 1 FROM hdvia_learning.candidate_run WHERE run_id = p_run_id) THEN
        RETURN 'HOLD_RUN_EXISTS';
    END IF;
    RETURN 'HOLD_RECONCILE';
END;
$$;

CREATE OR REPLACE FUNCTION hdvia_learning.settle_run(p_run_id bigint, p_base_sha text, p_bundle bytea)
RETURNS text LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
DECLARE
    target text := CASE WHEN p_bundle IS NULL THEN 'HOLD_RECONCILE' ELSE 'PENDING_REVIEW' END;
    saved hdvia_learning.candidate_run%ROWTYPE;
BEGIN
    UPDATE hdvia_learning.candidate_run SET state = target, settled_at = CURRENT_TIMESTAMP, bundle = p_bundle
        WHERE run_id = p_run_id AND base_sha = p_base_sha AND state = 'STARTED';
    IF FOUND THEN RETURN target; END IF;
    SELECT * INTO saved FROM hdvia_learning.candidate_run WHERE run_id = p_run_id AND base_sha = p_base_sha;
    IF (saved.state = target AND saved.bundle IS NOT DISTINCT FROM p_bundle)
        OR (p_bundle IS NULL AND saved.state = 'PENDING_REVIEW') THEN
        RETURN saved.state;
    END IF;
    RETURN 'HOLD_MISMATCH';
END;
$$;

CREATE OR REPLACE FUNCTION hdvia_learning.reconcile_run(p_run_id bigint, p_base_sha text)
RETURNS text LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
BEGIN
    -- The workflow timeout is 25 minutes. Leave a margin for cancellation.
    UPDATE hdvia_learning.candidate_run SET state = 'RECONCILED', settled_at = CURRENT_TIMESTAMP
        WHERE run_id = p_run_id AND base_sha = p_base_sha AND state IN ('STARTED', 'HOLD_RECONCILE')
        AND started_at <= CURRENT_TIMESTAMP - interval '30 minutes';
    IF FOUND THEN RETURN 'RECONCILED'; END IF;
    RETURN 'HOLD_MISMATCH';
END;
$$;

REVOKE ALL ON FUNCTION hdvia_learning.claim_run(bigint, text) FROM PUBLIC;
REVOKE ALL ON FUNCTION hdvia_learning.settle_run(bigint, text, bytea) FROM PUBLIC;
REVOKE ALL ON FUNCTION hdvia_learning.reconcile_run(bigint, text) FROM PUBLIC;
COMMIT;
