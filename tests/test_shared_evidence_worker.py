"""Actual canonical review, gap SQL and receipt transactions, synthetic reader only."""
from contextlib import contextmanager
from datetime import datetime, timezone, timedelta
import json
import os
import sqlite3
from types import SimpleNamespace
from unittest.mock import patch

import shared_evidence_worker as worker
from knowledge_layer import knowledge_read_scope, load_typed_claims

SHA = "a" * 40
OTHER = "b" * 40
INSTANT = datetime(2027, 1, 1, 4, 50, tzinfo=timezone.utc)


def claim(number):
    url = "https://example.invalid/qa"
    return {"entity_id": "dst:da-nang", "entity": "Đà Nẵng", "domain": "DESTINATION",
            "topic_id": "overview", "knowledge_id": f"qa:{number}", "status": "VERIFIED",
            "value": "synthetic claim, never in the receipt", "revision": 1, "sources": [url],
            "provenance": [{"source": "QA", "url": url, "locator": "QA locator"}]}


@contextmanager
def production(rows, sha=SHA, instant=INSTANT, **env):
    settings = {"VERCEL_ENV": "production", "HDVIA_AUTOMATION_STOP": "0",
                "HDVIA_PRODUCTION_LEDGER_READ": "1", "HDVIA_AUTO_KNOWLEDGE_ENRICH": "1", **env}
    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return instant
    snapshot = tuple(json.dumps(row, sort_keys=True) for row in rows)
    with patch.dict(os.environ, settings), patch.object(worker, "deployment_commit", return_value=sha), \
         patch.object(worker, "datetime", Clock), \
         patch("production_knowledge_reader.production_snapshot", return_value=snapshot), knowledge_read_scope():
        yield dict(sha=sha, expected_sha=sha, approved_rows=load_typed_claims(), enabled=lambda: True)


class LocalSQL:
    backend = "postgres"

    def __init__(self, path, busy):
        self.c = sqlite3.connect(path)
        self.c.row_factory = sqlite3.Row
        self.busy = busy

    def execute(self, sql, args=()):
        if sql.startswith(("SET LOCAL", "SET TRANSACTION")):
            return None
        if sql.startswith("SELECT pg_try_advisory"):
            return SimpleNamespace(fetchone=lambda: {"acquired": not self.busy})
        if "knowledge_candidates" in sql:
            from warehouse_review import PUBLIC
            sql = sql.replace(PUBLIC, "CASE WHEN json_valid(payload_json) THEN json_extract(payload_json,'$.origin') "
                              "END IN ('national_practice','van_manual_review')")
        return self.c.execute(sql, args)

    def commit(self):
        self.c.commit()

    def close(self):
        self.c.close()


def setup(tmp_path, busy=False):
    path = tmp_path / "shared.db"
    with sqlite3.connect(path) as c:
        c.execute("CREATE TABLE audit_logs(id INTEGER PRIMARY KEY, actor_id,action,target_type,target_id,detail,ip,created_at)")
        c.execute("CREATE TABLE knowledge_update_jobs(id INTEGER PRIMARY KEY,question,place,domain,status,last_error,created_at,updated_at)")
        c.execute("CREATE TABLE knowledge_candidates(id INTEGER PRIMARY KEY,job_id,question,place,domain,status,payload_json)")
        c.execute("INSERT INTO knowledge_update_jobs(question,status) VALUES('private prompt','PENDING')")
    return lambda: LocalSQL(path, busy)


def test_scoped_review_dedup_and_progress(tmp_path):
    db = setup(tmp_path)
    rows = [claim(i) for i in range(15)]
    rows[1]["domain"] = "SERVICE"
    rows[2]["status"] = "REVOKED"
    with production(rows) as kw:
        first = worker.run_shared_review(db, **kw)
        assert first["ok"] and first["count"] == first["queued"] == 3
        assert first["gaps"] == 18 and first["claims_checked"] == 12 and first["stale"] == 1
        assert first["images_matched"] == first["external_calls"] == 0
        assert first["source_leads"] > 0 and first["duplicates"] > 0
        assert first["review_only"] and not first["publication_authorized"]
        assert set(first["processes"]) == set(worker.PIDS) and min(first["processes"].values()) > 0
        assert worker.latest_shared_review(db, SHA) == first
        assert worker.latest_shared_review(db, OTHER) is None
        replay = worker.run_shared_review(db, limit=1, **kw)
        assert replay["status"] == worker.REPLAY and replay["count"] == replay["queued"] == 0
        assert not any(replay["processes"].values())
    with production(rows, instant=INSTANT + timedelta(hours=1)) as kw:
        second = worker.run_shared_review(db, **kw)
        assert second["claims_checked"] == 2
        assert worker.latest_shared_review(db, SHA) == second
    with sqlite3.connect(tmp_path / "shared.db") as c:
        records = c.execute("SELECT detail FROM audit_logs").fetchall()
        assert len(records) == 2
        assert "synthetic" not in str(records) and "private" not in str(records)
        assert "example.invalid" not in str(records) and "locator" not in str(records)
        review = json.loads(records[0][0])["review"]
        assert len(review["missing_images"]) == 3 and len(review["gaps"]) == 18
        assert sum(topic == "topic:36" for _, topic, _ in review["gaps"]) == 3
        assert any(issue["review_due"] for issue in review["checks"])
        assert any(issue["possible_duplicate"] for issue in review["checks"])
        assert c.execute("SELECT COUNT(DISTINCT place) FROM knowledge_update_jobs").fetchone() == (6,)
        jobs = c.execute("SELECT question FROM knowledge_update_jobs WHERE status='GAP_REVIEW_PENDING'").fetchall()
        assert len(set(jobs)) == 6 and all(job[0].startswith("[HDVIA_GAP_V1|") for job in jobs)
        assert c.execute("SELECT status FROM knowledge_update_jobs WHERE id=1").fetchone() == ("PENDING",)


def test_new_revision_and_new_build_keep_pending_jobs_unique(tmp_path):
    db = setup(tmp_path)
    for revision, sha in [(1, SHA), (2, SHA), (2, OTHER)]:
        with production([{**claim(1), "revision": revision}], sha) as kw:
            assert worker.run_shared_review(db, limit=1, **kw)["status"] == worker.RECORDED
    with sqlite3.connect(tmp_path / "shared.db") as c:
        assert c.execute("SELECT count(*) FROM audit_logs").fetchone() == (3,)
        assert c.execute("SELECT count(*) FROM (SELECT question FROM knowledge_update_jobs "
                         "GROUP BY question HAVING count(*) > 1)").fetchone() == (0,)


def test_enforces_sha_approved_snapshot_stop_and_busy(tmp_path):
    db = setup(tmp_path, busy=True)
    def forbidden():
        raise AssertionError("Must hold before connecting")
    with production([claim(1)]) as kw:
        load_typed_claims.cache_clear()
        assert worker.run_shared_review(db, **kw)["status"] == "HOLD_TICK_BUSY"
        for changed, expected in (({"expected_sha": OTHER}, "HOLD_VERSION_OR_DISABLED"),
                                  ({"approved_rows": (claim(1),)}, "HOLD_LEDGER_UNAVAILABLE"),
                                  ({"enabled": lambda: False}, "HOLD_VERSION_OR_DISABLED"),
                                  ({"limit": True}, "HOLD_INVALID_LIMIT"), ({"limit": 4}, "HOLD_INVALID_LIMIT")):
            assert worker.run_shared_review(forbidden, **{**kw, **changed})["status"] == expected
    with production([{**claim(1), "review_only": True}]) as kw:
        assert worker.run_shared_review(forbidden, **kw)["status"] == "HOLD_LEDGER_UNAVAILABLE"
    with production([claim(1)], HDVIA_AUTOMATION_STOP="1") as kw:
        assert worker.run_shared_review(forbidden, **kw)["status"] == "HOLD_VERSION_OR_DISABLED"


def test_stop_before_commit_rolls_back_both_tables(tmp_path):
    db = setup(tmp_path)
    checks = iter([True, True, False])
    with production([claim(1)]) as kw:
        kw["enabled"] = lambda: next(checks)
        assert not worker.run_shared_review(db, **kw)["ok"]
        assert worker.latest_shared_review(db, SHA) is None
    with sqlite3.connect(tmp_path / "shared.db") as c:
        assert c.execute("SELECT count(*) FROM knowledge_update_jobs").fetchone() == (1,)


def test_missing_inventory_blocks_receipt_and_ingress_disabled_blocks_jobs(tmp_path):
    db = setup(tmp_path)
    with production([claim(1)]) as kw, patch.object(worker, "verified_images_for_entity", return_value=None):
        assert worker.run_shared_review(db, **kw)["status"] == "HOLD_RECONCILE"
        assert worker.latest_shared_review(db, SHA) is None
    with production([claim(1)], HDVIA_AUTO_KNOWLEDGE_ENRICH="0") as kw:
        rec = worker.run_shared_review(db, **kw)
        assert rec["ok"] and rec["queued"] == 0


def test_busy_queue_and_bad_checkpoint_do_not_duplicate_work(tmp_path):
    db = setup(tmp_path)
    with production([claim(1)]) as kw, patch.object(worker, "MAX_PENDING", 1):
        rec = worker.run_shared_review(db, **kw)
        assert rec["ok"] and rec["queued"] == 1
    with production([claim(2)]) as kw, patch.object(worker, "MAX_PENDING", 1):
        rec = worker.run_shared_review(db, **kw)
        assert rec["ok"] and rec["queued"] == 0
        with sqlite3.connect(tmp_path / "shared.db") as c:
            c.execute("UPDATE audit_logs SET detail='{}'")
        assert worker.latest_shared_review(db, SHA) is None
        assert worker.run_shared_review(db, **kw)["status"] == "HOLD_RECONCILE"


def candidate(**values):
    data = {"origin": "national_practice", "entity_id": "dst:da-nang", "topic_id": "topic:18",
            "destination": "Đà Nẵng", "domain": "CULTURE", "content": "Unreviewed specimen",
            "source_url": "https://example.org/fixture", "accessed_on": "2026-12-20",
            "locator": "QA", "status": "CANDIDATE", "verified": False}
    return {**data, **values}


def add_row(conn, number, payload, *, question="Example prompt", job=None, status="CANDIDATE"):
    conn.execute("INSERT INTO knowledge_candidates VALUES(?,?,?,?,?,?,?)",
                 (number, job, question, "Đà Nẵng", "CULTURE", status, json.dumps(payload)))


def test_intake_filters_conflicting_duplicate_held_and_job_linked_rows(tmp_path):
    import warehouse_review as intake
    db = setup(tmp_path)
    with sqlite3.connect(tmp_path / "shared.db") as c:
        add_row(c, 1, candidate())
        add_row(c, 2, candidate(), question=" example  PROMPT ")
        add_row(c, 3, candidate(), question="Other")
        add_row(c, 4, candidate(content="Different value"), question="Other")
        add_row(c, 5, candidate(entity_id="pending:abc"))
        add_row(c, 6, candidate(source_url="http://example.org"))
        add_row(c, 7, candidate(accessed_on="2200-01-01"))
        add_row(c, 8, candidate(execution_authorized=True))
        add_row(c, 9, candidate(), job=1)
        add_row(c, 10, candidate(origin="private"))
        add_row(c, 11, candidate(origin="van_manual_review", manual_review_required=False))
    with production([claim(1)]) as kw:
        receipt = worker.run_shared_review(db, **kw)
        assert receipt["warehouse_scanned"] == 9
        assert receipt["warehouse_held"] == 7 and receipt["warehouse_duplicates"] == 1
        assert receipt["warehouse_queued"] == receipt["warehouse_ready_for_review"] == 1
        assert not receipt["publication_authorized"]
    with production([claim(1)], sha=OTHER) as kw:
        assert worker.run_shared_review(db, **kw)["warehouse_queued"] == 0
    with sqlite3.connect(tmp_path / "shared.db") as c:
        jobs = c.execute("SELECT question,last_error FROM knowledge_update_jobs WHERE status=?",
                         (intake.PENDING,)).fetchall()
        assert len(jobs) == 1 and jobs[0][0].startswith(intake.PREFIX)
        assert jobs[0][1] == intake.LINK + "1"
        assert c.execute("SELECT count(*) FROM knowledge_candidates WHERE status='CANDIDATE'").fetchone()[0] == 11
        logs = str(c.execute("SELECT detail FROM audit_logs").fetchall()) + str(jobs) + str(receipt)
        assert all(raw not in logs for raw in ("Example prompt", "Unreviewed specimen", "example.org"))


def test_warehouse_cursor_rolls_forward_across_releases_and_retries(tmp_path):
    import warehouse_review as intake
    db = setup(tmp_path)
    with sqlite3.connect(tmp_path / "shared.db") as c:
        for i in range(1, 15):
            add_row(c, i, candidate(), question=f"Original question {i}")
    with patch.object(intake, "PAGE", 10), patch.object(intake, "MAX_PENDING", 6):
        with production([claim(1)]) as kw:
            checks = iter([True, True, False])
            assert not worker.run_shared_review(db, **{**kw, "enabled": lambda: next(checks)})["ok"]
            first = worker.run_shared_review(db, **kw)
            assert first["warehouse_scanned"] == 10 and first["warehouse_queued"] == 6
            assert worker.run_shared_review(db, **kw)["warehouse_scanned"] == 0
        with production([claim(1)], sha=OTHER) as kw:
            second = worker.run_shared_review(db, **kw)
            assert second["warehouse_scanned"] == 4 and second["warehouse_queued"] == 0
    with sqlite3.connect(tmp_path / "shared.db") as c:
        assert c.execute("SELECT count(*) FROM knowledge_update_jobs WHERE status=?",
                         (intake.PENDING,)).fetchone() == (6,)


def test_only_current_approved_development_evidence_can_be_replayed(tmp_path):
    from test_adaptive_training_engine import claim as current
    from learning_recheck import reviewed_answer
    db = setup(tmp_path)
    rows = [{**current(i, eid), "origin_candidate_ids": [i]} for i, eid in
            [(1, "dst:da-nang"), (2, "adm:48"), (3, "dst:hue"), (4, "dst:ha-noi")]]
    with sqlite3.connect(tmp_path / "shared.db") as c:
        for i, row in enumerate(rows, 1):
            p = candidate(status="APPROVED", verified=True, publication_authorized=True,
                          claim_id=row["knowledge_id"], entity_id=row["entity_id"],
                          content=row["value"] if i != 3 else "Different value", source_url=row["sources"][0])
            add_row(c, i, p, status="APPROVED")
    seen = []
    def answer(question):
        seen.append(question)
        return reviewed_answer(rows[0])
    with production(rows) as kw:
        out = worker.run_shared_review(db, **kw, answer=answer)
        assert out["warehouse_rechecked"] == 2 and out["warehouse_traceable"] == 1
        assert out["warehouse_unlinked"] == 1
        assert set(seen) == {rows[0]["question"], rows[3]["question"]}
        assert out["warehouse_scanned"] == out["warehouse_queued"] == 0
    def unavailable(_):
        raise TimeoutError("sensitive provider message")
    with production(rows, sha=OTHER) as kw:
        out = worker.run_shared_review(db, **kw, answer=unavailable)
        assert out["ok"] and out["warehouse_rechecked"] == out["warehouse_traceable"] == 0
    with sqlite3.connect(tmp_path / "shared.db") as c:
        rec = c.execute("SELECT detail FROM audit_logs ORDER BY id DESC LIMIT 1").fetchone()[0]
        assert "ANSWER_UNAVAILABLE" in rec and "sensitive provider" not in rec
