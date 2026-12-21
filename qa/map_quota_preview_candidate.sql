-- HDVIA Preview quota migration CANDIDATE — not an automatic migration.
-- Do not run against a live database until the reviewed controller verifies
-- project snowy-math-53753886, branch preview-d28e05d2 (br-bold-darkness-bizz9hs1),
-- direct TLS connection, role, SHA, backup and separate owner approval.
-- Database-name guard alone cannot identify a Neon branch. No budget seed, no database-wide ACL changes.
BEGIN;

DO $guard$ BEGIN
 IF current_database() <> 'hdvia_preview' OR current_user <> 'hdvia_migrator' THEN
  RAISE EXCEPTION 'HDVIA Preview target mismatch';
 END IF;
 IF to_regnamespace('map_quota') IS NOT NULL OR EXISTS (SELECT 1 FROM pg_roles WHERE rolname='hdvia_preview_map_quota_owner') THEN
  RAISE EXCEPTION 'HDVIA Preview target is not fresh';
 END IF;
 IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='hdvia_runtime' AND rolcanlogin AND NOT (rolsuper OR rolcreatedb OR rolcreaterole OR rolinherit OR rolbypassrls)) THEN
  RAISE EXCEPTION 'HDVIA runtime role mismatch';
 END IF;
 IF NOT has_database_privilege('hdvia_runtime',current_database(),'CONNECT') THEN
  RAISE EXCEPTION 'HDVIA runtime CONNECT missing; no ACL change authorized';
 END IF;
END $guard$;

SET LOCAL lock_timeout='3s';
SET LOCAL statement_timeout='10s';

CREATE ROLE hdvia_preview_map_quota_owner NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS;

GRANT hdvia_preview_map_quota_owner TO hdvia_migrator WITH SET TRUE, INHERIT FALSE;

CREATE SCHEMA map_quota AUTHORIZATION hdvia_preview_map_quota_owner;

SET LOCAL ROLE hdvia_preview_map_quota_owner;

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
