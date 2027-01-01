"""Real PostgreSQL with isolated B2 runtime permissions and synthetic approved inputs."""
import json
from uuid import uuid4

from persistent_db import PersistentConnection
from test_b2_runtime_postgres import _foundation_7_plus_6, _migrate, _prepare_runtime_login
from test_knowledge_ledger_postgres import postgres_dsn  # noqa: F401
from test_shared_evidence_worker import SHA, claim, production, candidate, INSTANT
from warehouse_review import GEO_BASE, GEO_SIZE, PENDING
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
        fixture = db()
        try:
            for data in (json.dumps(candidate()), '{"origin":"private"}', '{"broken":',
                         '{"origin":"private","origin":"national_practice"}'):
                fixture.execute("INSERT INTO knowledge_candidates(question,place,domain,payload_json,status,"
                                "created_at,updated_at) VALUES(?,?,?,?,?,?,?)",
                                ("QA", "Đà Nẵng", "CULTURE", data, "CANDIDATE", INSTANT.isoformat(), INSTANT.isoformat()))
            for ident, lane in ((GEO_BASE + 1, "l05"), (GEO_BASE + GEO_SIZE + 1, "l06"),
                                (GEO_BASE + GEO_SIZE * 2, "l06")):
                data = candidate(origin="van_manual_review", intake_batch="van-20261227-" + lane,
                                 candidate_id=f"candidate:van:20261227:{lane}-000001",
                                 review_only=True, manual_review_required=True, publication_authorized=False,
                                 import_authorized=False, execution_authorized=False,
                                 rights_status="PENDING_REVIEW", publication_status="REVIEW_REQUIRED")
                fixture.execute("INSERT INTO knowledge_candidates(id,question,place,domain,payload_json,status,"
                                "created_at,updated_at) VALUES(?,?,?,?,?,?,?,?)",
                                (ident, "QA", "QA", "GEOGRAPHY", json.dumps(data), "CANDIDATE",
                                 INSTANT.isoformat(), INSTANT.isoformat()))
            fixture.commit()
        finally:
            fixture.close()
        rec = worker.run_shared_review(db, **kw)
        assert rec["status"] == worker.RECORDED and rec["queued"] > 0
        assert rec["warehouse_scanned"] == rec["warehouse_queued"] == 1
        assert rec["warehouse_geo_held"] == 2
        assert worker.latest_shared_review(db, SHA) == rec
        assert worker.run_shared_review(db, **kw)["status"] == worker.REPLAY
        check = db()
        try:
            assert check.execute("SELECT count(*) FROM knowledge_update_jobs WHERE status=?",
                                 (PENDING,)).fetchone()[0] == 1
            assert check.execute("SELECT count(*) FROM knowledge_update_jobs WHERE status=?",
                                 (worker.STATUS,)).fetchone()[0] == rec["queued"]
            assert check.execute("SELECT count(*) FROM audit_logs WHERE action=?",
                                 (worker.ACTION,)).fetchone()[0] == 1
        finally:
            check.close()
