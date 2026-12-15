-- Prepare the least-privilege production reader. No password, LOGIN or
-- activation here. Operator provisions the credential directly in the
-- platform secret store after review and exact revision reconciliation.
CREATE ROLE hdvia_production_reader NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT;
GRANT USAGE ON SCHEMA hdvia_knowledge TO hdvia_production_reader;
GRANT SELECT ON hdvia_knowledge.current_claim, hdvia_knowledge.ledger_version TO hdvia_production_reader;
