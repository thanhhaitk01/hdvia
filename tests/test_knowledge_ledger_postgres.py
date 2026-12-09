"""Opt-in migration check against a disposable local PostgreSQL database."""
import os
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from uuid import uuid4

import pytest


def _connect(socket_path, database):
    import psycopg
    return psycopg.connect(host=socket_path, port=55471, dbname=database, connect_timeout=3)


def _append(connection, expected, payload):
    from psycopg.types.json import Jsonb
    return connection.execute("SELECT hdvia_knowledge.append_revision(%s, %s, %s)",
                              ("qa:claim", expected, Jsonb(payload))).fetchone()[0]


def _concurrent_append(args):
    socket_path, database = args
    with _connect(socket_path, database) as connection:
        return _append(connection, 0, {"status": "VERIFIED", "value": "Synthetic QA ledger content."})


def test_local_postgres_migration_atomicity_and_cross_process_visibility():
    socket_path = os.environ.get("HDVIA_QA_POSTGRES_SOCKET")
    if not socket_path:
        pytest.skip("Disposable local PostgreSQL socket was not configured")
    path = Path(socket_path).resolve()
    assert path.is_relative_to(Path("/workspace/scratch")) and (path / ".s.PGSQL.55471").is_socket()
    from psycopg import sql

    name = "hdvia_qa_" + uuid4().hex
    with _connect(str(path), "postgres") as admin:
        admin.autocommit = True
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    with _connect(str(path), name) as setup:
        migration = Path(__file__).resolve().parents[1] / "migrations" / "001_knowledge_ledger.sql"
        setup.execute(migration.read_text())
        setup.execute(migration.read_text())  # Idempotent install.
    with ProcessPoolExecutor(max_workers=4) as pool:
        outcomes = list(pool.map(_concurrent_append, [(str(path), name)] * 8))
    assert outcomes.count("STAGED") == 1
    assert outcomes.count("ALREADY_CURRENT") == 7
    with _connect(str(path), name) as reader, _connect(str(path), name) as writer:
        def visible():
            return reader.execute("SELECT revision, payload->>'status' FROM hdvia_knowledge.current_claim").fetchone()
        assert visible() == (1, "VERIFIED")
        assert _append(writer, 1, {"status": "REVOKED"}) == "STAGED"
        assert visible() == (1, "VERIFIED")
        writer.rollback()
        assert visible() == (1, "VERIFIED")
        assert _append(writer, 1, {"status": "REVOKED"}) == "STAGED"
        writer.commit()
        assert visible() == (2, "REVOKED")
        assert _append(writer, 1, {"status": "VERIFIED"}) == "STALE_REVISION"
        assert _append(writer, 2, {"status": "VERIFIED"}) == "REVOKED_REQUIRES_REVIEW"
        assert reader.execute("SELECT generation FROM hdvia_knowledge.ledger_version").fetchone() == (2,)
