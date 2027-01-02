-- Apply separately as hdvia_learning_owner after migration 009.
BEGIN;
CREATE TABLE hdvia_learning.source_inbox (
 run_id bigint PRIMARY KEY REFERENCES hdvia_learning.candidate_run(run_id),
 items jsonb NOT NULL, created_at timestamptz NOT NULL DEFAULT now()
);
REVOKE ALL ON hdvia_learning.source_inbox FROM PUBLIC, hdvia_learning_writer;
CREATE FUNCTION hdvia_learning.stage_sources(rid bigint, sha text, items_in jsonb)
RETURNS integer LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
DECLARE item jsonb;
BEGIN
 IF items_in IS NULL OR jsonb_typeof(items_in) <> 'array'
 OR jsonb_array_length(items_in) NOT BETWEEN 1 AND 5000
 OR octet_length(items_in::text)>4194304 THEN RAISE EXCEPTION 'invalid batch'; END IF;
 PERFORM 1 FROM hdvia_learning.candidate_run WHERE run_id=rid AND base_sha=sha
 AND state='PENDING_REVIEW' AND settled_at >= transaction_timestamp()-interval '5 minutes' FOR UPDATE;
 IF NOT FOUND THEN RAISE EXCEPTION 'unmatched run'; END IF;
 FOR item IN SELECT value FROM jsonb_array_elements(items_in) LOOP
   IF jsonb_typeof(item)<>'object' OR item - ARRAY['digest','url','target'] <> '{}'::jsonb
   OR jsonb_typeof(item->'digest') IS DISTINCT FROM 'string'
   OR jsonb_typeof(item->'target') IS DISTINCT FROM 'string'
   OR jsonb_typeof(item->'url') IS DISTINCT FROM 'string'
   OR item->>'digest' !~ '^[0-9a-f]{64}$'
   OR length(item->>'target') NOT BETWEEN 1 AND 160
   OR length(item->>'url')>2048 OR item->>'target' ~ '[[:cntrl:]]'
   OR item->>'url' !~ '^https://(vi[.]wikipedia[.]org/wiki/[^[:space:]?#]+|www[.]openstreetmap[.]org/[?]mlat=[0-9.]+&mlon=[0-9.]+#map=16/[0-9.]+/[0-9.]+)$'
   THEN RAISE EXCEPTION 'invalid source'; END IF;
 END LOOP;
 INSERT INTO hdvia_learning.source_inbox(run_id,items) VALUES(rid,items_in);
 RETURN jsonb_array_length(items_in);
END;
$$;
REVOKE ALL ON FUNCTION hdvia_learning.stage_sources(bigint,text,jsonb) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION hdvia_learning.stage_sources(bigint,text,jsonb) TO hdvia_learning_writer;
COMMIT;
