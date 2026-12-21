-- HDVIA isolated Neon rehearsal only. Run as hdvia_migrator in a single transaction.
-- Exact target guard rejects all other databases; no Production or Preview apply.
-- Tested 2026-12-21, no automatic budget seeding.
BEGIN;

DO $guard$ BEGIN
 IF current_database() <> 'hdvia_map_quota_qa_20261221' OR current_user <> 'hdvia_migrator' THEN
  RAISE EXCEPTION 'HDVIA QA target mismatch';
 END IF;
 IF to_regnamespace('map_quota') IS NOT NULL OR EXISTS (SELECT 1 FROM pg_roles WHERE rolname='hdvia_map_quota_owner') THEN
  RAISE EXCEPTION 'HDVIA QA target is not fresh';
 END IF;
 IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='hdvia_runtime' AND rolcanlogin AND NOT (rolsuper OR rolcreatedb OR rolcreaterole OR rolinherit OR rolbypassrls)) THEN
  RAISE EXCEPTION 'HDVIA runtime role mismatch';
 END IF;
END $guard$;

CREATE ROLE hdvia_map_quota_owner NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS;

GRANT hdvia_map_quota_owner TO hdvia_migrator WITH SET TRUE, INHERIT FALSE;

REVOKE ALL ON DATABASE hdvia_map_quota_qa_20261221 FROM PUBLIC;

GRANT CONNECT ON DATABASE hdvia_map_quota_qa_20261221 TO hdvia_runtime;

CREATE SCHEMA map_quota AUTHORIZATION hdvia_map_quota_owner;

SET LOCAL ROLE hdvia_map_quota_owner;

CREATE TABLE map_quota.budget (
 kind text NOT NULL CHECK (kind IN ('day','month')),
 bucket date NOT NULL,
 limit_requests bigint NOT NULL CHECK (limit_requests>=0),
 limit_bytes bigint NOT NULL CHECK (limit_bytes>=0),
 used_requests bigint NOT NULL DEFAULT 0 CHECK (used_requests>=0 AND used_requests<=limit_requests),
 used_bytes bigint NOT NULL DEFAULT 0 CHECK (used_bytes>=0 AND used_bytes<=limit_bytes),
 PRIMARY KEY (kind,bucket),
 CHECK (kind <> 'month' OR bucket = date_trunc('month',bucket::timestamp)::date)
);

CREATE FUNCTION map_quota.reserve_tile(p_bytes integer) RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog
AS $fn$
DECLARE
 u timestamp := clock_timestamp() AT TIME ZONE 'UTC';
 d date := u::date;
 m date := date_trunc('month',u)::date;
 r map_quota.budget%ROWTYPE;
 found_rows integer := 0;
BEGIN
 IF p_bytes IS NULL OR p_bytes < 1 OR p_bytes > 786432 THEN RETURN false; END IF;
 FOR r IN SELECT * FROM map_quota.budget
 WHERE (kind='day' AND bucket=d) OR (kind='month' AND bucket=m)
 ORDER BY kind,bucket FOR UPDATE
 LOOP
  found_rows := found_rows+1;
  IF r.used_requests>=r.limit_requests OR r.used_bytes>r.limit_bytes-p_bytes THEN RETURN false; END IF;
 END LOOP;
 IF found_rows<>2 OR (clock_timestamp() AT TIME ZONE 'UTC')::date<>d THEN RETURN false; END IF;
 UPDATE map_quota.budget SET used_requests=used_requests+1, used_bytes=used_bytes+p_bytes
 WHERE (kind='day' AND bucket=d) OR (kind='month' AND bucket=m);
 RETURN true;
END
$fn$;

REVOKE ALL ON SCHEMA map_quota FROM PUBLIC;

REVOKE ALL ON TABLE map_quota.budget FROM PUBLIC;

REVOKE ALL ON FUNCTION map_quota.reserve_tile(integer) FROM PUBLIC;

GRANT USAGE ON SCHEMA map_quota TO hdvia_runtime;

GRANT EXECUTE ON FUNCTION map_quota.reserve_tile(integer) TO hdvia_runtime;

ALTER DEFAULT PRIVILEGES IN SCHEMA map_quota REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC;

RESET ROLE;

COMMIT;
