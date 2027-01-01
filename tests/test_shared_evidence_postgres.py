"""Real PostgreSQL with isolated B2 runtime permissions and synthetic approved inputs."""
from uuid import uuid4

from persistent_db import PersistentConnection
from test_b2_runtime_postgres import _foundation_7_plus_6, _migrate, _prepare_runtime_login
from test_knowledge_ledger_postgres import postgres_dsn  # noqa: F401
from test_shared_evidence_worker import SHA, claim, production
import shared_evidence_worker as worker


def test_shared_review_commit_replay_postgres(postgres_dsn):
    _foundation_7_plus_6(postgres_dsn, uuid4().hex)
    _migrate(postgres_dsn)
    runtime = _prepare_runtime_login(postgres_dsn)
    def db():
        return PersistentConnection(runtime, backend="postgres")

    with production([claim(1)]) as kw:
        guard = db()
        try:
            guard.execute("SELECT pg_advisory_xact_lock(?,?)", worker.LOCK)
            assert worker.run_shared_review(db, **kw)["status"] == "HOLD_TICK_BUSY"
        finally:
            guard.close()
        rec = worker.run_shared_review(db, **kw)
        assert rec["status"] == worker.RECORDED and rec["queued"] > 0
        assert worker.latest_shared_review(db, SHA) == rec
        assert worker.run_shared_review(db, **kw)["status"] == worker.REPLAY
        check = db()
        try:
            assert check.execute("SELECT count(*) FROM knowledge_update_jobs WHERE status=?",
                                 (worker.STATUS,)).fetchone()[0] == rec["queued"]
            assert check.execute("SELECT count(*) FROM audit_logs WHERE action=?",
                                 (worker.ACTION,)).fetchone()[0] == 1
        finally:
            check.close()
