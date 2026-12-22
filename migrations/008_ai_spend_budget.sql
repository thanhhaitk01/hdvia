-- Optional owner migration. First provision a dedicated hdvia_ai_budget_runtime
-- LOGIN with NOINHERIT and no role memberships, ownership or elevated rights.
-- Use the existing PostgreSQL database and separate runtime credentials.
BEGIN;

SELECT pg_advisory_xact_lock(1852001, 8);

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_catalog.pg_roles r
        WHERE rolname = 'hdvia_ai_budget_runtime' AND rolcanlogin
          AND NOT (rolsuper OR rolinherit OR rolcreatedb OR rolcreaterole
          OR rolreplication OR rolbypassrls OR EXISTS
              (SELECT 1 FROM pg_catalog.pg_auth_members WHERE member = r.oid)
          OR EXISTS (SELECT 1 FROM pg_catalog.pg_shdepend
              WHERE refclassid = 'pg_catalog.pg_authid'::regclass
                AND refobjid = r.oid AND deptype = 'o'))) THEN
        RAISE EXCEPTION 'Dedicated restricted hdvia_ai_budget_runtime role is required';
    END IF;
    EXECUTE format('GRANT CONNECT ON DATABASE %I TO hdvia_ai_budget_runtime', current_database());
END
$$;

CREATE SCHEMA IF NOT EXISTS hdvia_ai_budget;
REVOKE ALL ON SCHEMA hdvia_ai_budget FROM PUBLIC;

CREATE TABLE IF NOT EXISTS hdvia_ai_budget.monthly (
    month_start date PRIMARY KEY,
    charged bigint NOT NULL DEFAULT 0 CHECK (charged >= 0),
    confirmed bigint NOT NULL DEFAULT 0 CHECK (confirmed BETWEEN 0 AND charged),
    attempts integer NOT NULL DEFAULT 0 CHECK (attempts BETWEEN 0 AND 10000),
    alert_level smallint NOT NULL DEFAULT 0 CHECK (alert_level IN (0, 50, 75, 90)),
    circuit_open boolean NOT NULL DEFAULT false
);

CREATE TABLE IF NOT EXISTS hdvia_ai_budget.attempt (
    id uuid PRIMARY KEY,
    month_start date NOT NULL REFERENCES hdvia_ai_budget.monthly,
    provider text NOT NULL CHECK (provider IN ('gemini', 'openai_compat')),
    model varchar(100) NOT NULL,
    input_limit integer NOT NULL CHECK (input_limit BETWEEN 1 AND 8192),
    output_limit integer NOT NULL CHECK (output_limit BETWEEN 1 AND 512),
    reserved bigint NOT NULL CHECK (reserved >= 0),
    charged bigint NOT NULL CHECK (charged >= 0),
    input_rate bigint NOT NULL CHECK (input_rate BETWEEN 0 AND 1000000000),
    output_rate bigint NOT NULL CHECK (output_rate BETWEEN 0 AND 1000000000),
    request_rate bigint NOT NULL CHECK (request_rate BETWEEN 0 AND 1000000000),
    input_tokens integer,
    output_tokens integer,
    state text NOT NULL DEFAULT 'RESERVED' CHECK
      (state IN ('RESERVED', 'SETTLED', 'UNCERTAIN', 'OUT_OF_POLICY')),
    created_at timestamptz NOT NULL DEFAULT clock_timestamp()
);

REVOKE ALL ON ALL TABLES IN SCHEMA hdvia_ai_budget FROM PUBLIC;
GRANT USAGE ON SCHEMA hdvia_ai_budget TO hdvia_ai_budget_runtime;
GRANT SELECT ON hdvia_ai_budget.monthly, hdvia_ai_budget.attempt TO hdvia_ai_budget_runtime;
GRANT INSERT (month_start), UPDATE (charged, confirmed, attempts, alert_level, circuit_open)
    ON hdvia_ai_budget.monthly TO hdvia_ai_budget_runtime;
GRANT INSERT (id, month_start, provider, model, input_limit, output_limit, reserved, charged,
    input_rate, output_rate, request_rate),
    UPDATE (state, charged, input_tokens, output_tokens)
    ON hdvia_ai_budget.attempt TO hdvia_ai_budget_runtime;

COMMIT;
