-- QA fixture only; no production migration or preset billing budget.
CREATE ROLE map_quota_owner NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT;
CREATE ROLE map_quota_runtime LOGIN PASSWORD 'local_ci_fixture_only' NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT;
CREATE SCHEMA map_quota AUTHORIZATION map_quota_owner;
SET ROLE map_quota_owner;
CREATE TABLE map_quota.budget (
  kind text NOT NULL CHECK (kind IN ('day','month')),
  bucket date NOT NULL,
  limit_requests bigint NOT NULL CHECK (limit_requests>=0),
  limit_bytes bigint NOT NULL CHECK (limit_bytes>=0),
  used_requests bigint NOT NULL DEFAULT 0 CHECK (used_requests>=0 AND used_requests<=limit_requests),
  used_bytes bigint NOT NULL DEFAULT 0 CHECK (used_bytes>=0 AND used_bytes<=limit_bytes),
  PRIMARY KEY (kind,bucket)
);
CREATE FUNCTION map_quota.reserve_tile(p_bytes integer) RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog
AS $fn$
DECLARE
  utcnow timestamp := clock_timestamp() AT TIME ZONE 'UTC';
  d date := utcnow::date;
  m date := date_trunc('month',utcnow)::date;
  r map_quota.budget%ROWTYPE;
  found_rows integer := 0;
BEGIN
  -- Derived by origin from known asset size, never from browser-supplied bytes.
  IF p_bytes IS NULL OR p_bytes < 1 OR p_bytes > 786432 THEN
      RETURN false;
  END IF;
  -- Lock both globally shared windows in deterministic key order.
  FOR r IN SELECT * FROM map_quota.budget
       WHERE (kind='day' AND bucket=d) OR (kind='month' AND bucket=m)
       ORDER BY kind,bucket FOR UPDATE
  LOOP
      found_rows := found_rows + 1;
      IF r.used_requests >= r.limit_requests OR r.used_bytes > r.limit_bytes-p_bytes THEN
          RETURN false;
      END IF;
  END LOOP;
  IF found_rows <> 2 THEN RETURN false; END IF;
  UPDATE map_quota.budget
      SET used_requests=used_requests+1,used_bytes=used_bytes+p_bytes
      WHERE (kind='day' AND bucket=d) OR (kind='month' AND bucket=m);
  RETURN true;
END
$fn$;
REVOKE ALL ON SCHEMA map_quota FROM PUBLIC;
REVOKE ALL ON TABLE map_quota.budget FROM PUBLIC;
REVOKE ALL ON FUNCTION map_quota.reserve_tile(integer) FROM PUBLIC;
GRANT USAGE ON SCHEMA map_quota TO map_quota_runtime;
GRANT EXECUTE ON FUNCTION map_quota.reserve_tile(integer) TO map_quota_runtime;
RESET ROLE;
