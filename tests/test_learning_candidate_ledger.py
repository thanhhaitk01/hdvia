from concurrent.futures import ThreadPoolExecutor
import hashlib
from pathlib import Path
import subprocess

import pytest

from learning_candidate_ledger import WORKFLOW_REF, encrypted_bundle, workflow_run, write, writer_dsn
from test_knowledge_ledger_postgres import postgres_dsn  # noqa: F401

ROOT = Path(__file__).resolve().parents[1]
BASE_SHA = "1" * 40


@pytest.mark.parametrize("bad", [{"HDVIA_AUTOMATION_STOP": None}, {"HDVIA_AUTOMATION_STOP": ""},
                                 {"HDVIA_AUTOMATION_STOP": "1"}, {"HDVIA_LEARNING_MODE": "manual"},
                                 {"GITHUB_RUN_ATTEMPT": "2"}, {"GITHUB_WORKFLOW_REF": WORKFLOW_REF.replace("main", "preview")}])
def test_learning_run_denies_unadmitted_context(bad):
    env = {"HDVIA_AUTOMATION_STOP": "0", "HDVIA_LEARNING_MODE": "scheduled", "GITHUB_ACTIONS": "true",
           "GITHUB_WORKFLOW_REF": WORKFLOW_REF, "GITHUB_RUN_ATTEMPT": "1", "GITHUB_RUN_ID": "123",
           "GITHUB_EVENT_NAME": "schedule"}
    assert workflow_run(env) == 123
    with pytest.raises(ValueError):
        workflow_run({**env, **bad})
    assert workflow_run({**env, "GITHUB_EVENT_NAME": "workflow_dispatch", "HDVIA_LEARNING_MODE": "manual"}) == 123


def test_writer_requires_narrow_identity_and_verified_tls():
    key = "HDVIA_LEARNING_CANDIDATE_DATABASE_URL"
    dsn = "postgresql://hdvia_learning_writer@learning.example.invalid/learning?sslmode=verify-full"
    assert writer_dsn({key: dsn}) == dsn
    for other in ("", dsn.replace("hdvia_learning_writer", "postgres"), dsn.replace("verify-full", "require")):
        with pytest.raises(ValueError):
            writer_dsn({key: other})


@pytest.fixture
def encrypted_fixture(tmp_path):
    key, cert, candidate, signed = (tmp_path / name for name in ("key.pem", "cert.pem", "bundle.cms", "signed.cms"))
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2",
                    "-keyout", str(key), "-out", str(cert), "-subj", "/CN=HDVIA-synthetic"],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
    fixture = b"synthetic candidate review content"
    subprocess.run(["openssl", "cms", "-encrypt", "-binary", "-aes-256-gcm", "-outform", "DER",
                    "-out", str(candidate), str(cert)], input=fixture, check=True)
    subprocess.run(["openssl", "cms", "-sign", "-binary", "-nodetach", "-signer", str(cert), "-inkey", str(key),
                    "-outform", "DER", "-out", str(signed)], input=fixture, check=True)
    return candidate, signed, fixture


def test_bundle_is_encrypted_and_bounded(encrypted_fixture):
    candidate, signed, fixture = encrypted_fixture
    assert fixture not in encrypted_bundle(candidate)
    assert fixture in signed.read_bytes()
    with pytest.raises(ValueError, match="HOLD_BUNDLE_FORMAT"):
        encrypted_bundle(signed)
    candidate.write_bytes(b"")
    with pytest.raises(ValueError, match="HOLD_BUNDLE_SIZE"):
        encrypted_bundle(candidate)


def test_postgres_roles_restart_overlap_and_retention(encrypted_fixture, postgres_dsn):
    # Only a disposable, local PostgreSQL fixture can opt in. SQL below sets
    # up candidate-specific test roles and never connects to a remote service.
    import psycopg
    from psycopg import sql
    from psycopg.conninfo import conninfo_to_dict, make_conninfo

    parts = conninfo_to_dict(postgres_dsn)
    assert parts["dbname"].startswith("hdvia_qa_")

    def connect(user="hdvia_learning_writer", *, autocommit=False):
        dsn = make_conninfo(postgres_dsn, user=user) if user is not None else postgres_dsn
        return psycopg.connect(dsn, autocommit=autocommit, prepare_threshold=None)

    with connect(None, autocommit=True) as owner:
        for role, access in (("hdvia_learning_owner", "NOLOGIN"),
                             ("hdvia_learning_writer", "LOGIN NOINHERIT"),
                             ("hdvia_learning_reviewer", "LOGIN NOINHERIT"),
                             ("hdvia_learning_operator", "LOGIN NOINHERIT")):
            identifier = sql.Identifier(role)
            if not owner.execute("SELECT 1 FROM pg_roles WHERE rolname=%s", (role,)).fetchone():
                owner.execute(sql.SQL("CREATE ROLE {} " + access).format(identifier))
            if access.startswith("LOGIN") and parts.get("password"):
                owner.execute(sql.SQL("ALTER ROLE {} PASSWORD {}").format(identifier, sql.Literal(parts["password"])))
        owner.execute(sql.SQL("GRANT CREATE ON DATABASE {} TO hdvia_learning_owner").format(
            sql.Identifier(parts["dbname"])))
        owner.execute("SET ROLE hdvia_learning_owner")
        migration = (ROOT / "migrations/009_learning_candidate_ledger.sql").read_text()
        owner.execute(migration)
        owner.execute(migration)
        owner.execute("GRANT USAGE ON SCHEMA hdvia_learning TO hdvia_learning_writer, hdvia_learning_reviewer, hdvia_learning_operator")
        owner.execute("GRANT EXECUTE ON FUNCTION hdvia_learning.claim_run(bigint,text), hdvia_learning.settle_run(bigint,text,bytea) TO hdvia_learning_writer")
        owner.execute("GRANT EXECUTE ON FUNCTION hdvia_learning.reconcile_run(bigint,text) TO hdvia_learning_operator")
        owner.execute("GRANT SELECT ON hdvia_learning.candidate_run TO hdvia_learning_reviewer")

    with ThreadPoolExecutor(max_workers=2) as pool:
        claims = list(pool.map(lambda row: write(connect, row, BASE_SHA, "claim"), (1, 2)))
    assert sorted(claims) == ["HOLD_RECONCILE", "STARTED"]
    run_id = claims.index("STARTED") + 1
    bundle = encrypted_bundle(encrypted_fixture[0])
    assert write(connect, run_id, "0" * 40, "retain", bundle) == "HOLD_MISMATCH"
    assert write(connect, run_id, BASE_SHA, "claim") == "HOLD_RUN_EXISTS"
    assert write(connect, run_id, BASE_SHA, "retain", bundle) == "PENDING_REVIEW"
    assert write(connect, run_id, BASE_SHA, "retain", bundle) == "PENDING_REVIEW"
    assert write(connect, run_id, BASE_SHA, "retain", b"changed") == "HOLD_MISMATCH"
    assert write(connect, run_id, BASE_SHA, "hold") == "PENDING_REVIEW"
    assert write(connect, 3, BASE_SHA, "claim") == "STARTED"
    assert write(connect, 4, BASE_SHA, "claim") == "HOLD_RECONCILE"
    assert write(connect, 3, BASE_SHA, "hold") == "HOLD_RECONCILE"
    assert write(connect, 3, BASE_SHA, "retain", bundle) == "HOLD_MISMATCH"
    with connect("hdvia_learning_operator", autocommit=True) as operator:
        assert operator.execute("SELECT hdvia_learning.reconcile_run(3,%s)", (BASE_SHA,)).fetchone() == ("HOLD_MISMATCH",)
    with connect(None, autocommit=True) as owner:
        owner.execute("UPDATE hdvia_learning.candidate_run SET started_at=now()-interval '31 minutes' WHERE run_id=3")
    with connect("hdvia_learning_operator", autocommit=True) as operator:
        assert operator.execute("SELECT hdvia_learning.reconcile_run(3,%s)", (BASE_SHA,)).fetchone() == ("RECONCILED",)
    assert write(connect, 3, BASE_SHA, "claim") == "HOLD_RUN_EXISTS"
    assert write(connect, 4, BASE_SHA, "claim") == "STARTED"
    with connect("hdvia_learning_reviewer", autocommit=True) as reader:
        assert reader.execute("SELECT state,bundle,bundle_sha256 FROM hdvia_learning.candidate_run WHERE run_id=%s",
                              (run_id,)).fetchone() == ("PENDING_REVIEW", bundle, hashlib.sha256(bundle).hexdigest())
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            reader.execute("SELECT hdvia_learning.claim_run(5,%s)", (BASE_SHA,))
    with connect(autocommit=True) as writer:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            writer.execute("SELECT bundle FROM hdvia_learning.candidate_run")
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            writer.execute("SELECT hdvia_learning.reconcile_run(4,%s)", (BASE_SHA,))
