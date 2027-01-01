CREATE SCHEMA hdvia_neural_private;
REVOKE ALL ON SCHEMA hdvia_neural_private FROM PUBLIC;
CREATE TABLE hdvia_neural_private.inference_packs (
 sha256 text PRIMARY KEY CHECK (sha256 ~ '^[0-9a-f]{64}$'),
 format_version text NOT NULL CHECK (format_version = 'HDVIA-PRIVATE-INFERENCE-V1'),
 payload bytea NOT NULL CHECK (octet_length(payload) BETWEEN 1 AND 1048576),
 created_at timestamptz NOT NULL DEFAULT now(),
 CHECK (encode(sha256(payload),'hex') = sha256)
);
REVOKE ALL ON TABLE hdvia_neural_private.inference_packs FROM PUBLIC;
GRANT USAGE ON SCHEMA hdvia_neural_private TO hdvia_runtime;
GRANT SELECT ON TABLE hdvia_neural_private.inference_packs TO hdvia_runtime;
