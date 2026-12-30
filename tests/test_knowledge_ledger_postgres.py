"""Integration tests against a disposable PostgreSQL instance on socket or loopback."""
import json
import os
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from uuid import uuid4

import pytest

from knowledge_ledger import LedgerUnavailable, PostgresKnowledgeLedger
from test_knowledge_publication_regressions import reviewed_claim


def _execution_receipt(record_property, *, processes=(), handoff=None, sha=None, **observed):
    """Emit only observed QA identifiers, states and fingerprints into JUnit."""
    if sha is None:
        import subprocess
        sha = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    from qa.unified_learning_handoff import _digest
    payload = {"target_sha": sha, "process_ids": list(processes),
               "handoff": list(handoff) if handoff else None, "observed": observed}
    record_property("hdvia.execution.v1", json.dumps(
        {**payload, "trace_sha256": _digest(payload)}, sort_keys=True))


def _concurrent_append(args):
    dsn, claim = args
    return PostgresKnowledgeLedger(dsn).append(claim, expected_revision=0)


@pytest.fixture
def postgres_dsn():
    from psycopg import connect, sql
    from psycopg.conninfo import make_conninfo

    host = os.environ.get("HDVIA_QA_POSTGRES_SOCKET") or os.environ.get("HDVIA_QA_POSTGRES_HOST")
    if not host:
        if os.environ.get("HDVIA_QA_REQUIRE_POSTGRES") == "1":
            pytest.fail("Mandatory PostgreSQL integration has no isolated endpoint")
        pytest.skip("Disposable PostgreSQL instance was not requested")
    port = int(os.environ.get("HDVIA_QA_POSTGRES_PORT", "55471"))
    if host != "127.0.0.1":
        path = Path(host).resolve()
        assert path.is_absolute() and (path / f".s.PGSQL.{port}").is_socket()
        host = str(path)
    else:
        assert os.environ.get("HDVIA_QA_POSTGRES_USER") == "hdvia_test"
    params = {"host": host, "port": port, "connect_timeout": 3}
    if host == "127.0.0.1":
        params.update(user="hdvia_test", password=os.environ["HDVIA_QA_POSTGRES_PASSWORD"])
    name = "hdvia_qa_" + uuid4().hex
    admin_dsn = make_conninfo(dbname="postgres", **params)
    with connect(admin_dsn, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
        try:
            dsn = make_conninfo(dbname=name, **params)
            root = Path(__file__).resolve().parents[1]
            with connect(dsn) as setup:
                for migration in sorted((root / "migrations").glob("*_knowledge_ledger*.sql")):
                    setup.execute(migration.read_text(encoding="utf-8"))
                setup.execute((root / "migrations/002_knowledge_ledger_runtime.sql").read_text())
            yield dsn
        finally:
            admin.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name)))


def test_clean_foundation_empty_genesis_and_first_revision(postgres_dsn, monkeypatch):
    from uuid import uuid4
    monkeypatch.setenv("VERCEL_ENV", "qa")
    ledger = PostgresKnowledgeLedger(postgres_dsn)
    with ledger._connect() as conn:
        epoch = conn.execute(
            "SELECT epoch FROM hdvia_knowledge.ledger_version WHERE singleton"
        ).fetchone()[0]
    with pytest.raises(LedgerUnavailable):
        ledger.snapshot()
    with pytest.raises(LedgerUnavailable):
        ledger.initialize_empty_foundation(expected_epoch=uuid4())
    with pytest.raises(LedgerUnavailable):
        ledger.snapshot()
    monkeypatch.setenv("VERCEL_ENV", "production")
    with pytest.raises(LedgerUnavailable):
        ledger.initialize_empty_foundation(expected_epoch=epoch)
    monkeypatch.setenv("VERCEL_ENV", "qa")
    from qa.preview_unified_preflight import inspect_clean_foundation
    root = Path(__file__).resolve().parents[1]
    assert inspect_clean_foundation(root, ledger, expected_epoch=epoch)["state"] == "CLEAN_GENESIS_NOT_INITIALIZED"
    ledger.initialize_empty_foundation(expected_epoch=epoch)
    preflight = inspect_clean_foundation(root, ledger, expected_epoch=epoch)
    assert preflight["ledger_preflight_pass"] and not preflight["execution_authorized"]
    assert not inspect_clean_foundation(root, ledger, expected_epoch=uuid4())["ledger_preflight_pass"]
    assert ledger.snapshot() == ()
    assert PostgresKnowledgeLedger(postgres_dsn).snapshot() == ()
    with pytest.raises(LedgerUnavailable):
        ledger.initialize_empty_foundation(expected_epoch=epoch)
    claim = reviewed_claim(knowledge_id="qa:clean-first")
    assert ledger.append(claim, expected_revision=0) == "COMMITTED"
    assert ledger.current(claim["knowledge_id"])["revision"] == 1
    with pytest.raises(LedgerUnavailable):
        ledger.initialize_empty_foundation(expected_epoch=epoch)
    assert len(PostgresKnowledgeLedger(postgres_dsn).snapshot()) == 1
    assert not inspect_clean_foundation(root, ledger, expected_epoch=epoch)["ledger_preflight_pass"]


def test_clean_foundation_rejects_old_task_checkpoint(postgres_dsn, monkeypatch):
    from psycopg.types.json import Jsonb
    monkeypatch.setenv("VERCEL_ENV", "qa")
    ledger = PostgresKnowledgeLedger(postgres_dsn)
    with ledger._connect() as conn:
        epoch = conn.execute(
            "SELECT epoch FROM hdvia_knowledge.ledger_version WHERE singleton"
        ).fetchone()[0]
        conn.execute(
            "INSERT INTO hdvia_knowledge.task_checkpoint_revision (task_key, revision, payload) "
            "VALUES (%s, 1, %s)", ("qa:old-checkpoint", Jsonb({"status": "HELD"}))
        )
    with pytest.raises(LedgerUnavailable):
        ledger.initialize_empty_foundation(expected_epoch=epoch)
    with ledger._connect() as conn:
        assert conn.execute(
            "SELECT ready FROM hdvia_knowledge.ledger_version WHERE singleton"
        ).fetchone() == (False,)
        assert conn.execute(
            "SELECT count(*) FROM hdvia_knowledge.task_checkpoint_revision"
        ).fetchone() == (1,)


def test_concurrent_revision_replay_revoke_and_reader_cache(postgres_dsn):
    from psycopg import connect
    from psycopg.types.json import Jsonb

    dsn = postgres_dsn
    reader = PostgresKnowledgeLedger(dsn)
    writer = PostgresKnowledgeLedger(dsn)
    claim = reviewed_claim()
    with pytest.raises(LedgerUnavailable):
        reader.snapshot()
    assert writer.append(claim, expected_revision=0) == "LEDGER_NOT_READY"
    writer.initialize([reviewed_claim(knowledge_id="qa:bootstrap")])
    with pytest.raises(LedgerUnavailable):
        writer.initialize([reviewed_claim(knowledge_id="qa:unexpected")])

    with ProcessPoolExecutor(max_workers=4) as pool:
        outcomes = list(pool.map(_concurrent_append, [(dsn, claim)] * 8))
    assert sorted(outcomes) == ["ALREADY_CURRENT"] * 7 + ["COMMITTED"]

    def visible():
        return next(row for payload in reader.snapshot()
                    if (row := json.loads(payload))["knowledge_id"] == claim["knowledge_id"])

    assert visible()["status"] == "VERIFIED"
    tombstone = {"knowledge_id": claim["knowledge_id"], "status": "REVOKED"}
    with connect(dsn) as transaction:
        res = transaction.execute("SELECT hdvia_knowledge.append_revision(%s, %s, %s)",
                                  (claim["knowledge_id"], 1, Jsonb({"status": "REVOKED"})))
        assert res.fetchone() == ("STAGED",)
        assert visible()["status"] == "VERIFIED"
        transaction.rollback()
        assert visible()["status"] == "VERIFIED"
    assert writer.append(tombstone, expected_revision=1) == "COMMITTED"
    assert visible()["status"] == "REVOKED"
    assert writer.append(tombstone, expected_revision=1) == "ALREADY_CURRENT"
    assert writer.append({**claim, "revision": 2}, expected_revision=1) == "STALE_REVISION"
    assert writer.append({**claim, "revision": 3}, expected_revision=2) == "REVOKED_REQUIRES_REVIEW"


def test_runtime_readers_promoter_and_database_errors_fail_closed(postgres_dsn, tmp_path, monkeypatch):
    import knowledge_layer as layer
    from knowledge_promotion_engine import KnowledgePromotionEngine
    from psycopg import connect

    claim = reviewed_claim()
    seed = tmp_path / "seed.json"
    seed.write_text(json.dumps({"records": [claim]}))
    monkeypatch.setattr(layer, "TYPED_SEED_FILE", seed)
    monkeypatch.setenv("HDVIA_KNOWLEDGE_LEDGER_BACKEND", "postgres")
    monkeypatch.setenv("HDVIA_QA_KNOWLEDGE_DATABASE_URL", postgres_dsn)
    monkeypatch.delenv("VERCEL_ENV", raising=False)
    assert layer.load_typed_claims() == ()
    writer = PostgresKnowledgeLedger(postgres_dsn)
    writer.initialize([claim])
    assert layer.load_typed_claims()[0]["knowledge_id"] == claim["knowledge_id"]
    assert layer.exact_place_claims(["Mỹ Sơn"])[-1]["id"] == claim["knowledge_id"]
    assert writer.append({"knowledge_id": claim["knowledge_id"], "status": "REVOKED"},
                         expected_revision=1) == "COMMITTED"
    assert layer.load_typed_claims() == ()
    assert not any(row.get("id") == claim["knowledge_id"] for row in layer.exact_place_claims(["Mỹ Sơn"]))

    task = {key: claim[key] for key in ("entity", "entity_id", "question", "domain", "topic_id")}
    evidence = {"status": "VERIFIED", "selected": {"value": claim["value"]}, "evidence": claim["provenance"]}
    promoter = KnowledgePromotionEngine(tmp_path)
    promoted = promoter.promote(task, evidence)
    assert promoted["promoted"] and promoter.promote(task, evidence)["reason"] == "ALREADY_CURRENT"
    assert not promoter.path.exists()
    # Simulate an unavailable ledger after a cache was already populated.
    assert layer.load_typed_claims()
    with connect(postgres_dsn) as owner:
        owner.execute("UPDATE hdvia_knowledge.claim_revision SET payload=jsonb_set(payload, "
                      "'{provenance}', '42') WHERE claim_id=%s", (promoted["record"]["knowledge_id"],))
    assert layer.load_typed_claims() == ()
    with connect(postgres_dsn) as owner:
        owner.execute("ALTER SCHEMA hdvia_knowledge RENAME TO offline_qa_ledger")
    assert layer.load_typed_claims() == ()
    assert layer.load_verified_knowledge() == []
    assert not promoter.promote(task, evidence)["promoted"]

    monkeypatch.setenv("VERCEL_ENV", "production")
    assert layer.load_typed_claims() == ()
    assert promoter.promote(task, evidence)["reason"] == "LEDGER_UNAVAILABLE"


def test_backfill_rollback_leaves_ledger_unready(postgres_dsn):
    ledger = PostgresKnowledgeLedger(postgres_dsn)
    claim = reviewed_claim()
    with pytest.raises(LedgerUnavailable):
        ledger.initialize([claim, claim])
    with pytest.raises(LedgerUnavailable):
        ledger.snapshot()
    ledger.initialize([claim])
    assert len(ledger.snapshot()) == 1


def test_runtime_role_cannot_bypass_revision_function(postgres_dsn):
    from psycopg import connect, errors, sql
    from psycopg.types.json import Jsonb

    ledger = PostgresKnowledgeLedger(postgres_dsn)
    claim = reviewed_claim()
    ledger.initialize([claim])
    role = sql.Identifier("hdvia_qa_role_" + uuid4().hex)
    with connect(postgres_dsn, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE ROLE {} NOLOGIN").format(role))
        try:
            admin.execute(sql.SQL("GRANT USAGE ON SCHEMA hdvia_knowledge TO {}").format(role))
            admin.execute(sql.SQL("GRANT SELECT ON hdvia_knowledge.current_claim, "
                                  "hdvia_knowledge.ledger_version TO {}").format(role))
            admin.execute(sql.SQL("GRANT EXECUTE ON FUNCTION hdvia_knowledge.append_revision"
                                  "(text,integer,jsonb) TO {}").format(role))
            admin.execute(sql.SQL("SET ROLE {}").format(role))
            with pytest.raises(errors.InsufficientPrivilege):
                admin.execute("UPDATE hdvia_knowledge.ledger_version SET generation=0")
            with pytest.raises(errors.InsufficientPrivilege):
                admin.execute("DELETE FROM hdvia_knowledge.claim_revision")
            assert admin.execute("SELECT status FROM (SELECT payload->>'status' AS status "
                                 "FROM hdvia_knowledge.current_claim) c").fetchone() == ("VERIFIED",)
            assert admin.execute("SELECT hdvia_knowledge.append_revision(%s,%s,%s)",
                                 (claim["knowledge_id"], 1, Jsonb({"status": "REVOKED"}))).fetchone() == ("STAGED",)
        finally:
            admin.execute("RESET ROLE")
            admin.execute(sql.SQL("DROP OWNED BY {}").format(role))
            admin.execute(sql.SQL("DROP ROLE {}").format(role))
    assert json.loads(ledger.snapshot()[0])["status"] == "REVOKED"


def _concurrent_checkpoint(args):
    from task_checkpoint_store import PostgresTaskCheckpoints
    dsn, key, payload = args
    return PostgresTaskCheckpoints(PostgresKnowledgeLedger(dsn)).append(
        key, payload, expected_revision=0)


def test_shared_task_checkpoint_replay_and_restart(postgres_dsn):
    from task_checkpoint_store import PostgresTaskCheckpoints
    from psycopg import connect
    from psycopg.types.json import Jsonb

    key = "qa:shared:task"
    payload = {"stage": "HELD", "execution_authorized": False}
    reader = PostgresTaskCheckpoints(PostgresKnowledgeLedger(postgres_dsn))
    assert reader.current(key) is None
    with ProcessPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(_concurrent_checkpoint, [(postgres_dsn, key, payload)] * 8))
    assert sorted(results) == ["ALREADY_CURRENT"] * 7 + ["COMMITTED"]
    restarted = PostgresTaskCheckpoints(PostgresKnowledgeLedger(postgres_dsn))
    assert restarted.current(key) == {"task_key": key, "revision": 1, "payload": payload}
    next_payload = {**payload, "stage": "EVIDENCE_STAGED"}
    with connect(postgres_dsn) as conn:
        status = conn.execute("SELECT hdvia_knowledge.append_task_checkpoint(%s,%s,%s)",
                              (key, 1, Jsonb(next_payload))).fetchone()[0]
        assert status == "STAGED"
        assert reader.current(key)["revision"] == 1
        conn.rollback()
    assert reader.current(key)["revision"] == 1
    assert restarted.append(key, next_payload, expected_revision=1) == "COMMITTED"
    assert reader.current(key)["revision"] == 2
    assert reader.append(key, payload, expected_revision=1) == "STALE_REVISION"


def test_task_checkpoint_fails_closed(postgres_dsn, monkeypatch):
    from task_checkpoint_store import configured_task_checkpoints
    from psycopg import connect

    monkeypatch.setenv("HDVIA_TASK_CHECKPOINT_BACKEND", "postgres")
    monkeypatch.setenv("HDVIA_KNOWLEDGE_LEDGER_BACKEND", "postgres")
    monkeypatch.setenv("HDVIA_QA_KNOWLEDGE_DATABASE_URL", postgres_dsn)
    monkeypatch.delenv("VERCEL_ENV", raising=False)
    store = configured_task_checkpoints()
    assert store.append("qa:test", {"stage": "HELD"}, expected_revision=0) == "COMMITTED"
    with connect(postgres_dsn) as owner:
        owner.execute("ALTER TABLE hdvia_knowledge.task_checkpoint_revision RENAME TO offline_task_checkpoint")
    with pytest.raises(LedgerUnavailable):
        store.current("qa:test")
    with pytest.raises(LedgerUnavailable):
        store.append("qa:test", {"stage": "HELD"}, expected_revision=1)
    monkeypatch.setenv("VERCEL_ENV", "production")
    with pytest.raises(LedgerUnavailable):
        configured_task_checkpoints()
    with pytest.raises(LedgerUnavailable):
        store.current("qa:test")


def test_completion_ledger_shared_across_runtime_roots(postgres_dsn, tmp_path, monkeypatch):
    from research_completion_ledger import ResearchCompletionLedger
    from psycopg import connect

    monkeypatch.setenv("HDVIA_TASK_CHECKPOINT_BACKEND", "postgres")
    monkeypatch.setenv("HDVIA_KNOWLEDGE_LEDGER_BACKEND", "postgres")
    monkeypatch.setenv("HDVIA_QA_KNOWLEDGE_DATABASE_URL", postgres_dsn)
    monkeypatch.delenv("VERCEL_ENV", raising=False)
    a = ResearchCompletionLedger(tmp_path / "a")
    b = ResearchCompletionLedger(tmp_path / "b")
    task = {"task_id": "qa:task", "entity_id": "qa:entity", "entity": "Fixture",
            "domain": "HISTORY", "question": "Fixture question?", "topic_id": "topic:09"}
    evidence = {"status": "CANDIDATE", "source_count": 1}
    first = a.mark(task, {"decision": "ESCALATE"}, evidence)
    assert b.get(task) == first
    assert b.mark(task, {"decision": "ESCALATE"}, evidence)["idempotent"] is True
    done = b.mark(task, {"decision": "DONE"}, evidence)
    assert done["previous_record_id"] == first["record_id"]
    assert ResearchCompletionLedger(tmp_path / "restart").get(task) == done
    reopened = a.mark(task, {"decision": "ESCALATE"}, evidence)
    assert reopened["record_id"] != first["record_id"]
    assert b.get(task) == reopened
    assert not a.path.exists() and not b.path.exists()
    with connect(postgres_dsn) as conn:
        assert conn.execute("SELECT count(*) FROM hdvia_knowledge.task_checkpoint_revision "
                            "WHERE task_key=%s", ("completion:" + first["completion_id"],)).fetchone()[0] == 3
        conn.execute("ALTER TABLE hdvia_knowledge.task_checkpoint_revision RENAME TO offline_task_checkpoint")
    with pytest.raises(LedgerUnavailable):
        a.get(task)
    with pytest.raises(LedgerUnavailable):
        b.mark(task, {"decision": "DONE"}, evidence)
    assert not a.path.exists() and not b.path.exists()


def test_evidence_candidates_shared_across_workers(postgres_dsn, tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from research_evidence_ledger import ResearchEvidenceLedger
    from psycopg import connect

    monkeypatch.setenv("HDVIA_TASK_CHECKPOINT_BACKEND", "postgres")
    monkeypatch.setenv("HDVIA_KNOWLEDGE_LEDGER_BACKEND", "postgres")
    monkeypatch.setenv("HDVIA_QA_KNOWLEDGE_DATABASE_URL", postgres_dsn)
    monkeypatch.delenv("VERCEL_ENV", raising=False)
    task = {"entity_id": "qa:evidence", "domain": "HISTORY", "question": "Fixture?",
            "topic_id": "topic:09", "related_entity_id": "qa:related"}
    obs = {"source": "fixture", "source_url": "https://example.invalid/source",
           "revision_id": 123, "value": {"title": "Fixture"}}
    workers = [ResearchEvidenceLedger(tmp_path / str(i)) for i in range(8)]
    def write(worker):
        return worker.record(task, [obs], status="CANDIDATE_REVIEW")
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(write, workers))
    assert sum(r["written"] for r in results) == 1
    assert sum(r["skipped_existing"] for r in results) == 7
    evidence_id, = results[0]["evidence_ids"]
    assert all(r["evidence_ids"] == [evidence_id] for r in results)
    reader = ResearchEvidenceLedger(tmp_path / "reader")
    row = reader.get_shared(evidence_id)
    assert row["publication_status"] == "NOT_PUBLISHED"
    assert row["evidence_status"] == "CANDIDATE_REVIEW"
    assert row["topic_id"] == task["topic_id"] and row["related_entity_id"] == task["related_entity_id"]
    assert reader.record(task, [{**obs, "accessed_at": "2026-12-13"}])["written"] == 0
    assert reader.get_shared(evidence_id) == row
    other = reader.record({**task, "related_entity_id": "qa:other"}, [obs])
    assert other["written"] == 1 and other["evidence_ids"] != [evidence_id]
    assert reader.get_shared(other["evidence_ids"][0])["related_entity_id"] == "qa:other"
    assert not any(w.path.exists() for w in [*workers, reader])
    with connect(postgres_dsn) as conn:
        assert conn.execute("SELECT count(*) FROM hdvia_knowledge.task_checkpoint_revision "
                            "WHERE task_key=%s", ("evidence:" + evidence_id,)).fetchone()[0] == 1
        conn.execute("ALTER TABLE hdvia_knowledge.task_checkpoint_revision RENAME TO offline_evidence_checkpoint")
    with pytest.raises(LedgerUnavailable):
        reader.get_shared(evidence_id)
    with pytest.raises(LedgerUnavailable):
        reader.record(task, [obs])
    assert not reader.path.exists()


def test_shared_catalog_reference_producer_to_conversation(postgres_dsn, tmp_path, monkeypatch):
    from intelligence_orchestrator import IntelligenceOrchestrator
    from knowledge_sync_engine import KnowledgeSyncEngine
    from research_evidence_ledger import ResearchEvidenceLedger
    from research_brain import task_identity
    from psycopg import connect

    monkeypatch.setenv("HDVIA_TASK_CHECKPOINT_BACKEND", "postgres")
    monkeypatch.setenv("HDVIA_KNOWLEDGE_LEDGER_BACKEND", "postgres")
    monkeypatch.setenv("HDVIA_QA_KNOWLEDGE_DATABASE_URL", postgres_dsn)
    monkeypatch.delenv("VERCEL_ENV", raising=False)
    task = {"entity_id": "qa:catalog", "entity": "Fixture", "domain": "HISTORY", "question": "Fixture?"}
    task["task_id"] = task_identity(task)
    assessment = {"status": "EXACT_TITLE_REVIEW_REQUIRED", "title": "Fixture",
                  "page_id": 12, "revision": 123, "reference_only": True,
                  "claim_verified": False, "publication_authorized": False}
    producer = IntelligenceOrchestrator.__new__(IntelligenceOrchestrator)
    producer.evidence_ledger = ResearchEvidenceLedger(tmp_path / "producer")
    producer.knowledge_sync = KnowledgeSyncEngine(tmp_path / "producer")
    assert producer._sync_catalog_assessment(task, assessment) == (1, 1)
    assert producer._sync_catalog_assessment(task, assessment) == (0, 0)
    consumer = IntelligenceOrchestrator.__new__(IntelligenceOrchestrator)
    consumer.knowledge_sync = KnowledgeSyncEngine(tmp_path / "consumer")
    recognition = {"entities": [{"entity_id": task["entity_id"], "name": "Fixture"}]}
    answer = consumer.answer_reference(task["question"], recognition)
    assert answer["source_url"].endswith("123") and answer["verified"] is False
    assert answer["publication_authorized"] is False
    assert consumer.answer_reference(task["question"], recognition) == answer
    assert consumer.answer_reference("Different question?", recognition) is None
    # A valid source pointer from a different question/facet on the same
    # subject cannot be re-used as evidence for this task.
    old = producer.knowledge_sync._shared_reference(task["task_id"])["payload"]
    other_task = {**task, "question": "Other history question?", "topic_id":"topic:09"}
    other_task["task_id"] = task_identity(other_task)
    observation={"source":"wikipedia","revision_id":123,
                 "source_url":"https://vi.wikipedia.org/w/index.php?oldid=123",
                 "value":{k:assessment[k] for k in ("title","page_id","revision","reference_only")}}
    wrong_id, = producer.evidence_ledger.record(other_task,[observation],status="CANDIDATE_REVIEW")["evidence_ids"]
    with pytest.raises(LedgerUnavailable):
        producer.knowledge_sync.stage_shared_catalog_reference(old["entry"],wrong_id)
    wrong_entry={**old["entry"],"question":other_task["question"],"topic_id":"topic:09"}
    with pytest.raises(LedgerUnavailable):
        producer.knowledge_sync.stage_shared_catalog_reference(wrong_entry,wrong_id)
    # Explicit mismatched observation scope must not be accepted either.
    wrong_scope_id, = producer.evidence_ledger.record(task,[{**observation,"entity_id":"qa:other"}],
                                                      status="CANDIDATE_REVIEW")["evidence_ids"]
    with pytest.raises(LedgerUnavailable):
        producer.knowledge_sync.stage_shared_catalog_reference(old["entry"],wrong_scope_id)

    assert consumer.knowledge_sync.select_conversation_reference([task["task_id"]], entity_id="qa:other") is None
    assert producer._sync_catalog_assessment(task, {**assessment, "revision": 124}) == (1, 1)
    assert producer._sync_catalog_assessment(task, assessment) == (0, 0)
    assert consumer.answer_reference(task["question"], recognition)["source_url"].endswith("124")
    with connect(postgres_dsn) as conn:
        assert conn.execute("SELECT count(*) FROM hdvia_knowledge.task_checkpoint_revision "
                            "WHERE task_key LIKE 'reference-consumer:%%'").fetchone()[0] == 2
        conn.execute("ALTER TABLE hdvia_knowledge.task_checkpoint_revision RENAME TO offline_catalog_checkpoint")
    assert consumer.answer_reference(task["question"], recognition) is None
    with pytest.raises(LedgerUnavailable):
        producer._sync_catalog_assessment(task, assessment)
    assert not producer.evidence_ledger.path.exists()
    assert not consumer.knowledge_sync.catalog_references.exists()
    assert not consumer.knowledge_sync.state.with_name("reference_consumer_receipts.jsonl").exists()


def test_shared_knowledge_event_dispatch_and_replay(postgres_dsn, tmp_path, monkeypatch):
    from knowledge_event_bus import KnowledgeEventBus
    from knowledge_sync_engine import KnowledgeSyncEngine
    from task_checkpoint_store import configured_task_checkpoints
    from psycopg import connect

    monkeypatch.setenv("HDVIA_TASK_CHECKPOINT_BACKEND", "postgres")
    monkeypatch.setenv("HDVIA_KNOWLEDGE_LEDGER_BACKEND", "postgres")
    monkeypatch.setenv("HDVIA_QA_KNOWLEDGE_DATABASE_URL", postgres_dsn)
    monkeypatch.delenv("VERCEL_ENV", raising=False)
    claim = reviewed_claim()
    ledger = PostgresKnowledgeLedger(postgres_dsn)
    ledger.initialize([claim])
    claim = ledger.current(claim["knowledge_id"])
    producer = KnowledgeEventBus(tmp_path / "producer")
    event = producer.publish("KNOWLEDGE_VERIFIED", claim)
    assert producer.publish("KNOWLEDGE_VERIFIED", claim) == event
    consumer = KnowledgeSyncEngine(tmp_path / "consumer")
    store = configured_task_checkpoints()
    assert store.current("knowledge-dispatch:" + event["event_id"]) is None
    assert consumer.sync()["processed"] == 1
    receipt = store.current("knowledge-dispatch:" + event["event_id"])["payload"]
    assert receipt["status"] == "READY_FOR_DOWNSTREAM_CONSUMPTION"
    assert receipt["consumer_confirmed"] is False and len(receipt["targets"]) == 5
    assert KnowledgeSyncEngine(tmp_path / "restart").sync()["processed"] == 0
    stale = producer.publish("KNOWLEDGE_VERIFIED", {**claim, "value": "Conflicting fixture"})
    assert ledger.append({"knowledge_id":claim["knowledge_id"], "status":"REVOKED"}, expected_revision=claim["revision"]) == "COMMITTED"
    assert consumer.sync()["processed"] == 1
    held = store.current("knowledge-dispatch:" + stale["event_id"])["payload"]
    assert held["status"] == "SUPERSEDED_OR_REVOKED_OR_CONFLICT" and held["targets"] == []
    assert not producer.path.exists() and not consumer.state.exists()
    with connect(postgres_dsn) as conn:
        conn.execute("ALTER TABLE hdvia_knowledge.task_checkpoint_revision RENAME TO offline_dispatch_checkpoint")
    with pytest.raises(LedgerUnavailable):
        consumer.sync()
    with pytest.raises(LedgerUnavailable):
        producer.publish("KNOWLEDGE_VERIFIED", claim)
    assert not producer.path.exists() and not consumer.state.exists()


@pytest.mark.usefixtures("model_research_stop")
def test_shared_pipeline_replays_after_commit_before_event(postgres_dsn, tmp_path, monkeypatch):
    from internet_acquisition_pipeline import run
    from knowledge_event_bus import KnowledgeEventBus
    from knowledge_sync_engine import KnowledgeSyncEngine
    from knowledge_promotion_engine import KnowledgePromotionEngine
    from task_checkpoint_store import configured_task_checkpoints

    monkeypatch.setenv("HDVIA_TASK_CHECKPOINT_BACKEND", "postgres")
    monkeypatch.setenv("HDVIA_KNOWLEDGE_LEDGER_BACKEND", "postgres")
    monkeypatch.setenv("HDVIA_QA_KNOWLEDGE_DATABASE_URL", postgres_dsn)
    monkeypatch.delenv("VERCEL_ENV", raising=False)
    claim = reviewed_claim()
    ledger = PostgresKnowledgeLedger(postgres_dsn)
    ledger.initialize([claim])
    task = {key: claim[key] for key in ("entity", "entity_id", "question", "domain", "topic_id")}
    evidence = {"status": "VERIFIED", "selected": {"value": claim["value"]},
                "evidence": claim["provenance"]}
    class Collector:
        def collect(self, task, limit):
            return {"sources": [], "observations": evidence["evidence"]}
    class Validator:
        def validate_observations(self, observations):
            return {"observations": observations}
    class Assessor:
        def assess(self, observations, domain):
            return evidence
    producer = KnowledgePromotionEngine(tmp_path / "producer")
    bus = KnowledgeEventBus(tmp_path / "producer")
    sync = KnowledgeSyncEngine(tmp_path / "consumer")
    real_publish = bus.publish
    def fail_publish(*args, **kwargs):
        raise LedgerUnavailable("Simulated interruption before event")
    monkeypatch.setattr(bus, "publish", fail_publish)
    with pytest.raises(LedgerUnavailable):
        run(task, Collector(), Validator(), Assessor(), producer, bus, sync)
    retained = producer.promote(task, evidence)
    assert retained["reason"] == "ALREADY_CURRENT"
    event_id = bus.identity("KNOWLEDGE_VERIFIED", retained["record"])
    store = configured_task_checkpoints()
    assert store.current("knowledge-event:" + event_id) is None
    monkeypatch.setattr(bus, "publish", real_publish)
    recovered = run(task, Collector(), Validator(), Assessor(), producer, bus, sync)
    assert recovered["promotion"]["reason"] == "ALREADY_CURRENT"
    assert len(recovered["events"]) == 2 and recovered["sync"]["processed"] == 2
    assert store.current("knowledge-dispatch:" + event_id)["payload"]["consumer_confirmed"] is False
    restarted = run(task, Collector(), Validator(), Assessor(), producer,
                    KnowledgeEventBus(tmp_path / "restart"), KnowledgeSyncEngine(tmp_path / "restart"))
    assert restarted["events"] == recovered["events"]
    assert restarted["sync"]["processed"] == 0
    assert ledger.current(retained["record"]["knowledge_id"]) == retained["record"]


def test_shared_learning_memory_preserves_research_scope(postgres_dsn, tmp_path, monkeypatch):
    from autonomous_learning_memory import AutonomousLearningMemory
    from concurrent.futures import ThreadPoolExecutor
    from psycopg import connect

    monkeypatch.setenv("HDVIA_TASK_CHECKPOINT_BACKEND", "postgres")
    monkeypatch.setenv("HDVIA_KNOWLEDGE_LEDGER_BACKEND", "postgres")
    monkeypatch.setenv("HDVIA_QA_KNOWLEDGE_DATABASE_URL", postgres_dsn)
    monkeypatch.delenv("VERCEL_ENV", raising=False)
    task = {"entity_id":"qa:place", "question":"Fixture?", "domain":"HISTORY",
            "topic_id":"topic:09", "question_id":"qa:question", "related_entity_id":"qa:related"}
    decision = {"decision":"ESCALATE"}
    stats = {"source_count":1,"status":"CANDIDATE"}
    workers = [AutonomousLearningMemory(tmp_path / str(i)) for i in range(8)]
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda worker: worker.remember(task, decision, stats), workers))
    assert sum(not r.get("idempotent", False) for r in results) == 1
    reader = AutonomousLearningMemory(tmp_path / "restart")
    row = reader.get_shared(task, decision)
    assert row["source_stats"] == stats and row["question_id"] == task["question_id"]
    assert reader.remember(task, decision, {"source_count":9})["idempotent"] is True
    assert reader.get_shared(task, decision) == row
    other = {**task,"related_entity_id":"qa:other"}
    assert reader.get_shared(other, decision) is None
    assert reader.remember(other, decision, stats)["memory_id"] != row["memory_id"]
    assert reader.get_shared(task, {"decision":"DONE"}) is None
    assert reader.remember(task, {"decision":"DONE"}, stats)["decision"] == "DONE"
    assert reader.get_shared(task, decision) == row
    assert not any(w.path.exists() for w in [*workers, reader])
    with connect(postgres_dsn) as conn:
        conn.execute("ALTER TABLE hdvia_knowledge.task_checkpoint_revision RENAME TO offline_learning_memory")
    with pytest.raises(LedgerUnavailable):
        reader.get_shared(task, decision)
    with pytest.raises(LedgerUnavailable):
        reader.remember(task, decision, stats)
    assert not reader.path.exists()


def test_shared_memory_brain_task_queue_revision_and_restart(postgres_dsn, tmp_path, monkeypatch):
    from memory_brain import MemoryBrain
    from psycopg import connect

    monkeypatch.setenv("HDVIA_TASK_CHECKPOINT_BACKEND", "postgres")
    monkeypatch.setenv("HDVIA_KNOWLEDGE_LEDGER_BACKEND", "postgres")
    monkeypatch.setenv("HDVIA_QA_KNOWLEDGE_DATABASE_URL", postgres_dsn)
    monkeypatch.delenv("VERCEL_ENV", raising=False)
    a = MemoryBrain(tmp_path / "a", runtime_root=tmp_path / "a")
    b = MemoryBrain(tmp_path / "b", runtime_root=tmp_path / "b")
    task = {"task_id":"qa:task", "entity_id":"qa:place", "domain":"HISTORY",
            "question":"Fixture?", "topic_id":"topic:09", "review_only":True,
            "publication_policy":"REVIEW_REQUIRED","execution_authorized":False}
    first = a.remember_task(task)
    assert first["_shared_task_revision"] == 1
    assert b.refresh()["tasks"]["qa:task"] == first
    advanced = a.remember_task({**first,"advance_checkpoint":{"synced":True}})
    assert advanced["_shared_task_revision"] == 2
    with pytest.raises(LedgerUnavailable):
        b.remember_task({**first,"advance_checkpoint":{"synced":False}})
    assert b.remember_task(task) == advanced
    with pytest.raises(LedgerUnavailable):
        b.remember_task({**advanced,"execution_authorized":True})
    with pytest.raises(LedgerUnavailable):
        b.remember_task({**advanced,"advance_checkpoint":{"synced":False}})
    with pytest.raises(LedgerUnavailable):
        b.remember_task({**advanced,"topic_id":"topic:10"})
    b.remember_task({**task,"task_id":"qa:other","question":"Another fixture?"})
    restarted = MemoryBrain(tmp_path / "restart", runtime_root=tmp_path / "restart")
    assert restarted.data["tasks"]["qa:task"] == advanced
    assert len(restarted.data["tasks"]) == 2
    assert not a.path.exists() and not b.path.exists()
    with connect(postgres_dsn) as conn:
        conn.execute("ALTER TABLE hdvia_knowledge.task_checkpoint_revision RENAME TO offline_shared_tasks")
    with pytest.raises(LedgerUnavailable):
        restarted.refresh()
    with pytest.raises(LedgerUnavailable):
        restarted.remember_task(task)
    assert not restarted.path.exists()


def test_shared_cognition_records_actual_claim_selection(postgres_dsn, tmp_path, monkeypatch):
    from knowledge_cognition import plan_query, synthesize
    from knowledge_recognition import recognize
    from knowledge_event_bus import KnowledgeEventBus
    from knowledge_sync_engine import KnowledgeSyncEngine, confirm_cognition_selection
    from psycopg import connect

    monkeypatch.setenv("HDVIA_TASK_CHECKPOINT_BACKEND", "postgres")
    monkeypatch.setenv("HDVIA_KNOWLEDGE_LEDGER_BACKEND", "postgres")
    monkeypatch.setenv("HDVIA_QA_KNOWLEDGE_DATABASE_URL", postgres_dsn)
    monkeypatch.delenv("VERCEL_ENV", raising=False)
    claim = reviewed_claim()
    ledger = PostgresKnowledgeLedger(postgres_dsn)
    ledger.initialize([claim])
    current = ledger.current(claim["knowledge_id"])
    event = KnowledgeEventBus(tmp_path / "producer").publish("KNOWLEDGE_VERIFIED", current)
    assert KnowledgeSyncEngine(tmp_path / "sync").sync()["processed"] == 1
    query = "Lịch sử Mỹ Sơn"
    plan = plan_query(query, recognize(query), "DESTINATION")
    assert plan
    result = synthesize(plan)
    evidence = next(row for row in result["knowledge_evidence"] if claim["knowledge_id"] in row["claim_ids"])
    assert claim["value"] in result["answer"]
    assert evidence["claim_revisions"] == [{"knowledge_id":claim["knowledge_id"],"revision":1}]
    assert synthesize(plan)["answer"] == result["answer"]
    with connect(postgres_dsn) as conn:
        rows = conn.execute("SELECT payload FROM hdvia_knowledge.task_checkpoint_revision "
                            "WHERE task_key LIKE 'knowledge-consumer:%%'").fetchall()
    assert len(rows) == 1
    receipt = rows[0][0]
    assert receipt["dispatch_event_id"] == event["event_id"]
    assert receipt["consumer"] == "COGNITION_FACET" and receipt["ui_delivery_confirmed"] is False
    assert "question" not in receipt and "answer" not in receipt
    assert ledger.append({"knowledge_id":claim["knowledge_id"],"status":"REVOKED"},expected_revision=1) == "COMMITTED"
    assert not confirm_cognition_selection(claim["entity_id"],claim["topic_id"],
        {"claim_ids":[claim["knowledge_id"]],"claim_revisions":evidence["claim_revisions"]})
    assert claim["value"] not in synthesize(plan)["answer"]


def test_shared_catalog_advance_excludes_concurrent_worker_and_resumes(postgres_dsn, tmp_path, monkeypatch):
    from intelligence_orchestrator import IntelligenceOrchestrator
    from memory_brain import MemoryBrain
    from research_evidence_ledger import ResearchEvidenceLedger
    from knowledge_sync_engine import KnowledgeSyncEngine
    from research_brain import task_identity

    monkeypatch.setenv("HDVIA_TASK_CHECKPOINT_BACKEND", "postgres")
    monkeypatch.setenv("HDVIA_KNOWLEDGE_LEDGER_BACKEND", "postgres")
    monkeypatch.setenv("HDVIA_QA_KNOWLEDGE_DATABASE_URL", postgres_dsn)
    monkeypatch.delenv("VERCEL_ENV", raising=False)
    task = {"entity_id":"qa:catalog-lock", "entity":"Fixture", "domain":"HISTORY",
            "question":"Fixture?", "publication_policy":"REVIEW_REQUIRED",
            "catalog_reference_review":True, "next_task_ids":[]}
    task["task_id"] = task_identity(task)
    assessment = {"status":"EXACT_TITLE_REVIEW_REQUIRED","title":"Fixture","page_id":12,
                  "revision":123,"reference_only":True,"claim_verified":False,
                  "publication_authorized":False}
    calls = []
    class Collector:
        def review_catalog_reference(self, task):
            calls.append(task["task_id"])
            return assessment
    def worker(root):
        orch = IntelligenceOrchestrator.__new__(IntelligenceOrchestrator)
        orch.memory = MemoryBrain(root, runtime_root=root)
        orch.evidence_ledger = ResearchEvidenceLedger(root)
        orch.knowledge_sync = KnowledgeSyncEngine(root)
        orch.collector = Collector()
        return orch
    a, b = worker(tmp_path / "a"), worker(tmp_path / "b")
    a.memory.remember_task(task)
    with a.memory._shared.catalog_execution_guard(task["task_id"]) as acquired:
        assert acquired
        busy = b.advance_catalog_review(task["task_id"], max_steps=1)
        assert busy["advance_status"] == "HOLD_CONCURRENT_WORK"
        assert busy["provider_attempts"] == 0 and not calls
    # A lost process/transaction releases the guard; later work resumes.
    with pytest.raises(RuntimeError):
        with a.memory._shared.catalog_execution_guard(task["task_id"]) as acquired:
            assert acquired
            raise RuntimeError("Simulated interruption")
    first = b.advance_catalog_review(task["task_id"], max_steps=1)
    assert first["stage"] == "FOLLOWUP_PENDING" and first["provider_attempts"] == 1
    assert first["evidence_records"] == 1 and first["sync_processed"] == 1
    c = worker(tmp_path / "restart")
    assert c.memory.data["tasks"][task["task_id"]]["advance_checkpoint"]["synced"] is True
    resumed = c.advance_catalog_review(task["task_id"], max_steps=1)
    assert resumed["advance_status"] == "HOLD_NO_PENDING_FOLLOWUP"
    assert resumed["provider_attempts"] == 0 and calls == [task["task_id"]]
    assert not c.memory.path.exists()


@pytest.mark.usefixtures("model_research_stop")
def test_shared_general_executor_rechecks_lock_and_retained_review(postgres_dsn, tmp_path, monkeypatch):
    from types import SimpleNamespace
    import intelligence_orchestrator as module
    from memory_brain import MemoryBrain
    from research_completion_ledger import ResearchCompletionLedger
    from research_brain import task_identity

    monkeypatch.setenv("HDVIA_TASK_CHECKPOINT_BACKEND", "postgres")
    monkeypatch.setenv("HDVIA_KNOWLEDGE_LEDGER_BACKEND", "postgres")
    monkeypatch.setenv("HDVIA_QA_KNOWLEDGE_DATABASE_URL", postgres_dsn)
    monkeypatch.delenv("VERCEL_ENV", raising=False)
    task = {"entity_id":"qa:general", "entity":"Fixture", "domain":"HISTORY",
            "question":"Fixture?", "publication_policy":"REVIEW_REQUIRED"}
    task["task_id"] = task_identity(task)
    a = MemoryBrain(tmp_path / "a", runtime_root=tmp_path / "a")
    b = module.IntelligenceOrchestrator.__new__(module.IntelligenceOrchestrator)
    b.memory = MemoryBrain(tmp_path / "b", runtime_root=tmp_path / "b")
    b.completion_ledger = ResearchCompletionLedger(tmp_path / "b")
    b.capabilities = SimpleNamespace(plan=lambda *args, **kwargs: {})
    b.context = SimpleNamespace(classify=lambda *args, **kwargs: {})
    b.temporal = SimpleNamespace(analyze=lambda *args, **kwargs: {})
    for name in ("collector","validation","evidence","promoter","events","knowledge_sync"):
        setattr(b, name, None)
    calls = []
    def interrupt(task, *args, **kwargs):
        calls.append(task["task_id"])
        raise RuntimeError("Simulated research interruption")
    monkeypatch.setattr(module, "run_internet_pipeline", interrupt)
    a.remember_task(task)
    def execute(row):
        return b.execute_research_cycle({"research":{"tasks":[dict(row)]}}, max_tasks=1)
    with a._shared.catalog_execution_guard(task["task_id"]) as acquired:
        assert acquired
        busy = execute(task)
        assert busy["skipped_busy_tasks"] == 1 and busy["executed_tasks"] == 0
        assert not calls
    blocked = execute({**task,"publication_policy":"AUTO"})
    assert blocked["skipped_held_tasks"] == 1 and not calls
    with pytest.raises(RuntimeError, match="Simulated research interruption"):
        execute(task)
    assert calls == [task["task_id"]]
    # The guard releases on an exception. A retained terminal result written
    # by another worker is checked again under the lock before fetching.
    ResearchCompletionLedger(tmp_path / "a").mark(task, {"decision":"DONE"}, {"status":"VERIFIED"})
    completed = execute(task)
    assert completed["skipped_completed_tasks"] == 1 and completed["executed_tasks"] == 0
    assert calls == [task["task_id"]]


@pytest.mark.usefixtures("model_research_stop")
def test_shared_followups_persist_before_parent_completion(postgres_dsn, tmp_path, monkeypatch):
    from types import SimpleNamespace
    import intelligence_orchestrator as module
    from memory_brain import MemoryBrain
    from research_completion_ledger import ResearchCompletionLedger
    from research_brain import ResearchBrain, task_identity
    from autonomous_learning_memory import AutonomousLearningMemory

    monkeypatch.setenv("HDVIA_TASK_CHECKPOINT_BACKEND", "postgres")
    monkeypatch.setenv("HDVIA_KNOWLEDGE_LEDGER_BACKEND", "postgres")
    monkeypatch.setenv("HDVIA_QA_KNOWLEDGE_DATABASE_URL", postgres_dsn)
    monkeypatch.delenv("VERCEL_ENV", raising=False)
    task = {"entity_id":"qa:parent", "entity":"Fixture", "domain":"HISTORY",
            "question":"Fixture parent?", "publication_policy":"REVIEW_REQUIRED"}
    task["task_id"] = task_identity(task)
    children = [{"entity_id":task["entity_id"],"entity":task["entity"],"domain":"HISTORY",
                 "question":"Fixture child "+str(i),"parent_task_id":task["task_id"],
                 "publication_policy":"REVIEW_REQUIRED","curator_approved_for_publication":False}
                for i in range(3)]
    root = tmp_path / "producer"
    orch = module.IntelligenceOrchestrator.__new__(module.IntelligenceOrchestrator)
    orch.memory = MemoryBrain(root, runtime_root=root)
    orch.completion_ledger = ResearchCompletionLedger(root)
    orch.learning_memory = AutonomousLearningMemory(root)
    orch.research = ResearchBrain()
    orch.capabilities = SimpleNamespace(plan=lambda *args, **kwargs: {})
    orch.context = SimpleNamespace(classify=lambda *args, **kwargs: {})
    orch.temporal = SimpleNamespace(analyze=lambda *args, **kwargs: {})
    orch.adaptive = SimpleNamespace(followups=lambda *args: children)
    from research_result_evaluator import ResearchResultEvaluator
    orch.evaluator = ResearchResultEvaluator()
    orch.evidence_ledger = SimpleNamespace(record=lambda *args, **kwargs: {"written":0})
    for name in ("collector","validation","evidence","promoter","events","knowledge_sync"):
        setattr(orch, name, None)
    monkeypatch.setattr(module,"run_internet_pipeline",lambda *args, **kwargs: {
        "evidence":{"status":"CANDIDATE_REVIEW"},"promotion":{},"fetch":{},"validation":{}})
    orch.memory.remember_task(task)
    mark = orch.completion_ledger.mark
    def fail_mark(*args, **kwargs):
        reader = MemoryBrain(tmp_path / "reader")
        assert all(task_identity(child) in reader.data["tasks"] for child in children)
        raise RuntimeError("Simulated interruption before completion")
    monkeypatch.setattr(orch.completion_ledger,"mark",fail_mark)
    def execute():
        return orch.execute_research_cycle({"research":{"tasks":[dict(task)]}},
                                           max_tasks=1,followup_task_limit=1)
    with pytest.raises(RuntimeError, match="Simulated interruption before completion"):
        execute()
    assert orch.completion_ledger.get(task) is None
    monkeypatch.setattr(orch.completion_ledger,"mark",mark)
    result = execute()
    assert result["next_research_tasks"] == 1 and result["durably_queued_followups"] == 3
    assert result["collected"][0]["evaluation"]["quality_state"] == "WAITING_CURATOR"
    assert result["collected"][0]["evaluation"]["quality_gap_closed"] is False
    assert orch.completion_ledger.is_completed(task)
    reader = MemoryBrain(tmp_path / "restart")
    assert len(reader.data["tasks"]) == 4
    assert all(reader.data["tasks"][task_identity(child)]["_shared_task_revision"] == 1 for child in children)
    assert all(reader.data["tasks"][task_identity(child)]["publication_policy"] == "REVIEW_REQUIRED" for child in children)
    assert execute()["skipped_completed_tasks"] == 1


def test_shared_source_reference_inventory_and_scope(postgres_dsn,tmp_path,monkeypatch):
    from memory_brain import MemoryBrain
    from psycopg import connect

    monkeypatch.setenv("HDVIA_TASK_CHECKPOINT_BACKEND","postgres")
    monkeypatch.setenv("HDVIA_KNOWLEDGE_LEDGER_BACKEND","postgres")
    monkeypatch.setenv("HDVIA_QA_KNOWLEDGE_DATABASE_URL",postgres_dsn)
    monkeypatch.delenv("VERCEL_ENV",raising=False)
    a=MemoryBrain(tmp_path/"a")
    b=MemoryBrain(tmp_path/"b")
    task={"entity_id":"qa:source","domain":"HISTORY","topic_id":"topic:09"}
    supplied=[{"locator":"https://museum.example.org/exhibit?token=discard",
               "read_authorized":True,"publication_authorized":True},
              {"locator":"https://user:secret@museum.example.org/"}]
    first=a.remember_source_references(supplied,task=task)
    assert first["new"]==1 and first["new_scope_links"]==1
    rid,=first["reference_ids"]
    # A long-lived reader observes the new exact link without a full refresh.
    assert b.reference_ids_for_task(task)==[rid]
    assert not a.path.with_suffix(".lock").exists()
    assert not b.path.with_suffix(".lock").exists()
    b.refresh()
    assert b.reference_ids_for_task(task)==[rid]
    assert b.reference_ids_for_task({**task,"topic_id":"topic:10"})==[]
    row=b.data["source_references"][rid]
    assert row["locator"]=="https://museum.example.org/"
    assert row["read_authorized"] is False and row["publication_authorized"] is False
    replay=b.remember_source_references(supplied,task=task)
    assert replay["new"]==0 and replay["new_scope_links"]==0
    other=b.remember_source_references(supplied,task={**task,"topic_id":"topic:10"})
    assert other["new"]==0 and other["new_scope_links"]==1
    c=MemoryBrain(tmp_path/"restart")
    assert c.reference_ids_for_task(task)==[rid]
    queue=c.source_review_queue([task],limit=500)
    assert any(r["reference_id"]==rid and r["read_authorized"] is False for r in queue["rows"])
    assert not a.path.exists() and not b.path.exists() and not c.path.exists()
    with connect(postgres_dsn) as conn:
        conn.execute("ALTER TABLE hdvia_knowledge.task_checkpoint_revision RENAME TO offline_sources")
    with pytest.raises(LedgerUnavailable):
        c.refresh()
    with pytest.raises(LedgerUnavailable):
        c.source_review_queue([task])
    with pytest.raises(LedgerUnavailable):
        c.reference_ids_for_task(task)


@pytest.mark.usefixtures("model_research_stop")
def test_shared_retained_followup_batch_recovers_eligible_work(postgres_dsn,tmp_path,monkeypatch):
    from intelligence_orchestrator import IntelligenceOrchestrator
    from memory_brain import MemoryBrain
    from research_completion_ledger import ResearchCompletionLedger
    from research_brain import task_identity

    monkeypatch.setenv("HDVIA_TASK_CHECKPOINT_BACKEND","postgres")
    monkeypatch.setenv("HDVIA_KNOWLEDGE_LEDGER_BACKEND","postgres")
    monkeypatch.setenv("HDVIA_QA_KNOWLEDGE_DATABASE_URL",postgres_dsn)
    monkeypatch.delenv("VERCEL_ENV",raising=False)
    a=MemoryBrain(tmp_path/"producer")
    def task(question,**changes):
        row={"entity_id":"qa:retained","entity":"Fixture","domain":"HISTORY",
             "question":question,"parent_task_id":"qa:parent","status":"QUEUED",
             "publication_policy":"REVIEW_REQUIRED",**changes}
        row["task_id"]=task_identity(row)
        return row
    pending=task("Pending fixture")
    done=task("Done fixture")
    recent=task("Recent fixture")
    held=task("Held fixture",review_only=True)
    live=task("Live fixture",domain="WEATHER")
    excluded=task("Priority fixture")
    no_read=task("No read fixture",source_read_authorized=False)
    a.remember_tasks([pending,done,recent,held,live,excluded,no_read])
    ledger=ResearchCompletionLedger(tmp_path/"producer")
    ledger.mark(done,{"decision":"DONE"},{"status":"CANDIDATE_REVIEW"})
    ledger.mark(recent,{"decision":"ESCALATE"},{"status":"UNVERIFIED"})
    orch=IntelligenceOrchestrator.__new__(IntelligenceOrchestrator)
    orch.memory=MemoryBrain(tmp_path/"restart")
    orch.completion_ledger=ResearchCompletionLedger(tmp_path/"restart")
    selected=orch.retained_followup_batch(limit=2,exclude_ids=[excluded["task_id"]])
    assert [row["task_id"] for row in selected]==[pending["task_id"]]
    assert selected[0]["publication_policy"]=="REVIEW_REQUIRED"
    assert orch.retained_followup_batch(limit=0)==[]
    assert ledger.get(pending) is None
    # An explicitly authorized root with exact facets can now recover
    # through the same bounded shared lane. Unapproved roots cannot.
    scopes=[{"entity_id":"qa:retained","topic_id":"topic:09"}]
    approved=task("Approved scoped root",parent_task_id=None,required_claim_scopes=scopes,
                  execution_authorized=True,source_read_authorized=True)
    denied=task("Denied scoped root",parent_task_id=None,required_claim_scopes=scopes,
                execution_authorized=True,source_read_authorized=False)
    no_grant=task("Unapproved scoped root",parent_task_id=None,required_claim_scopes=scopes)
    a.remember_tasks([approved,denied,no_grant])
    recovered=orch.retained_followup_batch(limit=10,exclude_ids=[excluded["task_id"],pending["task_id"]])
    assert [row["task_id"] for row in recovered]==[approved["task_id"]]
    assert recovered[0]["_retained_recovery"] is True


@pytest.mark.usefixtures("model_research_stop")
def test_shared_recovery_cooldown_survives_interrupted_provider(postgres_dsn,tmp_path,monkeypatch):
    from types import SimpleNamespace
    import intelligence_orchestrator as module
    from memory_brain import MemoryBrain
    from research_completion_ledger import ResearchCompletionLedger
    from research_brain import task_identity

    monkeypatch.setenv("HDVIA_TASK_CHECKPOINT_BACKEND","postgres")
    monkeypatch.setenv("HDVIA_KNOWLEDGE_LEDGER_BACKEND","postgres")
    monkeypatch.setenv("HDVIA_QA_KNOWLEDGE_DATABASE_URL",postgres_dsn)
    monkeypatch.delenv("VERCEL_ENV",raising=False)
    task={"entity_id":"qa:retry","entity":"Fixture","domain":"HISTORY","question":"Fixture?",
          "parent_task_id":"qa:parent","status":"QUEUED","publication_policy":"REVIEW_REQUIRED"}
    task["task_id"]=task_identity(task)
    def worker(root):
        orch=module.IntelligenceOrchestrator.__new__(module.IntelligenceOrchestrator)
        orch.memory=MemoryBrain(root)
        orch.completion_ledger=ResearchCompletionLedger(root)
        orch.capabilities=SimpleNamespace(plan=lambda *a,**k:{})
        orch.context=SimpleNamespace(classify=lambda *a,**k:{})
        orch.temporal=SimpleNamespace(analyze=lambda *a,**k:{})
        for name in ("collector","validation","evidence","promoter","events","knowledge_sync"):
            setattr(orch,name,None)
        return orch
    a,b=worker(tmp_path/"a"),worker(tmp_path/"b")
    a.memory.remember_task(task)
    pending=a.retained_followup_batch(limit=1)
    assert len(pending)==1 and pending[0]["_retained_recovery"] is True
    calls=[]
    def fail(*args,**kwargs):
        calls.append(1)
        raise RuntimeError("Interrupted before outcome")
    monkeypatch.setattr(module,"run_internet_pipeline",fail)
    def run(orch):
        return orch.execute_research_cycle({"research":{"tasks":pending}},max_tasks=1)
    with pytest.raises(RuntimeError,match="Interrupted before outcome"):
        run(a)
    assert a.completion_ledger.get(task) is None
    assert b.retained_followup_batch(limit=1)==[]
    assert run(b)["skipped_cooldown_tasks"]==1
    assert calls==[1]
    key=b.completion_ledger.attempt_key(task)
    checkpoint=b.memory._shared.current(key)
    assert checkpoint["revision"]==1 and checkpoint["payload"]["status"]=="STARTED_NOT_COMPLETED"


@pytest.fixture
def isolated_review_settings(monkeypatch):
    """Keep simulated review flags inside this test and out of the OS environment."""
    monkeypatch.setattr(os, "environ", os.environ.copy())


@pytest.mark.usefixtures("isolated_review_settings")
@pytest.mark.parametrize("clean_scope",[False,True],ids=["historical-contract","exact-clean-1-0"])
def test_shared_research_to_cognition_and_followup_recovery(postgres_dsn,tmp_path,monkeypatch,clean_scope,record_property,model_research_stop):
    """Real engines, disposable shared DB, separate roots, fake providers only."""
    monkeypatch.setenv("HDVIA_RUNTIME_ROOT", str(tmp_path / "runtime"))
    from types import SimpleNamespace
    from intelligence_orchestrator import IntelligenceOrchestrator
    from memory_brain import MemoryBrain
    from research_completion_ledger import ResearchCompletionLedger
    from research_evidence_ledger import ResearchEvidenceLedger
    from research_brain import ResearchBrain,task_identity
    from research_result_evaluator import ResearchResultEvaluator
    from autonomous_learning_memory import AutonomousLearningMemory
    from adaptive_research_engine import AdaptiveResearchEngine
    from knowledge_promotion_engine import KnowledgePromotionEngine
    from knowledge_event_bus import KnowledgeEventBus
    from knowledge_sync_engine import KnowledgeSyncEngine
    from evidence_engine import EvidenceEngine
    from validation_brain import ValidationBrain
    from knowledge_cognition import plan_query,synthesize
    from knowledge_recognition import recognize
    from conversation_engine import ConversationIntelligenceEngine
    from qa.completed_research_answer_review import retest
    from qa.unified_review_feedback import snapshot_retest, review_handoff
    from knowledge_layer import _request_ledger
    from task_checkpoint_store import configured_task_checkpoints
    from selfqa_feedback_loop import offline
    from contextlib import nullcontext
    from psycopg import connect

    monkeypatch.setenv("HDVIA_TASK_CHECKPOINT_BACKEND","postgres")
    monkeypatch.setenv("HDVIA_KNOWLEDGE_LEDGER_BACKEND","postgres")
    monkeypatch.setenv("HDVIA_QA_KNOWLEDGE_DATABASE_URL",postgres_dsn)
    monkeypatch.delenv("VERCEL_ENV",raising=False)
    ledger=PostgresKnowledgeLedger(postgres_dsn)
    with ledger._connect() as conn:
        epoch = conn.execute("SELECT epoch FROM hdvia_knowledge.ledger_version WHERE singleton").fetchone()[0]
    with monkeypatch.context() as mp:
        mp.setenv("VERCEL_ENV", "qa")
        ledger.initialize_empty_foundation(expected_epoch=epoch)
        from qa.preview_unified_preflight import inspect_clean_foundation
        assert inspect_clean_foundation(Path(__file__).resolve().parents[1],ledger,expected_epoch=epoch)["ledger_preflight_pass"]
    assert ledger.snapshot() == ()
    value="Dữ kiện QA giả lập, không phải dữ kiện lịch sử thực tế."
    calls=[]
    class Collector:
        def collect(self,task,limit):
            calls.append(task["task_id"])
            sources=["wikipedia","unesco"] if task.get("publication_policy")!="REVIEW_REQUIRED" or task.get("parent_task_id") else ["wikipedia"]
            observations=[{"source":source,"source_url":"https://example.invalid/"+source,
                           "locator":"Fixture section","confidence":.95,"value":value,
                           "question":task["question"],"entity_id":task["entity_id"],
                           "topic_id":task.get("topic_id"),"domain":task["domain"]}
                          for source in sources[:limit]]
            return {"sources":[],"observations":observations}
    def worker(root):
        orch=IntelligenceOrchestrator.__new__(IntelligenceOrchestrator)
        orch.memory=MemoryBrain(root)
        orch.completion_ledger=ResearchCompletionLedger(root)
        orch.evidence_ledger=ResearchEvidenceLedger(root)
        orch.learning_memory=AutonomousLearningMemory(root)
        orch.research=ResearchBrain()
        orch.adaptive=AdaptiveResearchEngine()
        orch.evaluator=ResearchResultEvaluator()
        orch.validation=ValidationBrain()
        orch.evidence=EvidenceEngine()
        orch.promoter=KnowledgePromotionEngine(root)
        orch.events=KnowledgeEventBus(root)
        orch.knowledge_sync=KnowledgeSyncEngine(root)
        orch.collector=Collector()
        orch.capabilities=SimpleNamespace(plan=lambda *a,**k:{})
        orch.context=SimpleNamespace(classify=lambda *a,**k:{})
        orch.temporal=SimpleNamespace(analyze=lambda *a,**k:{})
        return orch
    def execute(orch,task):
        return orch.execute_research_cycle({"research":{"tasks":[dict(task)]}},max_tasks=1,source_limit=2)
    a=worker(tmp_path/"producer")
    task={"entity_id":"dst:my-son","entity":"Mỹ Sơn","domain":"HISTORY",
          "topic_id":"topic:09","question":"Lịch sử Mỹ Sơn","status":"QUEUED"}
    task["task_id"]=task_identity(task)
    # Actual answer before and after the same research task, using the
    # exact-revision read-only QA transport. This fixture does not authorize
    # Internet evidence or publication outside the disposable database.
    if clean_scope:
        import subprocess
        from psycopg.conninfo import conninfo_to_dict
        if conninfo_to_dict(postgres_dsn).get("host")!="127.0.0.1":
            pytest.skip("Clean answer review requires disposable loopback fixture")
        sha=subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip()
    else:
        sha="a"*40
    engine=ConversationIntelligenceEngine()
    # Exercise the ordinary central request lifecycle against the same
    # frozen answer, not a fabricated evaluation payload. Limit the new
    # assertions to the clean 1.0 scope; keep historical QA unchanged.
    if clean_scope:
        from unittest.mock import Mock
        with offline():
            auditor=IntelligenceOrchestrator(tmp_path/"request-auditor")
        auditor.collector=Mock()
        subject=next(e for e in recognize(task["question"])["entities"]
                     if e["entity_id"]==task["entity_id"])
        planned=[]
        original_gap_questions=auditor.research.answer_gap_questions
        def observe_gap(*args):
            questions=original_gap_questions(*args)
            planned.extend(questions)
            return questions
        monkeypatch.setattr(auditor.research,"answer_gap_questions",observe_gap)
    def frozen(row, consumer, callback, *, genesis=None):
        if clean_scope:
            from qa.frozen_answer_scope import clean_snapshot_retest
            with monkeypatch.context() as mp:
                for key,val in {"VERCEL_ENV":"qa","GITHUB_ACTIONS":"true",
                        "GITHUB_REPOSITORY":"thanhhaitk01/hdvia","GITHUB_EVENT_NAME":"push",
                        "GITHUB_REF":"refs/heads/1.0","GITHUB_SHA":sha,
                        "HDVIA_AUTOMATION_STOP":"0","HDVIA_PUBLISHED_COGNITION":"1",
                        "HDVIA_PRODUCTION_LEDGER_READ":"0","HDVIA_BETA3_COGNITION_PREVIEW":"0",
                        "HDVIA_PREVIEW_TYPED_SEED":"0"}.items():
                    mp.setenv(key,val)
                for key in ("VERCEL","DATABASE_URL","POSTGRES_URL","NEON_DATABASE_URL","NEON_POSTGRES_URL"):
                    mp.delenv(key,raising=False)
                return clean_snapshot_retest(row,consumer,ledger=ledger,
                    store=configured_task_checkpoints(),expected_epoch=genesis or epoch,
                    retest=callback)
        with monkeypatch.context() as mp:
            for key,val in {"VERCEL_ENV":"qa","GITHUB_ACTIONS":"true",
                    "GITHUB_REPOSITORY":"thanhhaitk01/hdvia",
                    "GITHUB_EVENT_NAME":"workflow_dispatch",
                    "GITHUB_REF":"refs/heads/qa/issue-59-release-gate",
                    "GITHUB_SHA":sha,"HDVIA_UNIFIED_PREVIEW_SHA":sha,
                    "HDVIA_AUTOMATION_STOP":"0","HDVIA_PUBLISHED_COGNITION":"1",
                    "HDVIA_PRODUCTION_LEDGER_READ":"0","HDVIA_BETA3_COGNITION_PREVIEW":"0",
                    "HDVIA_PREVIEW_TYPED_SEED":"0"}.items():
                mp.setenv(key,val)
            for key in ("VERCEL","DATABASE_URL","POSTGRES_URL","NEON_DATABASE_URL","NEON_POSTGRES_URL"):
                mp.delenv(key,raising=False)
            return snapshot_retest(row,consumer,ledger=ledger,retest=callback,
                offline=offline,scope_var=_request_ledger,store=configured_task_checkpoints(),sha=sha,
                clean_genesis_epoch=genesis)
    def actual(row,consumer,*,lookup):
        if clean_scope:
            from intelligence_orchestrator import request_route
            cns=auditor.begin_user_request(task["question"],[subject],
                                          primary_intent=task["domain"],intents=[])
            assert cns["request_route"]==request_route(task["domain"],[])
            assert cns["stage"]!="CNS_DEGRADED"
            assert cns["language_review"]["state"]=="LOCAL_PROFILE_PRESENT"
            assert cns["language_review"]["external_calls"]==0
        answer=consumer.answer(task["question"],allow_inline_research=False)
        result={"answer":answer["answer"],"knowledge_evidence":answer.get("knowledge_evidence",[])}
        if clean_scope:
            final=auditor.finalize_user_answer(cns,task["question"],task["domain"],[],[subject],
                                               answer,retain_feedback=False)
            audit=final["cognitive_control"]
            feedback=audit["research_feedback"]
            improvement=final["improvement_review"]
            handoff=final["handoff_review"]
            assert audit["provider_calls"]==0 and not audit["verified_truth"]
            assert feedback["external_calls"]==0 and feedback["retained_count"]==0
            assert not feedback["execution_authorized"] and not feedback["publication_authorized"]
            assert improvement["mode"]=="LOCAL_DIAGNOSTIC_ROUTING_ONLY"
            assert improvement["quality_gaps_closed"]==0 and improvement["score_delta"]==0
            assert not improvement["persisted"] and not improvement["data_acquisition_authorized"]
            assert not improvement["execution_authorized"] and not improvement["release_authorized"]
            assert len(handoff["contracts"])==11 and not handoff["runtime_verified"]
            observed={(r["from"],r["to"]):r["observation"] for r in handoff["contracts"]}
            assert observed["synthesis","evaluation"]=="REQUEST_REVIEW_OBSERVED"
            assert observed["evaluation","research"]=="FEEDBACK_REVIEW_OBSERVED"
            assert observed["evaluation","evolution"]=="IMPROVEMENT_REVIEW_OBSERVED"
            assert all(r["acceptance"]=="NOT_VERIFIED" for r in handoff["contracts"])
            auditor.collector.collect.assert_not_called()
            result.update(audit=audit,improvement=improvement,request_route=cns["request_route"])
        return result
    def verify_gap(result):
        # Before learning and after withdrawal, the exact missing subject
        # and topic must reach the existing review-only research handoff.
        assert result.get("state")!="HOLD_LEDGER_CHANGED_DURING_RETEST"
        audit=result["audit"]
        assert audit["status"]=="NEEDS_REVIEW"
        assert task["domain"].lower() in audit["coverage_unknown"]
        assert audit["typed_review"]["status"]=="NEEDS_REVIEW"
        assert audit["typed_review"]["scope_count"]==1
        assert audit["research_feedback"]["candidate_count"]==1
        assert audit["research_feedback"]["state"]=="REVIEW_PLAN_ONLY"
        assert audit["quality_review"]["next_action"] in {
            "RETRIEVE_MISSING_EVIDENCE","REVIEW_SCOPE"}
        assert any(t["process_id"]=="27" and t["route"] in {
            "EVIDENCE_AND_SCOPE_REVIEW","INTENT_OR_IDENTITY_REVIEW"}
            for t in result["improvement"]["tasks"])
    # The legacy gate stays strict. The new clean baseline is allowed only
    # for the exact reviewed empty epoch, never a missing or wrong ledger.
    if clean_scope:
        with pytest.raises(RuntimeError, match="Clean answer epoch mismatch"):
            frozen({},engine,actual,genesis=uuid4())
    else:
        with pytest.raises(ValueError, match="Invalid shared snapshot"):
            frozen({},engine,actual)
        with pytest.raises(ValueError, match="Unverified empty genesis"):
            frozen({},engine,actual,genesis=uuid4())
    baseline=frozen({},engine,actual,genesis=epoch)
    assert value not in baseline["answer"]
    if clean_scope:
        verify_gap(baseline)
        assert len(planned)==1
        planned_gap=planned[0]
        assert planned_gap["required_claim_scopes"]==[{"entity_id":task["entity_id"],"topic_id":task["topic_id"]}]
        assert all(planned_gap[k] is False for k in
                   ("execution_authorized","source_read_authorized","publication_authorized"))
    a.memory.remember_task(task)
    # Exercise the stop branch before admitting a synthetic collector. The
    # existing fixture only models admission, with provider sockets disabled.
    with monkeypatch.context() as held:
        held.setitem(model_research_stop, "HDVIA_AUTOMATION_STOP", "1")
        blocked = execute(a, task)
        assert blocked["stopped"] and blocked["executed_tasks"] == 0
        assert not calls and ledger.snapshot() == ()
    first=execute(a,task)
    assert first["executed_tasks"]==1 and first["promoted_claims"]==1
    assert first["evidence_records_written"]==2 and first["knowledge_sync_events"]==2
    collected=first["collected"][0]
    claim=collected["internet_pipeline"]["promotion"]["record"]
    b=worker(tmp_path/"consumer")
    for eid in collected["evidence_ledger"]["evidence_ids"]:
        assert b.evidence_ledger.get_shared(eid)["publication_status"]=="NOT_PUBLISHED"
    assert b.completion_ledger.is_completed(task)
    receipt=b.completion_ledger.get(task)
    assert receipt["consumer_check"]["status"]=="SELECTED_FOR_SYNTHESIS"
    assert receipt["consumer_check"]["knowledge_id"]==claim["knowledge_id"]
    assert receipt["consumer_check"]["revision"]==claim["revision"]
    assert receipt["consumer_check"]["consumer_confirmed"] is True
    assert receipt["quality_state"]=="WAITING_FULL_ANSWER_RETEST"
    assert receipt["quality_gap_closed"] is False
    # The real completion receipt, not a synthetic SELECTED_FOR_SYNTHESIS
    # receipt, must drive the independent full-answer QA path.
    original_answer_review=b.completion_ledger.pending_quality_review(task)
    assert original_answer_review["next_action"]=="RETEST_EXACT_PUBLISHED_ANSWER"
    current_answer=frozen({},engine,actual)
    assert value in current_answer["answer"]
    assert current_answer["answer"]!=baseline["answer"]
    if clean_scope:
        assert current_answer.get("state")!="HOLD_LEDGER_CHANGED_DURING_RETEST"
        audit=current_answer["audit"]
        assert audit["typed_review"]["status"]=="TRACEABLE_SCOPE"
        assert "history" in audit["coverage_present"]
        assert "history" not in audit["coverage_unknown"]
        assert audit["research_feedback"]["candidate_count"]==0
        assert any({"knowledge_id":claim["knowledge_id"],"revision":claim["revision"]}
                   in (e.get("claim_revisions") or []) for e in current_answer["knowledge_evidence"])
        assert not any(t["route"]=="EVIDENCE_AND_SCOPE_REVIEW"
                       for t in current_answer["improvement"]["tasks"])
    handoff={"target_sha":sha,"publication_authorized":False,"review_identities":[task]}
    independent=review_handoff(handoff,b.completion_ledger,engine,lookup=ledger.current,
        sha=sha,offline=nullcontext,retest=lambda row,consumer,*,lookup:frozen(row,consumer,retest))
    row=independent["rows"][0]
    assert row["completion_id"]==receipt["completion_id"]
    assert row["record_id"]==receipt["record_id"]
    assert row["actual_answer_retested"] is True
    assert row["exact_revision_delivered"] is True
    assert row["revision_unchanged"] is True
    assert row["knowledge_id"]==claim["knowledge_id"] and row["revision"]==claim["revision"]
    assert row["scope_review"]=="TRACEABLE_SCOPE"
    assert row["contract_pass"] is True
    assert row["state"]=="TRACEABLE_ACTUAL_ANSWER_EDITORIAL_REVIEW_REQUIRED"
    assert independent["quality_gaps_closed"]==0
    from hdvia_evolution_control import preview_recovery_plan
    improvement=preview_recovery_plan(sha,independent["rows"])
    assert improvement["tasks"][0]["process_id"]=="27"
    target=improvement["tasks"][0]["review_target"]
    assert target["knowledge_id"]==claim["knowledge_id"] and target["revision"]==claim["revision"]
    assert target["target_sha"]==sha and target["receipt_sha256"]==row["receipt_sha256"]
    assert target["answer_sha256"]==row["answer_sha256"]
    assert target["route"]=="EDITORIAL_QUALITY_REVIEW"
    assert not target["execution_authorized"] and not target["quality_gap_closed"]
    assert improvement["score_delta"]==0 and not improvement["release_authorized"]
    assert b.completion_ledger.get(task)==receipt
    assert b.learning_memory.get_shared(task,collected["evaluation"])["decision"]=="DONE"
    plan=plan_query(task["question"],recognize(task["question"]),"DESTINATION")
    assert value in synthesize(plan)["answer"]
    with connect(postgres_dsn) as conn:
        selections=conn.execute("SELECT payload FROM hdvia_knowledge.task_checkpoint_revision "
                                "WHERE task_key LIKE 'knowledge-consumer:%%'").fetchall()
    selected=next((entry for entry, in selections if entry["knowledge_id"]==claim["knowledge_id"]
                   and entry["dispatch_event_id"]),None)
    assert selected is not None
    assert execute(b,task)["skipped_completed_tasks"]==1
    assert calls==[task["task_id"]]
    # A distinct candidate task creates held children instead of publication.
    held={**task,"entity_id":"qa:held","entity":"Fixture held","question":"Fixture held?",
          "publication_policy":"REVIEW_REQUIRED","curator_approved_for_publication":False}
    held["task_id"]=task_identity(held)
    a.memory.remember_task(held)
    second=execute(a,held)
    assert second["promoted_claims"]==0 and second["durably_queued_followups"]>0
    c=worker(tmp_path/"restart")
    pending=c.retained_followup_batch(limit=1)
    assert len(pending)==1 and pending[0]["parent_task_id"]==held["task_id"]
    recovered=execute(c,pending[0])
    assert recovered["executed_tasks"]==1 and recovered["promoted_claims"]==0
    assert recovered["collected"][0]["internet_pipeline"]["promotion"]["reason"]=="HELD_FOR_IDENTITY_AND_CURATOR_REVIEW"
    assert c.completion_ledger.is_completed(pending[0])
    assert pending[0]["task_id"] not in {row["task_id"] for row in c.retained_followup_batch(limit=100)}
    # A warm consumer must not continue serving revoked knowledge.
    assert ledger.append({"knowledge_id":claim["knowledge_id"],"status":"REVOKED"},
                         expected_revision=claim["revision"])=="COMMITTED"
    assert value not in synthesize(plan)["answer"]
    after_withdrawal=frozen({},engine,actual)
    assert value not in after_withdrawal["answer"]
    if clean_scope:
        verify_gap(after_withdrawal)
        assert not any(claim["knowledge_id"] in (e.get("claim_ids") or [])
                       for e in after_withdrawal["knowledge_evidence"])
    stale=frozen(original_answer_review,engine,retest)
    assert stale["state"]=="HOLD_CURRENT_REVISION_MISMATCH"
    assert stale["actual_answer_retested"] is False
    assert stale["quality_gap_closed"] is False
    # Retest through the independent handoff again, rather than reusing
    # the old positive answer receipt after the knowledge revision changes.
    withdrawn=review_handoff(handoff,b.completion_ledger,engine,lookup=ledger.current,
        sha=sha,offline=nullcontext,retest=lambda row,consumer,*,lookup:frozen(row,consumer,retest))
    assert withdrawn["rows"][0]["state"]=="HOLD_CURRENT_REVISION_MISMATCH"
    recovery=preview_recovery_plan(sha,withdrawn["rows"])
    assert recovery["tasks"][0]["process_id"]=="28"
    assert recovery["tasks"][0]["next_action"]=="RECONCILE_CURRENT_CHECKPOINT_BEFORE_RETRY"
    assert "review_target" not in recovery["tasks"][0]
    assert not recovery["release_authorized"] and recovery["quality_gaps_closed"]==0
    assert b.completion_ledger.get(task)==receipt
    assert len(calls)==3
    if clean_scope:
        claim_ref={"knowledge_id":claim["knowledge_id"],"revision":claim["revision"]}
        checkpoint=b.memory._shared.current(b.completion_ledger.attempt_key(pending[0]))
        traces=(
            (("recognition","reasoning"),("04",),{"entity_id":task["entity_id"],"route":baseline["request_route"]}),
            (("reasoning","research"),("01","07"),{"scope":planned_gap["required_claim_scopes"],
             "state":planned_gap["status"],"execution_authorized":planned_gap["execution_authorized"]}),
            (("research","verification"),("02","03"),{"task_id":task["task_id"],
             "evidence_ids":collected["evidence_ledger"]["evidence_ids"],
             "verdict":collected["internet_pipeline"]["evidence"]["status"]}),
            (("verification","knowledge"),("03","06"),{**claim_ref,"revoked_revision":ledger.current(claim["knowledge_id"])["revision"]}),
            (("knowledge","synthesis"),("06","08"),{**claim_ref,"dispatch_event_id":selected["dispatch_event_id"],
             "consumer_state":receipt["consumer_check"]["status"]}),
            (("reasoning","synthesis"),("08",),{"action":plan["action"],"entity_id":task["entity_id"],**claim_ref}),
            (("synthesis","evaluation"),("10","22"),{**claim_ref,"answer_sha256":row["answer_sha256"],
             "scope_review":row["scope_review"],"rejection_state":stale["state"]}),
            (("research","memory"),("21","24"),{"completion_id":receipt["completion_id"],"record_id":receipt["record_id"],
             "attempt_revision":checkpoint["revision"],"followup_task_id":pending[0]["task_id"]}),
            (("memory","research"),("24","28"),{"task_id":pending[0]["task_id"],
             "checkpoint_revision":pending[0]["_shared_task_revision"],"executed_tasks":recovered["executed_tasks"]}),
            (("evaluation","evolution"),("19","25","27","28"),{"review_sha256":target["receipt_sha256"],
             "review_route":target["route"],"recovery_route":recovery["tasks"][0]["next_action"],
             "execution_authorized":target["execution_authorized"]}),
        )
        for edge, processes, observation in traces:
            _execution_receipt(record_property,sha=sha,processes=processes,handoff=edge,**observation)
        # Start another exact-scope cycle with a fresh worker after the
        # interrupted follow-up and withdrawal. Keep the same durable ledger
        # and previously used consumer to exercise generation invalidation.
        task={**task,"entity_id":"dst:hoi-an","entity":"Hội An","question":"Lịch sử Hội An"}
        task["task_id"]=task_identity(task)
        subject=next(e for e in recognize(task["question"])["entities"]
                     if e["entity_id"]==task["entity_id"])
        value="Dữ kiện QA giả lập cho chu kỳ thứ hai."
        verify_gap(frozen({},engine,actual))
        c.memory.remember_task(task)
        followup=execute(c,task)
        assert followup["executed_tasks"]==1 and followup["promoted_claims"]==1
        new_claim=followup["collected"][0]["internet_pipeline"]["promotion"]["record"]
        next_answer=frozen({},engine,actual)
        assert value in next_answer["answer"]
        assert next_answer["audit"]["typed_review"]["status"]=="TRACEABLE_SCOPE"
        assert next_answer["audit"]["research_feedback"]["candidate_count"]==0
        assert any({"knowledge_id":new_claim["knowledge_id"],"revision":new_claim["revision"]}
                   in (item.get("claim_revisions") or []) for item in next_answer["knowledge_evidence"])
        assert claim["knowledge_id"]!=new_claim["knowledge_id"]
        assert execute(b,task)["skipped_completed_tasks"]==1
        assert len(calls)==4 and calls[-1]==task["task_id"]
        history_task = task
        task={**task,"domain":"CULTURE","topic_id":"topic:18","question":"Văn hóa Hội An"}
        task["task_id"]=task_identity(task)
        value="Dữ kiện văn hóa tổng hợp cho vòng kiểm thử thứ ba."
        verify_gap(frozen({},engine,actual))
        c.memory.remember_task(task)
        culture=execute(c,task)
        assert culture["executed_tasks"]==1 and culture["promoted_claims"]==1
        culture_claim=culture["collected"][0]["internet_pipeline"]["promotion"]["record"]
        learned=frozen({},engine,actual)
        assert value in learned["answer"]
        assert learned["audit"]["typed_review"]["status"]=="TRACEABLE_SCOPE"
        assert learned["audit"]["research_feedback"]["candidate_count"]==0
        assert culture_claim["knowledge_id"]!=new_claim["knowledge_id"]
        assert b.completion_ledger.is_completed(history_task)
        assert execute(b,task)["skipped_completed_tasks"]==1
        assert len(calls)==5 and calls[-1]==task["task_id"]


def test_shared_nonfacet_consumer_checks_current_revision(postgres_dsn,tmp_path,monkeypatch):
    from knowledge_cognition import _confirm_selected_rows
    from knowledge_sync_engine import KnowledgeSyncEngine
    from knowledge_event_bus import KnowledgeEventBus
    from knowledge_synthesis import compare_approved_population
    from psycopg import connect

    monkeypatch.setenv("HDVIA_TASK_CHECKPOINT_BACKEND","postgres")
    monkeypatch.setenv("HDVIA_KNOWLEDGE_LEDGER_BACKEND","postgres")
    monkeypatch.setenv("HDVIA_QA_KNOWLEDGE_DATABASE_URL",postgres_dsn)
    monkeypatch.delenv("VERCEL_ENV",raising=False)
    ledger=PostgresKnowledgeLedger(postgres_dsn)
    claim=reviewed_claim()
    ledger.initialize([claim])
    current=ledger.current(claim["knowledge_id"])
    event=KnowledgeEventBus(tmp_path/"producer").publish("KNOWLEDGE_VERIFIED",current)
    KnowledgeSyncEngine(tmp_path/"sync").sync()
    consumers=("COGNITION_RELATION","COGNITION_EXPLANATION","COGNITION_COMPARISON")
    for consumer in consumers:
        assert _confirm_selected_rows([current],[claim["knowledge_id"]],consumer)
        assert _confirm_selected_rows([current],[claim["knowledge_id"]],consumer)
        assert not _confirm_selected_rows([current],["qa:missing"],consumer)
    with connect(postgres_dsn) as conn:
        receipts=conn.execute("SELECT payload FROM hdvia_knowledge.task_checkpoint_revision "
                              "WHERE task_key LIKE 'knowledge-consumer:%%'").fetchall()
    assert {row[0]["consumer"] for row in receipts}==set(consumers)
    assert len(receipts)==3
    assert all(row[0]["dispatch_event_id"]==event["event_id"] for row in receipts)
    assert ledger.append({"knowledge_id":claim["knowledge_id"],"status":"REVOKED"},
                         expected_revision=1)=="COMMITTED"
    for consumer in consumers:
        assert not _confirm_selected_rows([current],[claim["knowledge_id"]],consumer)

@pytest.mark.usefixtures("model_research_stop")
def test_shared_recovery_rejects_stale_selection_after_source_hold(postgres_dsn,tmp_path,monkeypatch):
    from intelligence_orchestrator import IntelligenceOrchestrator
    from memory_brain import MemoryBrain
    from research_completion_ledger import ResearchCompletionLedger
    from research_brain import task_identity
    from unittest.mock import Mock
    monkeypatch.setenv("HDVIA_TASK_CHECKPOINT_BACKEND","postgres")
    monkeypatch.setenv("HDVIA_KNOWLEDGE_LEDGER_BACKEND","postgres")
    monkeypatch.setenv("HDVIA_QA_KNOWLEDGE_DATABASE_URL",postgres_dsn)
    monkeypatch.delenv("VERCEL_ENV",raising=False)
    writer=MemoryBrain(tmp_path/"writer")
    reader=IntelligenceOrchestrator.__new__(IntelligenceOrchestrator)
    reader.memory=MemoryBrain(tmp_path/"reader")
    reader.completion_ledger=ResearchCompletionLedger(tmp_path/"reader")
    task={"entity_id":"qa:stale-hold","entity":"Fixture","domain":"HISTORY",
          "question":"Fixture stale?","status":"QUEUED","parent_task_id":"qa:parent",
          "publication_policy":"REVIEW_REQUIRED"}
    task["task_id"]=task_identity(task)
    writer.remember_task(task)
    selected=reader.retained_followup_batch(limit=1)
    assert len(selected)==1
    current=writer.refresh()["tasks"][task["task_id"]]
    writer.remember_task({**current,"source_read_authorized":False})
    provider=Mock(side_effect=AssertionError("Provider must not be called"))
    monkeypatch.setattr("intelligence_orchestrator.run_internet_pipeline",provider)
    result=reader.execute_research_cycle({"research":{"tasks":selected}},max_tasks=1)
    assert result["skipped_held_tasks"]==1 and result["executed_tasks"]==0
    provider.assert_not_called()
    assert reader.memory._shared.current(reader.completion_ledger.attempt_key(task)) is None
    assert reader.retained_followup_batch(limit=1)==[]


@pytest.mark.usefixtures("model_research_stop")
def test_shared_recovery_rechecks_recent_outcome_and_ineligible_retained_lane(postgres_dsn,tmp_path,monkeypatch):
    from intelligence_orchestrator import IntelligenceOrchestrator
    from memory_brain import MemoryBrain
    from research_completion_ledger import ResearchCompletionLedger
    from research_brain import task_identity
    from unittest.mock import Mock
    monkeypatch.setenv("HDVIA_TASK_CHECKPOINT_BACKEND","postgres")
    monkeypatch.setenv("HDVIA_KNOWLEDGE_LEDGER_BACKEND","postgres")
    monkeypatch.setenv("HDVIA_QA_KNOWLEDGE_DATABASE_URL",postgres_dsn)
    monkeypatch.delenv("VERCEL_ENV",raising=False)
    writer=MemoryBrain(tmp_path/"writer")
    reader=IntelligenceOrchestrator.__new__(IntelligenceOrchestrator)
    reader.memory=MemoryBrain(tmp_path/"reader")
    reader.completion_ledger=ResearchCompletionLedger(tmp_path/"reader")
    task={"entity_id":"qa:late-outcome","entity":"Fixture","domain":"HISTORY",
          "question":"Fixture late outcome?","status":"QUEUED","parent_task_id":"qa:parent",
          "publication_policy":"REVIEW_REQUIRED"}
    task["task_id"]=task_identity(task)
    writer.remember_task(task)
    selected=reader.retained_followup_batch(limit=1)
    assert len(selected)==1
    provider=Mock(side_effect=AssertionError("Provider must not be called"))
    monkeypatch.setattr("intelligence_orchestrator.run_internet_pipeline",provider)
    ResearchCompletionLedger(tmp_path/"writer").mark(task,{"decision":"ESCALATE"},{"status":"CANDIDATE"})
    result=reader.execute_research_cycle({"research":{"tasks":selected}},max_tasks=1)
    assert result["skipped_cooldown_tasks"]==1 and result["executed_tasks"]==0
    assert reader.memory._shared.current(reader.completion_ledger.attempt_key(task)) is None
    current=writer.refresh()["tasks"][task["task_id"]]
    held=writer.remember_task({**current,"review_lane":"IDENTITY"})
    # Even a freshly versioned forged recovery selection cannot run a lane
    # reserved for another scheduler.
    result=reader.execute_research_cycle({"research":{"tasks":[{**held,"_retained_recovery":True}]}},max_tasks=1)
    assert result["skipped_held_tasks"]==1 and result["executed_tasks"]==0
    provider.assert_not_called()


def test_shared_reference_review_receipt_is_exact_immutable_and_held(postgres_dsn,tmp_path,monkeypatch):
    monkeypatch.setenv("HDVIA_RUNTIME_ROOT", str(tmp_path / "runtime"))
    from memory_brain import MemoryBrain
    from research_brain import task_identity
    from research_reference_bridge import attach_reference
    from psycopg import connect
    monkeypatch.setenv("HDVIA_TASK_CHECKPOINT_BACKEND","postgres")
    monkeypatch.setenv("HDVIA_KNOWLEDGE_LEDGER_BACKEND","postgres")
    monkeypatch.setenv("HDVIA_QA_KNOWLEDGE_DATABASE_URL",postgres_dsn)
    monkeypatch.delenv("VERCEL_ENV",raising=False)
    task={"entity_id":"adm:46","entity":"Thành phố Huế","domain":"HISTORY","question":"Lịch sử thành phố Huế",
          "integrated_review_case":{"scope":"PROVINCE","province_code":"46","domain":"HISTORY",
                                    "question":"Lịch sử thành phố Huế","subject":"Thành phố Huế","case_id":"qa-fixture"}}
    task["task_id"]=task_identity(task)
    review={"status":"HOLD_IDENTITY_AND_FULL_EVIDENCE_REVIEW","reference_only":True,"claim_verified":False,
            "reference":{"title":"Huế","revision":123,"page_id":456,"disambiguation":False,
                         "excerpt_sha256":"a"*64,"authority_reference_urls":["https://whc.unesco.org/en/list/678"]}}
    a,b=MemoryBrain(tmp_path/"a"),MemoryBrain(tmp_path/"b")
    first=a.remember_reference_review(task,review)
    assert first and first["publication_authorized"] is False
    assert b.get_shared_reference_review(task,123)==first
    assert b.get_shared_reference_review(task,124) is None
    assert b.remember_reference_review(task,review)==first
    with pytest.raises(LedgerUnavailable):
        b.get_shared_reference_review({**task,"entity_id":"adm:48"},123)
    conflict={**review,"reference":{**review["reference"],"page_id":999}}
    with pytest.raises(LedgerUnavailable):
        b.remember_reference_review(task,conflict)
    later={**review,"reference":{**review["reference"],"revision":124}}
    assert b.remember_reference_review(task,later)["revision"]==124
    assert MemoryBrain(tmp_path/"restart").get_shared_reference_review(task,123)==first
    from qa.unified_review_feedback import editorial_diagnostic
    from research_completion_ledger import ResearchCompletionLedger
    locator={k:first[k] for k in ("task_id","entity_id","question","domain","revision","source_url")}
    completion=ResearchCompletionLedger(tmp_path/"a")
    completion.mark(task,{"decision":"DONE","quality_state":"WAITING_CURATOR",
                         "reference_review_locator":locator},{"status":"CANDIDATE_REVIEW"})
    independent=ResearchCompletionLedger(tmp_path/"restart")
    pending=independent.pending_quality_review(task)
    diagnostic=editorial_diagnostic(pending,task,reference_lookup=b.get_shared_reference_review)
    assert diagnostic["reference_state"]=="EXACT_REFERENCE_METADATA_CONFIRMED_NOT_VERIFIED"
    assert diagnostic["held_source_tasks"]==len(first["reference_tasks"])
    assert diagnostic["claim_verified"] is False and diagnostic["publication_authorized"] is False
    answer={"data_status":"UNKNOWN","answer":"Chưa đủ dữ kiện.","subjects":[{"entity_id":"adm:46"}]}
    out=attach_reference(task["question"],answer,first)
    assert out["data_status"]=="UNKNOWN" and out["research_references"][0]["verified"] is False
    assert not a.path.exists() and not b.path.exists()
    with connect(postgres_dsn) as conn:
        conn.execute("ALTER TABLE hdvia_knowledge.task_checkpoint_revision RENAME TO offline_reference_review")
    with pytest.raises(LedgerUnavailable):
        b.get_shared_reference_review(task,123)


def test_isolated_postgres_full_text_gin_pilot(postgres_dsn):
    """Technology pilot only: temporary index of synthetic reviewed text.

    No migration, production DSN, ranking substitution or automatic publication.
    """
    from psycopg import connect
    from knowledge_claims import has_public_evidence
    # Preserve lexical, exact entity, deletion and index-plan assertions with
    # generated QA records. Never recover the retired operational seed.
    terms=("Hội An","Mỹ Sơn","lịch sử","di sản")
    records=[reviewed_claim(knowledge_id=f"qa:fts:{i:03d}",
                             entity_id=f"qa:fts-entity:{i%4}",
                             value=f"Văn bản QA giả lập {terms[i%4]} số {i}.")
             for i in range(40)]
    reviewed=[r for r in records if has_public_evidence(r) and isinstance(r.get("value"),str)]
    assert len(reviewed)==40
    with connect(postgres_dsn) as conn:
        conn.execute("""CREATE TEMP TABLE fts_pilot (
            claim_id text PRIMARY KEY, entity_id text NOT NULL, topic_id text NOT NULL,
            body text NOT NULL, document tsvector GENERATED ALWAYS AS
            (to_tsvector('simple',body)) STORED
        ) ON COMMIT DROP""")
        with conn.cursor() as cur:
            cur.executemany("INSERT INTO fts_pilot(claim_id,entity_id,topic_id,body) VALUES (%s,%s,%s,%s)",
                            [(r["knowledge_id"],r["entity_id"],r["topic_id"],r["value"]) for r in reviewed])
        conn.execute("CREATE INDEX fts_pilot_gin ON fts_pilot USING GIN(document)")
        conn.execute("ANALYZE fts_pilot")
        # Check indexed and sequential results on identical lexical queries;
        # this does not assert parity with HDVIA's existing ranking algorithm.
        queries=("Hội An","Mỹ Sơn","lịch sử","di sản")
        statement="""SELECT claim_id FROM fts_pilot
                      WHERE document @@ plainto_tsquery('simple',%s)
                      ORDER BY claim_id"""
        conn.execute("SET LOCAL enable_indexscan=off")
        conn.execute("SET LOCAL enable_bitmapscan=off")
        baseline={word:conn.execute(statement,(word,)).fetchall() for word in queries}
        assert any(baseline.values())
        conn.execute("SET LOCAL enable_seqscan=off")
        # Force the bitmap path for the controlled GIN capability comparison;
        # a small fixture can otherwise prefer the ordered primary-key scan.
        conn.execute("SET LOCAL enable_indexscan=off")
        conn.execute("SET LOCAL enable_bitmapscan=on")
        for word in queries:
            assert conn.execute(statement,(word,)).fetchall()==baseline[word]
        plan=conn.execute("EXPLAIN (FORMAT JSON) "+statement,(queries[0],)).fetchone()[0]
        assert "fts_pilot_gin" in json.dumps(plan)
        entity="qa:fts-entity:0"
        found=conn.execute("""SELECT entity_id FROM fts_pilot WHERE entity_id=%s
                             AND document @@ plainto_tsquery('simple',%s)""",
                           (entity,"Hội An")).fetchall()
        assert found and all(row[0]==entity for row in found)
        # Remove a row in this temporary experiment; stale index hits must not survive.
        cid=found and baseline["Hội An"][0][0]
        conn.execute("DELETE FROM fts_pilot WHERE claim_id=%s",(cid,))
        assert (cid,) not in conn.execute(statement,("Hội An",)).fetchall()
        conn.rollback()


def test_knowledge_snapshot_integrity_root_changes_on_revision(postgres_dsn):
    from knowledge_integrity import merkle_root, inclusion_proof, verify_inclusion
    ledger=PostgresKnowledgeLedger(postgres_dsn)
    claim=reviewed_claim()
    ledger.initialize([claim])
    before=[json.loads(row) for row in ledger.snapshot()]
    root=merkle_root(before)
    proof=inclusion_proof(before,0)
    assert verify_inclusion(before[0],index=0,count=1,proof=proof,trusted_root=root)
    assert ledger.append({"knowledge_id":claim["knowledge_id"],"status":"REVOKED"},expected_revision=1)=="COMMITTED"
    after=[json.loads(row) for row in ledger.snapshot()]
    assert merkle_root(after)!=root
    assert not verify_inclusion(after[0],index=0,count=1,proof=proof,trusted_root=root)


def test_release_migration_real_http_session_and_permissions(postgres_dsn, monkeypatch):
    """Old application schema -> existing migrations -> real login/access gates.

    Uses only disposable PostgreSQL, synthetic accounts and Flask's HTTP test
    client. Template presentation and external OAuth are outside this check.
    """
    from persistent_db import PersistentConnection
    from db_migrations import apply_migrations
    from qa.production_storage_preflight import assess_application, APPLICATION_COLUMNS
    from werkzeug.security import generate_password_hash
    import app as hd

    def db():
        return PersistentConnection(postgres_dsn, backend="postgres")

    password=uuid4().hex
    conn=db()
    try:
        conn.execute("CREATE TABLE users(id BIGINT PRIMARY KEY,name TEXT NOT NULL,email TEXT UNIQUE NOT NULL,password_hash TEXT NOT NULL,role TEXT NOT NULL,status TEXT NOT NULL)")
        conn.execute("CREATE TABLE journeys(id BIGINT PRIMARY KEY,user_id BIGINT NOT NULL,conversation_request_key TEXT)")
        conn.execute("CREATE TABLE auth_attempts(id BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,identity TEXT,ip TEXT,success INTEGER,created_at TEXT)")
        conn.execute("CREATE TABLE account_tombstones(id BIGINT PRIMARY KEY,permanent_ban INTEGER,original_email TEXT,original_phone TEXT)")
        conn.execute("CREATE TABLE audit_logs(id BIGINT GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,actor_id BIGINT,action TEXT,target_type TEXT,target_id BIGINT,detail TEXT,ip TEXT,created_at TEXT)")
        conn.execute("CREATE TABLE role_permissions(role TEXT,permission TEXT,can_view INTEGER,can_rate INTEGER,can_publish INTEGER,can_approve INTEGER)")
        for uid,role in ((101,"USER"),(102,"ADMIN")):
            conn.execute("INSERT INTO users(id,name,email,password_hash,role,status) VALUES(?,?,?,?,?,?)",
                         (uid,"QA fixture",str(uid)+"@example.invalid",generate_password_hash(password),role,"ACTIVE"))
        conn.execute("INSERT INTO journeys(id,user_id,conversation_request_key) VALUES(?,?,?)",(1,101,"retained-qa-key"))
        assert apply_migrations(conn,now=lambda:"2026-01-01T00:00:00Z")==[
            "20261206_001", "20261211_001", "20261214_001", "20261214_002",
            "20261215_001", "20261219_001", "20261219_002",
        ]
        assert conn.execute("SELECT to_regclass('public.hdvia_weather_cache') IS NOT NULL").fetchone()[0]
        assert conn.execute("SELECT to_regclass('public.hdvia_weather_gate') IS NOT NULL").fetchone()[0]
        conn.commit()
        assert conn.execute("SELECT conversation_request_key FROM journeys WHERE id=1").fetchone()[0]=="retained-qa-key"
        assert apply_migrations(conn,now=lambda:"2026-01-01T00:00:00Z")==[]
        columns={name:{r["name"] for r in conn.execute("PRAGMA table_info("+name+")").fetchall()}
                 for name in APPLICATION_COLUMNS}
        indexes={r[0] for r in conn.execute("SELECT indexname FROM pg_indexes WHERE schemaname='public'").fetchall()}
        versions={r[0] for r in conn.execute("SELECT version FROM schema_migrations").fetchall()}
        assert assess_application(columns=columns,indexes=indexes,applied_versions=versions)["schema_present"]
    finally:
        conn.close()
    monkeypatch.setattr(hd,"db",db)
    monkeypatch.setattr(hd,"_runtime_initialized",True)
    monkeypatch.setattr(hd.app,"secret_key",uuid4().hex)
    monkeypatch.setattr(hd,"render_template",lambda *a,**kw:"QA page")
    def login(uid):
        client=hd.app.test_client()
        with client.session_transaction() as sess:
            sess["csrf_token"]="qa-form-token"
        response=client.post("/login",data={"email":str(uid)+"@example.invalid",
            "password":password,"csrf_token":"qa-form-token"},follow_redirects=False)
        assert response.status_code==302
        with client.session_transaction() as sess:
            assert sess["uid"]==uid and sess["session_version"]==1
        return client
    assert hd.app.test_client().get("/admin/phan-quyen").status_code==403
    visitor=login(101)
    admin=login(102)
    assert visitor.get("/admin/phan-quyen").status_code==403
    assert admin.get("/admin/phan-quyen").status_code==200
    conn=db()
    try:
        conn.execute("UPDATE users SET session_version=2 WHERE id=102")
        conn.commit()
    finally:
        conn.close()
    assert admin.get("/admin/phan-quyen").status_code==403
    with admin.session_transaction() as sess:
        assert "uid" not in sess
    assert visitor.get("/logout",follow_redirects=False).status_code==302
    with visitor.session_transaction() as sess:
        assert "uid" not in sess


def test_guide_license_due_check_holds_and_recovers_on_shared_qa(postgres_dsn, monkeypatch, record_property):
    from datetime import datetime, timedelta, timezone
    from dataclasses import replace
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    from qa.guide_license_cycle import FixtureObservation, run_due_check
    from task_checkpoint_store import PostgresTaskCheckpoints
    from persistent_db import PersistentConnection
    import app as hd
    import subprocess

    sha = subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip()
    ledger = PostgresKnowledgeLedger(postgres_dsn)
    with ledger._connect() as conn:
        epoch = conn.execute("SELECT epoch FROM hdvia_knowledge.ledger_version").fetchone()[0]
    for name, value in {
        "GITHUB_REF":"refs/heads/1.0","GITHUB_REPOSITORY":"thanhhaitk01/hdvia",
        "GITHUB_EVENT_NAME":"push","GITHUB_ACTIONS":"true","GITHUB_SHA":sha,
        "VERCEL_ENV":"qa","HDVIA_TASK_CHECKPOINT_BACKEND":"postgres",
        "HDVIA_KNOWLEDGE_LEDGER_BACKEND":"postgres","HDVIA_QA_KNOWLEDGE_DATABASE_URL":postgres_dsn,
        "HDVIA_CLEAN_QA_EPOCH":str(epoch),"HDVIA_AUTOMATION_STOP":"0",
    }.items():
        monkeypatch.setenv(name,value)
    ledger.initialize_empty_foundation(expected_epoch=epoch)
    c = PersistentConnection(postgres_dsn, backend="postgres")
    try:
        from web_schema import create_web_schema, seed_role_permissions
        create_web_schema(c, now=hd.now)
        seed_role_permissions(c)
        account = c.execute("INSERT INTO users(name,email,role,created_at) VALUES(?,?,?,?)",
                            ("QA guide","license-qa@example.invalid","GUIDE",hd.now())).lastrowid
        c.execute("INSERT INTO user_identity_profiles(user_id,account_type,verification_status) VALUES(?,?,?)",
                  (account,"GUIDE","VERIFIED"))
        application = c.execute("INSERT INTO guide_applications(user_id,card_number,card_type,card_image,status,created_at) "
                                "VALUES(?,?,?,?,?,?)",
                                (account,"QA-13","DOMESTIC","fixture","APPROVED",hd.now())).lastrowid
        c.commit()
    finally:
        c.close()

    key = f"foundation:guide-license:{application}"
    start = datetime(2026, 12, 6, 7, tzinfo=timezone.utc)
    held = run_due_check(application,now=start)
    assert held["state"]=="HOLD_OFFICIAL_SOURCE_NOT_AUTHORIZED"
    entered, release = Event(), Event()
    append = PostgresTaskCheckpoints.append
    def lose_ack(self, task_key, payload, *, expected_revision):
        entered.set()
        assert release.wait(5)
        assert append(self,task_key,payload,expected_revision=expected_revision)=="COMMITTED"
        raise LedgerUnavailable("Lost acknowledgement")
    day = start + timedelta(days=1)
    good = FixtureObservation(application,account,day,day+timedelta(days=1),"ACTIVE")
    with monkeypatch.context() as m, ThreadPoolExecutor(max_workers=1) as pool:
        m.setattr(PostgresTaskCheckpoints,"append",lose_ack)
        pending = pool.submit(run_due_check,application,now=day,fixture=good)
        try:
            assert entered.wait(5)
            assert run_due_check(application,now=day,fixture=good)["state"]=="HOLD_BUSY"
        finally:
            release.set()
        with pytest.raises(LedgerUnavailable,match="Lost acknowledgement"):
            pending.result(timeout=5)
    retained = run_due_check(application,now=day,fixture=good)
    assert retained["replayed"] and retained["checkpoint_revision"]==2
    assert retained["state"]=="QA_CURRENT_EVIDENCE_REVIEW_REQUIRED"
    expiring = FixtureObservation(application,account,start+timedelta(days=7),
                                  start+timedelta(days=7,hours=1),"ACTIVE")
    assert run_due_check(application,now=day,fixture=replace(good,status="REVOKED"))["state"]=="HOLD_SLOT_EVIDENCE_CHANGED"
    assert run_due_check(application,now=start)["state"]=="HOLD_OUT_OF_ORDER_SLOT"
    outcomes = []
    for days, changes, expected in (
        (2,{"checked_at":start+timedelta(days=2)},"REVIEW_LICENSE_EXPIRED"),
        (3,{"checked_at":start+timedelta(days=3),"status":"REPLACED"},"REVIEW_LICENSE_REPLACED"),
        (4,{"checked_at":start+timedelta(days=4),"status":"REVOKED"},"REVIEW_LICENSE_REVOKED"),
        (5,{},"HOLD_EVIDENCE_FRESHNESS"),
        (6,{"account_id":account+1},"HOLD_EVIDENCE_SCOPE"),
    ):
        row=run_due_check(application,now=start+timedelta(days=days),fixture=replace(good,**changes))
        assert row["state"]==expected and row["checkpoint_revision"]==days+1
        assert not row["profile_mutated"] and not row["license_confirmed"] and row["source_calls"]==0
        outcomes.append(row["state"])
    monkeypatch.setenv("HDVIA_AUTOMATION_STOP","1")
    assert run_due_check(application,now=start+timedelta(days=7))["state"]=="HOLD_STOPPED"
    assert PostgresTaskCheckpoints(ledger).current(key)["revision"]==7
    monkeypatch.setenv("HDVIA_AUTOMATION_STOP","0")
    before = run_due_check(application,now=expiring.checked_at,fixture=expiring)
    assert before["state"]=="QA_CURRENT_EVIDENCE_REVIEW_REQUIRED"
    after = run_due_check(application,now=expiring.expires_at,fixture=expiring)
    assert after["state"]=="HOLD_SLOT_ASSESSMENT_CHANGED"
    assert after["current_assessment"]=="REVIEW_LICENSE_EXPIRED"
    assert not after["profile_mutated"] and not after["license_confirmed"]
    assert after["retained_checkpoint_revision"]==before["checkpoint_revision"]==8
    assert PostgresTaskCheckpoints(ledger).current(key)["payload"]["state"]==before["state"]
    with ledger._connect() as conn:
        assert conn.execute("SELECT role,session_version FROM public.users WHERE id=%s",(account,)).fetchone()==("GUIDE",1)
        assert conn.execute("SELECT verification_status FROM public.user_identity_profiles WHERE user_id=%s",(account,)).fetchone()==("VERIFIED",)
    _execution_receipt(record_property,sha=sha,processes=("13",),application_id=application,
                       checkpoint_revision=8,initial_hold=held["state"],outcomes=outcomes,
                       same_slot_expiry_hold=after["state"],
                       replay_after_commit=retained["replayed"],profile_mutated=False)


def test_verified_guide_exam_serializes_answers_and_restores_ai_access(postgres_dsn, monkeypatch, record_property):
    from concurrent.futures import ThreadPoolExecutor
    from datetime import datetime
    import hashlib
    import hmac
    from threading import Barrier

    import app as hd
    import championship as competition
    from persistent_db import PersistentConnection

    def db():
        return PersistentConnection(postgres_dsn, backend="postgres")

    from psycopg.conninfo import make_conninfo
    from runtime_db_migrate import migrate
    from web_schema import create_web_schema, seed_role_permissions

    runtime_dsn = make_conninfo(postgres_dsn, user="hdvia_runtime")
    monkeypatch.setattr(hd.app, "secret_key", "qa-guide-exam-only")
    clock = [datetime(2026, 12, 6, 20, 5, tzinfo=competition.VN)]
    monkeypatch.setattr(competition, "local_now", lambda: clock[0])
    c = db()
    try:
        create_web_schema(c, now=hd.now)
        seed_role_permissions(c)
        root = Path(__file__).resolve().parents[1]
        c.raw.execute((root / "migrations/004_native_vercel_automation.sql").read_text())
        reader_sql = (root / "migrations/005_production_knowledge_reader.sql").read_text()
        if c.raw.execute("SELECT 1 FROM pg_roles WHERE rolname='hdvia_production_reader'").fetchone():
            reader_sql = reader_sql[reader_sql.index("GRANT USAGE"):]
        c.raw.execute(reader_sql)
        c.execute("""CREATE TABLE hdvia_runtime_bootstrap(
            name TEXT PRIMARY KEY,fingerprint TEXT NOT NULL,completed_at TEXT NOT NULL)""")
        c.execute("INSERT INTO hdvia_runtime_bootstrap VALUES(?,?,?)", ("warehouse", "a" * 64, hd.now()))
        c.execute("""INSERT INTO users(name,email,role,created_at) VALUES(?,?,?,?)""",
                  ("Synthetic admin", "exam-admin@example.invalid", "SUPER_ADMIN", hd.now()))
        for uid, role in ((101, "USER"), (102, "ADMIN"), (103, "USER")):
            c.execute("INSERT INTO users(id,name,email,role,created_at) VALUES(?,?,?,?,?)",
                      (uid, "Synthetic account", f"{uid}@example.invalid", role, hd.now()))
        guide = c.execute("INSERT INTO guide_applications(user_id,card_number,card_type,card_image,created_at) "
                          "VALUES(?,?,?,?,?)", (101, "QA-101", "DOMESTIC", "fixture.png", hd.now())).lastrowid
        partner = c.execute("INSERT INTO partner_applications(user_id,account_type,organization_name,contact_name,created_at) "
                            "VALUES(?,?,?,?,?)", (103, "SHOPPING", "Synthetic shop", "Synthetic contact", hd.now())).lastrowid
        c.commit()
    finally:
        c.close()
    c = db()
    try:
        migrate(c, mode="delta", launch_at="2025-01-01T00:00:00+07:00")
        c.executemany(
            "INSERT INTO championship_questions(id,topic,difficulty,question,options_json,correct_index,"
            "explanation,source_url,verified,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
            [(f"{difficulty}-{i}", "QA", difficulty, "Synthetic QA question", '["A","B","C","D"]',
              1, "Synthetic explanation", "https://example.invalid/fixture", 1, hd.now())
             for difficulty, total in competition.WEEKLY_COUNTS.items() for i in range(total)],
        )
        c.commit()
    finally:
        c.close()

    # The loopback CI fixture provisions the application login only for its disposable cluster.
    from psycopg.conninfo import conninfo_to_dict
    local = conninfo_to_dict(postgres_dsn)
    if local.get("host") == "127.0.0.1":
        from psycopg import sql
        with db().raw as owner:
            owner.execute(sql.SQL("ALTER ROLE hdvia_runtime PASSWORD {}").format(sql.Literal(local["password"])))
    monkeypatch.setenv("HDVIA_RUNTIME_DATABASE_URL", runtime_dsn)

    def client(uid, version=1):
        session_client = hd.app.test_client()
        with session_client.session_transaction() as session:
            session["uid"], session["session_version"] = uid, version
        token = hmac.new(hd.app.secret_key.encode(), f"hdvia-csrf:{uid}".encode(), hashlib.sha256).hexdigest()
        return session_client, {"X-CSRF-Token": token}

    member, member_headers = client(101)
    admin, admin_headers = client(102)
    prefix = "/championship/api"
    assert member.post(prefix + "/attempt", headers=member_headers).status_code == 403
    assert member.post(f"/admin/guides/{guide}", headers=member_headers, data={"action": "APPROVE"}).status_code == 403
    assert admin.post(f"/admin/guides/{guide}", headers=admin_headers, data={"action": "APPROVE"}).status_code == 302
    assert member.get("/tai-khoan").status_code == 302
    member, member_headers = client(101, 2)
    started = member.post(prefix + "/attempt", headers=member_headers)
    assert started.status_code == 200 and not started.json["resumed"]
    assert member.post("/api/v1/conversation", json={"message": "Lịch sử Hội An"},
                       headers=member_headers).status_code == 423
    questions = member.get(prefix + "/attempt").json["questions"]
    assert len(questions) == len({row["id"] for row in questions}) == 200
    assert all("correct_index" not in row for row in questions)

    barrier = Barrier(4)
    def answer(question):
        tab, headers = client(101, 2)
        barrier.wait(timeout=5)
        response = tab.post(prefix + "/answer", json={"question_id": question["id"], "selected": 1},
                            headers=headers)
        return response.status_code

    with ThreadPoolExecutor(max_workers=4) as pool:
        assert list(pool.map(answer, questions[:4])) == [200] * 4
    result = member.post(prefix + "/submit", json={"score": 999}, headers=member_headers)
    assert result.status_code == 200
    assert result.json["score"] == result.json["correct_count"] == 4 and result.json["rank"] == 1
    assert member.post(prefix + "/attempt", headers=member_headers).status_code == 409
    assert member.post(prefix + "/answer", json={"question_id": questions[0]["id"], "selected": 2},
                       headers=member_headers).status_code == 403
    assert member.get("/journey").status_code == 200
    _execution_receipt(record_property, processes=("08","11","14","15","16","17"),
                       attempt_id=started.json["attempt_id"], question_count=len(questions),
                       score=result.json["score"], rank=result.json["rank"], final_state=result.json["status"])

    applicant, applicant_headers = client(103)
    partner_path = f"/admin/doi-tac/{partner}"
    assert applicant.post(partner_path,headers=applicant_headers,data={"action":"APPROVE"}).status_code==403
    assert admin.post(partner_path,data={"action":"APPROVE"}).status_code==400
    assert admin.post(partner_path,headers=admin_headers,data={"action":"APPROVE"}).status_code==302
    assert applicant.post("/api/v1/conversation",headers=applicant_headers,
                          json={"message":"Lịch sử Hội An"}).status_code in {401,403}
    with applicant.session_transaction() as session:
        assert "uid" not in session
    partner_client, partner_headers = client(103, 2)
    assert partner_client.get("/profile").status_code==200
    assert partner_client.post("/api/v1/conversation",headers=partner_headers,
                               json={"message":"Lịch sử Hội An"}).status_code==403
    assert admin.post(partner_path,headers=admin_headers,data={"action":"MORE"}).status_code==302
    c=db()
    try:
        final=c.execute("SELECT u.role,u.session_version,p.verification_status FROM users u "
                        "JOIN user_identity_profiles p ON p.user_id=u.id WHERE u.id=?",(103,)).fetchone()
        assert (final["role"],final["session_version"],final["verification_status"])==("USER",3,"PENDING")
    finally:
        c.close()
    _execution_receipt(record_property,processes=("12","14"),application_id=partner,
                       account_type="SHOPPING",role=final["role"],
                       session_version=final["session_version"],state=final["verification_status"])


def test_release_reader_and_checkpoint_permissions_are_separate(postgres_dsn):
    from psycopg import connect,errors,sql
    from psycopg.types.json import Jsonb
    ledger=PostgresKnowledgeLedger(postgres_dsn)
    claim=reviewed_claim()
    ledger.initialize([claim])
    reader=sql.Identifier("hdvia_qa_reader_"+uuid4().hex)
    worker=sql.Identifier("hdvia_qa_worker_"+uuid4().hex)
    with connect(postgres_dsn,autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE ROLE {} NOLOGIN").format(reader))
        admin.execute(sql.SQL("CREATE ROLE {} NOLOGIN").format(worker))
        try:
            for role in (reader,worker):
                admin.execute(sql.SQL("GRANT USAGE ON SCHEMA hdvia_knowledge TO {}").format(role))
            admin.execute(sql.SQL("GRANT SELECT ON hdvia_knowledge.current_claim, hdvia_knowledge.ledger_version TO {}").format(reader))
            admin.execute(sql.SQL("GRANT SELECT ON hdvia_knowledge.task_checkpoint_revision TO {}").format(worker))
            admin.execute(sql.SQL("GRANT EXECUTE ON FUNCTION hdvia_knowledge.append_task_checkpoint(text,integer,jsonb) TO {}").format(worker))
            admin.execute(sql.SQL("SET ROLE {}").format(reader))
            assert admin.execute("SELECT count(*) FROM hdvia_knowledge.current_claim").fetchone()==(1,)
            with pytest.raises(errors.InsufficientPrivilege):
                admin.execute("SELECT hdvia_knowledge.append_revision(%s,%s,%s)",(claim["knowledge_id"],1,Jsonb({"status":"REVOKED"})))
            with pytest.raises(errors.InsufficientPrivilege):
                admin.execute("SELECT payload FROM hdvia_knowledge.task_checkpoint_revision")
            admin.execute("RESET ROLE")
            admin.execute(sql.SQL("SET ROLE {}").format(worker))
            assert admin.execute("SELECT hdvia_knowledge.append_task_checkpoint(%s,%s,%s)",("qa:release:task",0,Jsonb({"state":"HELD","publication_authorized":False}))).fetchone()==("STAGED",)
            with pytest.raises(errors.InsufficientPrivilege):
                admin.execute("DELETE FROM hdvia_knowledge.task_checkpoint_revision")
            with pytest.raises(errors.InsufficientPrivilege):
                admin.execute("SELECT hdvia_knowledge.append_revision(%s,%s,%s)",(claim["knowledge_id"],1,Jsonb({"status":"REVOKED"})))
        finally:
            admin.execute("RESET ROLE")
            for role in (reader,worker):
                admin.execute(sql.SQL("DROP OWNED BY {}").format(role))
                admin.execute(sql.SQL("DROP ROLE {}").format(role))
    assert ledger.current(claim["knowledge_id"])["status"]=="VERIFIED"


def test_unified_preview_preflight_requires_exact_inventory(postgres_dsn,tmp_path):
    import hashlib
    import shutil
    from qa.preview_unified_preflight import expected_inventory, inspect
    from qa.production_storage_preflight import MIGRATIONS
    source_root=Path(__file__).resolve().parents[1]
    root=tmp_path/"historical-fixture"
    (root/"migrations").mkdir(parents=True)
    for name in MIGRATIONS:
        shutil.copyfile(source_root/"migrations"/name,root/"migrations"/name)
    warehouse=root/"data"/"warehouse"
    warehouse.mkdir(parents=True)
    # A nonempty historical contract is tested on a synthetic archive only,
    # with an actual checksum and non-initial revision, not on the clean seed.
    seed=reviewed_claim(knowledge_id="qa:expected:seed",revision=1)
    archived=reviewed_claim(knowledge_id="qa:expected:archive",revision=4)
    (warehouse/"typed_knowledge_seed_v3.json").write_text(json.dumps({"records":[seed]}),encoding="utf8")
    path=warehouse/"validated_knowledge.jsonl"
    raw=(json.dumps(archived,ensure_ascii=False)+"\n").encode("utf8")
    path.write_bytes(raw)
    Path(str(path)+".sha256").write_text(hashlib.sha256(raw).hexdigest(),encoding="ascii")
    ledger=PostgresKnowledgeLedger(postgres_dsn)
    ledger.initialize([reviewed_claim(knowledge_id="qa:preview-fixture")])
    held=inspect(root,ledger)
    assert held["schema_present"] and held["checkpoint_read"]
    assert not held["ledger_preflight_pass"]
    assert held["alignment"]["states"]["MISSING_REVIEWED_REVISION"]>0
    expected=expected_inventory(root)
    assert {r["knowledge_id"]:r["revision"] for r in expected} == {
        "qa:expected:seed":1,"qa:expected:archive":4}
    assert not held["deployment_authorized"]
    assert not held["worker_runtime_tested"]


# Real PostgreSQL transactions with deterministic provider fixtures.
# These tests never contact a public API or a deployed environment.
def _shared_weather_fixture(lat, lon, days):
    from datetime import datetime, timedelta
    import weather_shared as w
    day = datetime.now(w.LOCAL).date()
    daily = {"time": [(day + timedelta(days=i)).isoformat() for i in range(days)]}
    for key, value in (("weather_code", 1), ("temperature_2m_min", 22),
                       ("temperature_2m_max", 28), ("precipitation_probability_max", 30),
                       ("wind_speed_10m_max", 12), ("precipitation_sum", 1)):
        daily[key] = [value] * days
    return {"ok": True, "provider": "open_meteo", "status_code": 200,
            "attempts": 1, "data": {"latitude": lat, "longitude": lon,
            "utc_offset_seconds": 25200, "timezone": "Asia/Ho_Chi_Minh",
            "daily_units": {"time": "iso8601", **w.FIELDS}, "daily": daily}}


def _shared_weather_db(dsn):
    from persistent_db import PersistentConnection
    return PersistentConnection(dsn, backend="postgres")


def _shared_weather_setup(dsn):
    import weather_shared as w
    c = _shared_weather_db(dsn)
    try:
        w.create_schema(c)
        c.commit()
    finally:
        c.close()
    return lambda: _shared_weather_db(dsn)


def test_shared_weather_concurrent_worker_handoff(postgres_dsn):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    from unittest.mock import Mock
    import weather_shared as w
    db = _shared_weather_setup(postgres_dsn)
    started, release = Event(), Event()
    calls = []

    def provider(lat, lon, days):
        calls.append((lat, lon, days))
        started.set()
        if not release.wait(10):
            raise RuntimeError("Fixture handoff timeout")
        return _shared_weather_fixture(lat, lon, days)

    never = Mock(side_effect=AssertionError("Second worker must not call provider"))
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(w.fetch_shared, provider, 16.05, 108.2, 7, connect=db)
        try:
            assert started.wait(8), "First worker must commit a lease before calling provider"
            second = pool.submit(w.fetch_shared, never, 16.05, 108.2, 7, connect=db)
            busy = second.result(timeout=8)
            assert busy["ok"] is False and busy["failure_class"] == "SHARED_PROVIDER_BUSY"
            assert busy["attempts"] == 0
        finally:
            release.set()
        live = first.result(timeout=8)
    assert live["ok"] is True and live["freshness"]["state"] == "LIVE"
    hit = w.fetch_shared(never, 16.05, 108.2, 7, connect=db)
    assert hit["ok"] is True and hit["freshness"]["state"] == "CACHE"
    assert hit["attempts"] == 0 and hit["freshness"]["fetched_at"] == live["freshness"]["fetched_at"]
    assert calls == [(16.05, 108.2, 7)]
    never.assert_not_called()
    c = db()
    try:
        assert c.execute("SELECT used FROM hdvia_weather_gate WHERE provider='open_meteo'").fetchone()[0] == 1
        assert c.execute("SELECT count(*) FROM hdvia_weather_cache").fetchone()[0] == 1
    finally:
        c.close()


def test_shared_weather_429_and_budget_hold_other_workers(postgres_dsn):
    from unittest.mock import Mock
    import weather_shared as w
    db = _shared_weather_setup(postgres_dsn)
    limited = Mock(return_value={"ok": False, "provider": "open_meteo",
        "status_code": 429, "failure_class": "RATE_LIMIT", "attempts": 1,
        "retry_after_seconds": 3600})
    first = w.fetch_shared(limited, 16.05, 108.2, 7, connect=db)
    assert first["status_code"] == 429
    never = Mock(side_effect=AssertionError("Budget or rate-limit bypass"))
    held = w.fetch_shared(never, 15.88, 108.33, 7, connect=db)
    assert held["failure_class"] == "SHARED_RATE_LIMIT" and held["attempts"] == 0
    c = db()
    try:
        gate = c.execute("SELECT *, EXTRACT(EPOCH FROM clock_timestamp())::double precision AS stamp FROM hdvia_weather_gate WHERE provider='open_meteo'").fetchone()
        assert gate["used"] == 1 and gate["cooldown_until"] - gate["stamp"] > 3500
        assert c.execute("SELECT count(*) FROM hdvia_weather_cache").fetchone()[0] == 0
        # Advance only this disposable test database's gate, never a live provider.
        c.execute("UPDATE hdvia_weather_gate SET cooldown_until=0, used=? WHERE provider='open_meteo'", (w.DAILY_CAP,))
        c.commit()
    finally:
        c.close()
    capped = w.fetch_shared(never, 15.88, 108.33, 7, connect=db)
    assert capped["failure_class"] == "SHARED_DAILY_BUDGET" and capped["attempts"] == 0
    limited.assert_called_once()
    never.assert_not_called()


def test_shared_weather_expired_lease_fences_old_result_and_cache_expiry(postgres_dsn):
    from unittest.mock import Mock
    import weather_shared as w
    db = _shared_weather_setup(postgres_dsn)
    lat, lon, days = 16.05, 108.2, 7
    assert w._claim(db, lat, lon, days, 900, "old-fixture") is None
    c = db()
    try:
        c.execute("UPDATE hdvia_weather_gate SET lease_until=0 WHERE provider='open_meteo'")
        c.commit()
    finally:
        c.close()
    assert w._claim(db, lat, lon, days, 900, "new-fixture") is None
    result = _shared_weather_fixture(lat, lon, days)
    assert w._finish(db, "old-fixture", result, lat, lon, days, 900)["failure_class"] == "SHARED_RECEIPT_LOST"
    assert w._finish(db, "new-fixture", result, lat, lon, days, 900)["ok"] is True
    c = db()
    try:
        assert c.execute("SELECT used FROM hdvia_weather_gate WHERE provider='open_meteo'").fetchone()[0] == 2
        c.execute("UPDATE hdvia_weather_cache SET expires_epoch=0")
        c.commit()
    finally:
        c.close()
    # Deliberately exhaust the budget, so expiry cannot return a stale forecast.
    c = db()
    try:
        c.execute("UPDATE hdvia_weather_gate SET cooldown_until=0, used=? WHERE provider='open_meteo'", (w.DAILY_CAP,))
        c.commit()
    finally:
        c.close()
    never = Mock(side_effect=AssertionError("Expired cache must not bypass the budget"))
    held = w.fetch_shared(never, lat, lon, days, connect=db)
    assert held["ok"] is False and held["failure_class"] == "SHARED_DAILY_BUDGET"
    assert "data" not in held
    never.assert_not_called()


def test_unified_catalog_handoff_retains_all_held_children(postgres_dsn,tmp_path,monkeypatch):
    from qa.unified_learning_handoff import handoff
    from qa.preview_unified_cycle import catalog_cursor, review_capacity
    from memory_brain import MemoryBrain
    from research_completion_ledger import ResearchCompletionLedger
    from research_brain import ResearchBrain
    monkeypatch.setenv("HDVIA_TASK_CHECKPOINT_BACKEND","postgres")
    monkeypatch.setenv("HDVIA_KNOWLEDGE_LEDGER_BACKEND","postgres")
    monkeypatch.setenv("HDVIA_QA_KNOWLEDGE_DATABASE_URL",postgres_dsn)
    monkeypatch.delenv("VERCEL_ENV",raising=False)
    parent={"task_id":"qa:parent","question":"Fixture parent?","entity_id":"qa:entity",
        "entity":"Fixture","domain":"HISTORY","recognition_gap_key":"gap:parent",
        "publication_authorized":False,"curator_approved_for_publication":False}
    children=ResearchBrain().plan([
        {"question":"Fixture child "+str(i),"entity_id":"qa:entity","entity":"Fixture",
        "domain":"HISTORY","parent_task_id":"qa:parent","review_only":True,
        "execution_authorized":False,"source_read_authorized":False,"review_lane":True,
        "review_source_allowlist":["wikipedia"],"publication_authorized":False}
        for i in range(3)],max_tasks=3)
    memory=MemoryBrain(tmp_path/"producer")
    saved=memory.remember_tasks(children)
    completion=ResearchCompletionLedger(tmp_path/"producer")
    completion.mark(parent,{"decision":"DONE","quality_state":"WAITING_CURATOR"},
                    {"status":"CANDIDATE_REVIEW"})
    restart=MemoryBrain(tmp_path/"restart")
    reviewer=ResearchCompletionLedger(tmp_path/"restart")
    result={"ok":True,"promoted_claims":0,"verified_claims":0,"executed_tasks":1,
        "collected":[{"task_id":"qa:parent"}],"next_tasks":saved,
        "next_research_tasks":3,"durably_queued_followups":3}
    sha="a"*40
    report=handoff([parent],result,restart._shared,reviewer,sha=sha)
    assert len(report["followup_receipts"])==3
    assert all(r["execution_held"] for r in report["followup_receipts"])
    assert report["unresolved_reviews"]==1 and report["quality_gaps_closed"]==0
    assert catalog_cursor("",[parent],result,report)=="gap:parent"
    assert review_capacity({"target_sha":sha,"learning_handoff":report},sha)==2
    with pytest.raises(ValueError,match="Incomplete durable child handoff"):
        handoff([parent],{**result,"next_tasks":saved[:2],"next_research_tasks":2},
            restart._shared,reviewer,sha=sha)


def test_exact_manual_frozen_answer_reads_reviewed_claim_without_receipt_write(postgres_dsn,tmp_path,monkeypatch):
    from conversation_engine import ConversationIntelligenceEngine, _published_cognition_enabled
    from knowledge_layer import _request_ledger
    from qa.unified_review_feedback import snapshot_retest
    from qa.frozen_answer_scope import manual_review_enabled
    from task_checkpoint_store import configured_task_checkpoints
    from selfqa_feedback_loop import offline
    from psycopg import connect
    sha="a"*40
    env={"VERCEL_ENV":"qa","GITHUB_ACTIONS":"true","GITHUB_REPOSITORY":"thanhhaitk01/hdvia",
         "GITHUB_EVENT_NAME":"workflow_dispatch","GITHUB_REF":"refs/heads/qa/issue-59-release-gate",
         "GITHUB_SHA":sha,"HDVIA_UNIFIED_PREVIEW_SHA":sha,"HDVIA_AUTOMATION_STOP":"0",
         "HDVIA_KNOWLEDGE_LEDGER_BACKEND":"postgres","HDVIA_TASK_CHECKPOINT_BACKEND":"postgres",
         "HDVIA_QA_KNOWLEDGE_DATABASE_URL":postgres_dsn,"HDVIA_PUBLISHED_COGNITION":"1",
         "HDVIA_BETA3_COGNITION_PREVIEW":"0","HDVIA_PREVIEW_TYPED_SEED":"0",
         "HDVIA_PRODUCTION_LEDGER_READ":"0"}
    for key,value in env.items():
        monkeypatch.setenv(key,value)
    for key in ("VERCEL","DATABASE_URL","POSTGRES_URL","NEON_DATABASE_URL","NEON_POSTGRES_URL"):
        monkeypatch.delenv(key,raising=False)
    ledger=PostgresKnowledgeLedger(postgres_dsn)
    claim=reviewed_claim()
    ledger.initialize([claim])
    assert not _published_cognition_enabled()
    def actual(row,engine,*,lookup):
        assert manual_review_enabled() and _published_cognition_enabled()
        answer=engine.answer("Lịch sử Mỹ Sơn",allow_inline_research=False)
        assert claim["value"] in answer["answer"]
        assert any({"knowledge_id":claim["knowledge_id"],"revision":1} in e.get("claim_revisions",[])
                   for e in answer["knowledge_evidence"])
        return {"actual_answer_retested":True,"state":"QA_FIXTURE"}
    out=snapshot_retest({},ConversationIntelligenceEngine(),ledger=ledger,retest=actual,
        offline=offline,scope_var=_request_ledger,store=configured_task_checkpoints(),sha=sha)
    assert out["state"]=="QA_FIXTURE"
    assert not manual_review_enabled() and not _published_cognition_enabled()
    with connect(postgres_dsn) as conn:
        assert conn.execute("SELECT count(*) FROM hdvia_knowledge.task_checkpoint_revision").fetchone()[0]==0


def test_open_catalog_gap_survives_restart_and_is_not_recollected(postgres_dsn,tmp_path,monkeypatch):
    from research_completion_ledger import ResearchCompletionLedger
    from qa.unified_learning_handoff import handoff
    from qa.preview_unified_cycle import catalog_batch,confirm_catalog_review_receipts,catalog_cursor
    from task_checkpoint_store import configured_task_checkpoints
    from unittest.mock import Mock
    monkeypatch.setenv("HDVIA_TASK_CHECKPOINT_BACKEND","postgres")
    monkeypatch.setenv("HDVIA_KNOWLEDGE_LEDGER_BACKEND","postgres")
    monkeypatch.setenv("HDVIA_QA_KNOWLEDGE_DATABASE_URL",postgres_dsn)
    monkeypatch.delenv("VERCEL_ENV",raising=False)
    task={"task_id":"qa:open-catalog","question":"Fixture?",
          "entity_id":"gap:fixture","candidate_id":"gap:fixture","domain":"HISTORY",
          "question_id":"gap:fixture:history","recognition_gap_key":"gap:fixture:history",
          "identity_resolution_status":"UNRESOLVED","curator_approved_for_publication":False}
    producer=ResearchCompletionLedger(tmp_path/"producer")
    producer.mark(task,{"decision":"RESEARCH_AGAIN","quality_state":"EVIDENCE_INCOMPLETE"},
                  {"status":"UNVERIFIED"})
    consumer=ResearchCompletionLedger(tmp_path/"restart")
    assert not consumer.is_completed(task)
    assert consumer.pending_quality_review(task)["next_action"]=="REVIEW_MISSING_EVIDENCE"
    orch=Mock()
    orch.completion_ledger=consumer
    result=catalog_batch(orch,[task])
    orch.execute_research_cycle.assert_not_called()
    report=handoff([task],result,configured_task_checkpoints(),consumer,sha="a"*40)
    assert report["unresolved_reviews"]==1
    assert report["review_identities"][0]["recognition_gap_key"]==task["recognition_gap_key"]
    assert report["quality_gaps_closed"]==0
    assert catalog_cursor("",[task],result,report)==task["recognition_gap_key"]
    confirm_catalog_review_receipts({"collected":[{"task_id":task["task_id"]}]},report)
    assert not consumer.is_completed(task)
    assert consumer.pending_quality_review({**task,"recognition_gap_key":None}) is None


def test_catalog_child_receipts_recovered_across_workers(postgres_dsn,tmp_path,monkeypatch):
    from memory_brain import MemoryBrain
    from qa.unified_learning_handoff import reconcile_catalog_children
    from task_checkpoint_store import configured_task_checkpoints
    monkeypatch.setenv("HDVIA_TASK_CHECKPOINT_BACKEND","postgres")
    monkeypatch.setenv("HDVIA_KNOWLEDGE_LEDGER_BACKEND","postgres")
    monkeypatch.setenv("HDVIA_QA_KNOWLEDGE_DATABASE_URL",postgres_dsn)
    monkeypatch.delenv("VERCEL_ENV",raising=False)
    parent={"task_id":"qa:parent-recovery","entity_id":"gap:fixture","candidate_id":"gap:fixture",
        "question":"Fixture parent?","question_id":"gap:fixture:history","domain":"HISTORY",
        "recognition_gap_key":"gap:fixture:history","identity_resolution_status":"UNRESOLVED",
        "curator_approved_for_publication":False}
    child={**parent,"task_id":"qa:child-recovery","parent_task_id":parent["task_id"],
        "question":"Fixture child?","question_id":"qa:child-q","review_lane":True,
        "review_source_allowlist":["wikipedia"],"review_only":True,"execution_authorized":False,
        "source_read_authorized":False,"publication_authorized":False,
        "publication_policy":"REVIEW_REQUIRED"}
    child.pop("recognition_gap_key")
    MemoryBrain(tmp_path/"first").remember_task(child)
    store=configured_task_checkpoints()
    first=reconcile_catalog_children(store,[parent])
    assert len(first)==1 and first[0]["execution_held"] is True
    assert first[0]["parent_task_id"]==parent["task_id"]
    restarted=MemoryBrain(tmp_path/"second")
    assert reconcile_catalog_children(restarted._shared,[parent],prior_receipts=first)==first
    with pytest.raises(ValueError,match="Missing or changed"):
        reconcile_catalog_children(store,[parent],prior_receipts=[{**first[0],"revision":999}])


def test_editorial_hold_rechecked_after_durable_transfer(postgres_dsn,tmp_path,monkeypatch):
    from qa.editorial_hold_queue import transfer_reviewed_holds,read_holds
    from qa.unified_review_feedback import review_handoff,REVIEW_KEY
    from research_completion_ledger import ResearchCompletionLedger
    from task_checkpoint_store import configured_task_checkpoints
    from contextlib import nullcontext
    monkeypatch.setenv("HDVIA_TASK_CHECKPOINT_BACKEND","postgres")
    monkeypatch.setenv("HDVIA_KNOWLEDGE_LEDGER_BACKEND","postgres")
    monkeypatch.setenv("HDVIA_QA_KNOWLEDGE_DATABASE_URL",postgres_dsn)
    monkeypatch.delenv("VERCEL_ENV",raising=False)
    task={"task_id":"qa:hold","question":"Fixture?","entity_id":"gap:fixture",
        "candidate_id":"gap:fixture","domain":"HISTORY","question_id":"gap:fixture:history",
        "recognition_gap_key":"gap:fixture:history","identity_resolution_status":"UNRESOLVED",
        "curator_approved_for_publication":False}
    sha="a"*40
    completion=ResearchCompletionLedger(tmp_path/"producer")
    completion.mark(task,{"decision":"RESEARCH_AGAIN","quality_state":"EVIDENCE_INCOMPLETE"},
        {"status":"UNVERIFIED"})
    handoff={"target_sha":sha,"publication_authorized":False,"review_identities":[task]}
    independent=review_handoff(handoff,completion,None,lookup=lambda k:None,sha=sha,offline=nullcontext)
    store=configured_task_checkpoints()
    assert store.append(REVIEW_KEY,{**independent,"handoff_revision":1},expected_revision=0)=="COMMITTED"
    prior={"target_sha":sha,"learning_handoff":handoff}
    updated,n=transfer_reviewed_holds(store,completion,prior,sha=sha,handoff_revision=1)
    assert n==1
    held=read_holds(store,updated["learning_handoff"]["editorial_hold_ids"],sha)
    assert held[task["task_id"]]["quality_gap_closed"] is False
    restart=ResearchCompletionLedger(tmp_path/"restart")
    report=review_handoff(updated["learning_handoff"],restart,None,lookup=lambda k:None,sha=sha,
        offline=nullcontext,held_identities=[row["identity"] for row in held.values()])
    assert report["editorial_holds_rechecked"]==1 and report["reviewed"]==1
    assert report["quality_gaps_closed"]==0 and not restart.is_completed(task)


@pytest.fixture
def synthetic_craft_packets(tmp_path,monkeypatch):
    """Exercise exact historic metadata handoffs without importing real evidence."""
    import reviewed_official_register_metadata as metadata
    from historical_province_references import GROUPS
    mapping={name:"adm:"+code for code,_,names in GROUPS for name in names}
    rows=[]
    for label,name in zip(("289","316","433","434"),("Hà Giang","Ninh Bình","Vĩnh Long","Bình Phước")):
        rows.append({"row_label":label,"subject":"QA fictional craft "+label,
                     "decision_number":"999999/QĐ-BVHTTDL","decision_date":"2020-01-01",
                     "historical_province":name,"publisher_category":metadata.CATEGORY})
    candidate=tmp_path/"synthetic-candidate.json"
    candidate.write_text(json.dumps({"schema":"official-craft-candidate-metadata-v1",
        "source_url":metadata.SOURCE,"checked_on":"2026-12-15","publication_authorized":False,
        "automatic_collection":False,"records":rows}),encoding="utf8")
    monkeypatch.setattr(metadata,"CANDIDATE_PACKET",candidate)
    # Deliberately fictitious corroboration, never used as public evidence.
    return {"schema":"qa-manual-craft-corroboration-v1","publication_authorized":False,
        "automatic_collection":False,"checked_on":"2026-12-15","records":[
        {**r,"entity_id":mapping[r["historical_province"]],"source_url":"https://example.org/qa/"+r["row_label"],
         "source":"QA synthetic corroboration","locator":"QA only"} for r in rows]}


def test_real_retained_official_metadata_handoff_to_independent_review(postgres_dsn,tmp_path,monkeypatch,synthetic_craft_packets):
    from official_authority_review import retain_scoped_candidate_evidence,verify_scoped_candidate_evidence
    from research_evidence_ledger import ResearchEvidenceLedger
    from research_result_evaluator import ResearchResultEvaluator
    from research_completion_ledger import ResearchCompletionLedger
    from reviewed_official_register_metadata import retained_candidate_metadata
    from qa.unified_review_feedback import review_handoff
    from historical_province_references import GROUPS
    from contextlib import nullcontext
    monkeypatch.setenv("HDVIA_TASK_CHECKPOINT_BACKEND","postgres")
    monkeypatch.setenv("HDVIA_KNOWLEDGE_LEDGER_BACKEND","postgres")
    monkeypatch.setenv("HDVIA_QA_KNOWLEDGE_DATABASE_URL",postgres_dsn)
    monkeypatch.delenv("VERCEL_ENV",raising=False)
    producer=ResearchEvidenceLedger(tmp_path/"producer")
    restarted=ResearchEvidenceLedger(tmp_path/"consumer")
    completion=ResearchCompletionLedger(tmp_path/"producer")
    mapping={name:"adm:"+code for code,_,names in GROUPS for name in names}
    identities=[]
    for name in ("Hà Giang","Ninh Bình","Vĩnh Long","Bình Phước"):
        eid=mapping[name]
        task={"task_id":"qa:metadata:"+eid,"entity_id":eid,"entity":name,
              "question":"Nghề thủ công truyền thống tại "+name+"?","domain":"CULTURE","topic_id":"topic:25"}
        assert len(retained_candidate_metadata(task))==1
        ids=retain_scoped_candidate_evidence(task,producer)
        assert len(ids)==1 and retain_scoped_candidate_evidence(task,restarted)==ids
        assert verify_scoped_candidate_evidence(task,ids,restarted.get_shared)["count"]==1
        evaluation=ResearchResultEvaluator().evaluate(task,{"status":"UNVERIFIED"},[],
                      pipeline={"official_metadata_evidence_ids":ids})
        assert evaluation["quality_state"]=="WAITING_CURATOR"
        completion.mark(task,evaluation,{"status":"UNVERIFIED"})
        assert not completion.is_completed(task)
        identities.append(task)
        assert retain_scoped_candidate_evidence({**task,"topic_id":"topic:20"},producer)==[]
    sha="a"*40
    handoff={"target_sha":sha,"publication_authorized":False,"review_identities":identities}
    review=review_handoff(handoff,ResearchCompletionLedger(tmp_path/"restart"),None,
        lookup=lambda _:None,sha=sha,offline=nullcontext,metadata_lookup=restarted.get_shared)
    assert review["reviewed"]==4 and review["actual_answer_retests"]==0
    assert all(row["editorial"]["official_metadata_count"]==1 and
               row["editorial"]["official_metadata_state"]=="EXACT_PRIMARY_METADATA_RETAINED_REVIEW_REQUIRED"
               for row in review["rows"])
    assert review["quality_gaps_closed"]==0


def test_real_reviewed_register_candidates_to_actual_conversation(postgres_dsn,tmp_path,monkeypatch,synthetic_craft_packets):
    """Synthetic historical fields and review contract, disposable DB only.

    This does not exercise autonomous live collection or grant real-world
    publication. Require exact candidate readback, then replay this bounded
    review-shaped fixture increment using the existing append/event/sync path.
    """
    from contextlib import nullcontext
    from official_authority_review import retain_scoped_candidate_evidence
    from reviewed_official_register_metadata import retained_candidate_metadata,SOURCE
    from research_evidence_ledger import ResearchEvidenceLedger
    from research_completion_ledger import ResearchCompletionLedger
    from research_result_evaluator import ResearchResultEvaluator
    from knowledge_event_bus import KnowledgeEventBus
    from knowledge_sync_engine import KnowledgeSyncEngine
    from qa.integrated_internet_qa import append_reviewed_increment
    from qa.unified_review_feedback import review_handoff,snapshot_retest
    from qa.completed_research_answer_review import retest
    from conversation_engine import ConversationIntelligenceEngine
    from knowledge_layer import _request_ledger
    from task_checkpoint_store import configured_task_checkpoints
    from selfqa_feedback_loop import offline
    from knowledge_cognition import BY_ID
    from province_data import PROVINCES_CURRENT
    from historical_province_references import GROUPS

    monkeypatch.setenv("HDVIA_TASK_CHECKPOINT_BACKEND","postgres")
    monkeypatch.setenv("HDVIA_KNOWLEDGE_LEDGER_BACKEND","postgres")
    monkeypatch.setenv("HDVIA_QA_KNOWLEDGE_DATABASE_URL",postgres_dsn)
    monkeypatch.delenv("VERCEL_ENV",raising=False)
    packet=synthetic_craft_packets
    assert packet["schema"]=="qa-manual-craft-corroboration-v1"
    assert packet["publication_authorized"] is False and packet["automatic_collection"] is False
    assert {row["row_label"] for row in packet["records"]}=={"289","316","433","434"}
    assert len(packet["records"])==4
    mapping={name:"adm:"+code for code,_,names in GROUPS for name in names}
    provinces={"adm:"+str(p["code"]):p["name"] for p in PROVINCES_CURRENT}
    ledger=PostgresKnowledgeLedger(postgres_dsn)
    ledger.initialize([reviewed_claim(knowledge_id="qa:bootstrap",entity_id="qa:bootstrap",entity="Fixture bootstrap")])
    producer=ResearchEvidenceLedger(tmp_path/"producer")
    completion=ResearchCompletionLedger(tmp_path/"producer")
    claims=[]; tasks=[]
    for row in packet["records"]:
        eid=row["entity_id"]
        assert mapping[row["historical_province"]]==eid
        name=provinces[eid]
        task={"task_id":"qa:corroborated:"+eid,"entity_id":eid,"entity":name,
            "question":BY_ID["topic:25"][2][0]+" "+name,"domain":"ECONOMY","topic_id":"topic:25"}
        candidates=retained_candidate_metadata(task)
        assert len(candidates)==1
        original=candidates[0]["metadata"]
        assert all(original[k]==row[k] for k in
            ("row_label","subject","decision_number","decision_date","historical_province"))
        assert row["source_url"].startswith("https://") and row["source_url"]!=SOURCE
        ids=retain_scoped_candidate_evidence(task,producer)
        assert len(ids)==1
        ev={"status":"UNVERIFIED"}
        evaluation=ResearchResultEvaluator().evaluate(task,ev,[],
            pipeline={"official_metadata_evidence_ids":ids})
        completion.mark(task,evaluation,ev)
        assert completion.pending_quality_review(task)["next_action"]=="REVIEW_EXACT_CANDIDATE"
        # Scoped historical metadata is transformed into an original factual
        # description; no copied article, current operations, or blanket
        # claim that a second report of the decision is independent evidence.
        value=(f"{row['subject']} là một ví dụ nghề thủ công truyền thống gắn với vùng "
               f"{row['historical_province']} (tên địa phương trong hồ sơ lịch sử). "
               f"Di sản được ghi danh cấp quốc gia theo Quyết định {row['decision_number']} "
               f"ngày {'/'.join(reversed(row['decision_date'].split('-')))}. "
               "Mốc này xác nhận việc ghi danh, không phải thời điểm ra đời hay tình trạng hoạt động hiện nay.")
        claims.append({"knowledge_id":"qa:craft:20261215:"+row["row_label"],"entity_id":eid,
            "entity":name,"topic_id":"topic:25","domain":"ECONOMY","question":task["question"],
            "value":value,"status":"VERIFIED","revision":1,
            "publication_status":"APPROVED_FOR_PUBLICATION",
            "verification_method":"MANUAL_AUTHORITATIVE_SOURCE_REVIEW",
            "evidence_grade":"AUTHORITATIVE_SOURCE_SCOPED",
            "sources":[SOURCE,row["source_url"]],
            "provenance":[{"source":"Cục Di sản văn hóa","url":SOURCE,
                "locator":"Danh mục quốc gia, mục "+row["row_label"],"reviewed_on":packet["checked_on"]},
                {"source":row["source"],"url":row["source_url"],"locator":row["locator"],
                 "reviewed_on":packet["checked_on"],"review_scope":"Corroborates the same designation decision only."}],
            "updated_at":packet["checked_on"]})
        tasks.append(task)

    sha="a"*40
    readback=ResearchEvidenceLedger(tmp_path/"consumer")
    restarted=ResearchCompletionLedger(tmp_path/"consumer")
    handoff={"target_sha":sha,"publication_authorized":False,"review_identities":tasks}
    reviewed=review_handoff(handoff,restarted,None,lookup=ledger.current,sha=sha,
        offline=nullcontext,metadata_lookup=readback.get_shared)
    assert reviewed["reviewed"]==4 and reviewed["quality_gaps_closed"]==0
    assert all(r["editorial"]["official_metadata_state"]=="EXACT_PRIMARY_METADATA_RETAINED_REVIEW_REQUIRED"
        for r in reviewed["rows"])
    engine=ConversationIntelligenceEngine()
    store=configured_task_checkpoints()
    def frozen(row, callback):
        with monkeypatch.context() as mp:
            for key,val in {"VERCEL_ENV":"qa","GITHUB_ACTIONS":"true",
                    "GITHUB_REPOSITORY":"thanhhaitk01/hdvia",
                    "GITHUB_EVENT_NAME":"workflow_dispatch",
                    "GITHUB_REF":"refs/heads/qa/issue-59-release-gate",
                    "GITHUB_SHA":sha,"HDVIA_UNIFIED_PREVIEW_SHA":sha,
                    "HDVIA_AUTOMATION_STOP":"0","HDVIA_PUBLISHED_COGNITION":"1",
                    "HDVIA_PRODUCTION_LEDGER_READ":"0","HDVIA_BETA3_COGNITION_PREVIEW":"0",
                    "HDVIA_PREVIEW_TYPED_SEED":"0"}.items():
                mp.setenv(key,val)
            for key in ("VERCEL","DATABASE_URL","POSTGRES_URL","NEON_DATABASE_URL","NEON_POSTGRES_URL"):
                mp.delenv(key,raising=False)
            return snapshot_retest(row,engine,ledger=ledger,retest=callback,
                offline=offline,scope_var=_request_ledger,store=store,sha=sha)
    def actual(task,consumer,*,lookup):
        result=consumer.answer(task["question"],allow_inline_research=False)
        return {"answer":result["answer"],"evidence":result.get("knowledge_evidence",[])}
    before=[frozen(task,actual) for task in tasks]
    assert all(claim["value"] not in result["answer"] for claim,result in zip(claims,before))
    bus=KnowledgeEventBus(tmp_path/"producer")
    sync=KnowledgeSyncEngine(tmp_path/"consumer")
    assert append_reviewed_increment(ledger,bus,sync,claims)=={"written":4,"dispatches_processed":8}
    assert append_reviewed_increment(ledger,bus,sync,claims)=={"written":0,"dispatches_processed":0}
    for task,claim,baseline in zip(tasks,claims,before):
        result=frozen(task,actual)
        assert result["answer"]!=baseline["answer"]
        # Match exact revision and both citations; do not infer that all
        # requested facets, facts or the overall release are accepted.
        assert claim["value"] in result["answer"]
        assert any(e.get("entity_id")==claim["entity_id"] and e.get("claim_key")=="topic:25"
            and {"knowledge_id":claim["knowledge_id"],"revision":1} in e.get("claim_revisions",[])
            and set(claim["sources"])<=set(e.get("source_urls",[])) for e in result["evidence"])
        selected=sync.confirm_research_consumption(task,{"promoted":True,"record":claim},{"ok":True})
        assert selected["consumer_confirmed"] is True, (task["task_id"],selected)
        # Mark the fixture's verified increment after explicit manual review,
        # retain original candidate IDs, and let the independent retest check
        # the exact current revision. This writes only the disposable DB.
        previous=restarted.pending_quality_review(task)
        evaluation=ResearchResultEvaluator().evaluate(task,{"status":"VERIFIED"},[],
            pipeline={"promotion":{"promoted":True,"record":claim},"sync":{"ok":True},
                      "consumer_check":selected,"official_metadata_evidence_ids":previous["official_metadata_evidence_ids"]})
        restarted.mark(task,evaluation,{"status":"VERIFIED"})
    result=review_handoff(handoff,restarted,engine,lookup=ledger.current,sha=sha,
        offline=nullcontext,retest=lambda row,consumer,*,lookup:frozen(row,retest),
        metadata_lookup=readback.get_shared)
    assert result["actual_answer_retests"]==4
    assert all(row["exact_revision_delivered"] and row["revision_unchanged"] for row in result["rows"])
    assert result["quality_gaps_closed"]==0 and result["publication_authorized"] is False


def test_preview_worker_preflight_checks_effective_grants(postgres_dsn):
    from psycopg import connect,sql
    from qa.preview_unified_preflight import worker_permissions
    worker=sql.Identifier("hdvia_qa_preview_"+uuid4().hex)
    inherited=sql.Identifier("hdvia_qa_group_"+uuid4().hex)
    with connect(postgres_dsn,autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE ROLE {} NOLOGIN NOINHERIT").format(worker))
        admin.execute(sql.SQL("CREATE ROLE {} NOLOGIN").format(inherited))
        try:
            admin.execute(sql.SQL("GRANT USAGE ON SCHEMA hdvia_knowledge TO {}").format(worker))
            admin.execute(sql.SQL("GRANT SELECT ON hdvia_knowledge.current_claim, hdvia_knowledge.ledger_version, hdvia_knowledge.task_checkpoint_revision TO {}").format(worker))
            admin.execute(sql.SQL("SET ROLE {}").format(worker))
            before=worker_permissions(admin)
            assert not before["worker_permissions_pass"] and not before["checkpoint_append"]
            admin.execute("RESET ROLE")
            admin.execute(sql.SQL("GRANT EXECUTE ON FUNCTION hdvia_knowledge.append_task_checkpoint(text,integer,jsonb) TO {}").format(worker))
            admin.execute(sql.SQL("SET ROLE {}").format(worker))
            assert worker_permissions(admin)["worker_permissions_pass"] is True
            admin.execute("RESET ROLE")
            admin.execute(sql.SQL("GRANT EXECUTE ON FUNCTION hdvia_knowledge.append_revision(text,integer,jsonb) TO {}").format(worker))
            admin.execute(sql.SQL("SET ROLE {}").format(worker))
            too_broad=worker_permissions(admin)
            assert not too_broad["worker_permissions_pass"] and not too_broad["claim_append_denied"]
            admin.execute("RESET ROLE")
            admin.execute(sql.SQL("REVOKE EXECUTE ON FUNCTION hdvia_knowledge.append_revision(text,integer,jsonb) FROM {}").format(worker))
            admin.execute(sql.SQL("GRANT {} TO {}").format(inherited,worker))
            admin.execute(sql.SQL("SET ROLE {}").format(worker))
            member=worker_permissions(admin)
            assert member["claim_append_denied"] and not member["role_memberships_denied"]
            assert not member["worker_permissions_pass"]
        finally:
            admin.execute("RESET ROLE")
            admin.execute(sql.SQL("DROP OWNED BY {}").format(worker))
            admin.execute(sql.SQL("DROP ROLE {}").format(worker))
            admin.execute(sql.SQL("DROP ROLE {}").format(inherited))


def test_governance_approval_is_consumed_once_across_worker_restart(postgres_dsn, monkeypatch, record_property):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    from qa.preview_governance import Authorization, claim_execution
    from task_checkpoint_store import PostgresTaskCheckpoints

    monkeypatch.setenv("VERCEL_ENV", "qa")
    ledger = PostgresKnowledgeLedger(postgres_dsn)
    approval = Authorization("MULTI_OPERATOR", "1" * 64, "2" * 64, "22", "33", "fixture_worker",
                             "3" * 64, "4" * 40, "55", "1", 1000, 1100)
    barrier = Barrier(2)

    def start():
        store = PostgresTaskCheckpoints(ledger)
        barrier.wait(timeout=5)
        try:
            claim_execution(store, approval, stage="collector")
        except RuntimeError as exc:
            assert str(exc) == "Protected QA governance approval already consumed"
            return "REPLAY_DENIED"
        return "COMMITTED"

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = [pool.submit(start) for _ in range(2)]
        outcome = sorted(result.result(timeout=10) for result in results)
    assert outcome == ["COMMITTED", "REPLAY_DENIED"]
    restarted = PostgresTaskCheckpoints(PostgresKnowledgeLedger(postgres_dsn))
    assert restarted.current(approval.checkpoint_key("collector"))["revision"] == 1
    assert not restarted.current(approval.checkpoint_key("collector"))["payload"][
        "independent_human_acceptance_verified"]
    with pytest.raises(RuntimeError, match="already consumed"):
        claim_execution(restarted, approval, stage="collector")
    claim_execution(restarted, approval, stage="reviewer")
    with pytest.raises(RuntimeError, match="already consumed"):
        claim_execution(restarted, approval, stage="reviewer")
    _execution_receipt(record_property, processes=("24", "26"), approval_stages=["collector", "reviewer"],
                       concurrent_collection=outcome, replay_denied_after_reconnect=True)


def test_issue64_transition_transaction_postgres(postgres_dsn, monkeypatch):
    """Exercise the actual transaction/locking primitive on disposable PG.

    Synthetic payloads only; no live QA or production endpoint. This does
    not approve or perform the one-time historical inventory migration.
    """
    from task_checkpoint_store import PostgresTaskCheckpoints
    from qa.checkpoint_transition import TRANSITION_KEY, LEGACY_SHA
    from qa.unified_review_feedback import HANDOFF_KEY, REVIEW_KEY
    from hashlib import sha256
    from psycopg import connect

    monkeypatch.setenv("VERCEL_ENV", "qa")
    monkeypatch.setenv("HDVIA_AUTOMATION_STOP", "1")
    store = PostgresTaskCheckpoints(PostgresKnowledgeLedger(postgres_dsn))
    historical = {"target_sha": LEGACY_SHA, "cursor": "gap:fixture",
                  "publication_authorized": False}
    candidate = {**historical, "target_sha": "b" * 40}
    review = {"target_sha": LEGACY_SHA, "publication_authorized": False}
    attempt = {"attempt_number": 1, "status": "STARTED_NOT_COMPLETED"}
    attempt_key = "research-attempt:fixture"
    for key, payload in ((HANDOFF_KEY, historical), (REVIEW_KEY, review),
                         (attempt_key, attempt)):
        assert store.append(key, payload, expected_revision=0) == "COMMITTED"
    with connect(postgres_dsn) as conn:
        raw = conn.execute(
            "SELECT payload::text FROM hdvia_knowledge.task_checkpoint_revision "
            "WHERE task_key=%s AND revision=1", (HANDOFF_KEY,)).fetchone()[0]
    expected = sha256(raw.encode("utf8")).hexdigest()
    marker = {"target_sha": candidate["target_sha"], "handoff_revision": 2,
              "publication_authorized": False}

    # The same catalog guard must exclude a transition while a worker holds it.
    with store.catalog_execution_guard(HANDOFF_KEY) as acquired:
        assert acquired
        with pytest.raises(LedgerUnavailable, match="Catalog is busy"):
            with store.checkpoint_transition_transaction(HANDOFF_KEY):
                pytest.fail("Transition acquired a busy guard")

    with pytest.raises(RuntimeError, match="fixture interruption"):
        with store.checkpoint_transition_transaction(HANDOFF_KEY) as txn:
            assert txn.payload_digest(HANDOFF_KEY, 1) == expected
            assert txn.history(attempt_key, 3) == [
                {"task_key": attempt_key, "revision": 1, "payload": attempt}]
            txn.stage(HANDOFF_KEY, candidate, 1)
            assert store.current(HANDOFF_KEY)["payload"] == historical
            raise RuntimeError("fixture interruption")
    assert store.current(HANDOFF_KEY)["revision"] == 1
    assert store.current(TRANSITION_KEY) is None

    # A failed second append must roll back the first, including on CAS failure.
    with pytest.raises(LedgerUnavailable, match="Stale checkpoint transition"):
        with store.checkpoint_transition_transaction(HANDOFF_KEY) as txn:
            txn.stage(HANDOFF_KEY, candidate, 1)
            txn.stage(TRANSITION_KEY, marker, 1)
    assert store.current(HANDOFF_KEY)["payload"] == historical
    assert store.current(TRANSITION_KEY) is None

    with store.checkpoint_transition_transaction(HANDOFF_KEY) as txn:
        txn.stage(HANDOFF_KEY, candidate, 1)
        txn.stage(TRANSITION_KEY, marker, 0)
        assert store.current(HANDOFF_KEY)["revision"] == 1
        assert store.current(TRANSITION_KEY) is None
    restarted = PostgresTaskCheckpoints(PostgresKnowledgeLedger(postgres_dsn))
    assert restarted.current(HANDOFF_KEY) == {
        "task_key": HANDOFF_KEY, "revision": 2, "payload": candidate}
    assert restarted.current(TRANSITION_KEY)["payload"] == marker
    assert restarted.current(REVIEW_KEY)["payload"] == review
    assert restarted.current(attempt_key)["payload"] == attempt
    with restarted.checkpoint_transition_transaction(HANDOFF_KEY) as txn:
        assert txn.payload_digest(HANDOFF_KEY, 1) == expected
    monkeypatch.setenv("HDVIA_AUTOMATION_STOP", "0")
    with pytest.raises(LedgerUnavailable, match="Stopped isolated QA required"):
        with restarted.checkpoint_transition_transaction(HANDOFF_KEY):
            pytest.fail("Running worker must not permit a transition")


def test_issue64_carryover_rechecks_inventory_and_recovers_lost_ack(postgres_dsn, monkeypatch, record_property):
    from contextlib import contextmanager
    from types import SimpleNamespace

    from qa import checkpoint_transition as transition
    from qa.unified_learning_handoff import SCOPE, _digest, _key
    from task_checkpoint_store import PostgresTaskCheckpoints

    monkeypatch.setenv("VERCEL_ENV", "qa")
    monkeypatch.setenv("HDVIA_AUTOMATION_STOP", "1")
    store = PostgresTaskCheckpoints(PostgresKnowledgeLedger(postgres_dsn))
    handoff_key, review_key = transition.HANDOFF_KEY, transition.REVIEW_KEY
    legacy = transition.LEGACY_SHA
    candidate = "b" * 40
    holds = {"execution_authorized": False, "source_read_authorized": False,
             "publication_authorized": False, "quality_gap_closed": False}
    parents, children, reviews, completions, originals = [], [], [], {}, {}

    def retain(key, payload, revision=1):
        assert store.append(key, payload, expected_revision=revision-1) == "COMMITTED"
        originals[key] = store.current(key)

    for index in (1, 2):
        gap = f"gap:issue64-fixture-{index}"
        parent = {"task_id": f"r:{index:020x}", "question": f"QA fixture {index}",
                  "entity_id": f"qa:fixture:{index}", "domain": "CULTURE",
                  "question_id": gap, "recognition_gap_key": gap,
                  "identity_resolution_status": "UNRESOLVED",
                  "curator_approved_for_publication": False}
        parents.append(parent)
        exact = {**parent, **holds, "review_only": True,
                 "completion_id": f"rc:{index:024x}", "record_id": f"rcr:{index:024x}",
                 "next_action": "REVIEW_MISSING_EVIDENCE"}
        completions[parent["task_id"]] = exact
        reviews.append({**exact, "receipt_sha256": _digest(exact), "actual_answer_retested": False,
                        "state": "HOLD_RESEARCH_OR_EDITORIAL_REVIEW"})
        retain("completion:" + exact["completion_id"], exact)
        attempt_key = "research-attempt:" + exact["completion_id"]
        for attempt in range(1, index + 1):
            retain(attempt_key, {"attempt_key": attempt_key, "attempt_number": attempt,
                                "status": "STARTED_NOT_COMPLETED",
                                "started_at": f"2025-01-0{attempt}T00:00:00Z"}, attempt)
        for child_no in range(index):
            child = {**parent, **holds, "task_id": f"qa:child:{index}:{child_no}",
                     "parent_task_id": parent["task_id"], "review_lane": True,
                     "review_source_allowlist": ["wikipedia"], "review_only": True,
                     "publication_policy": "REVIEW_REQUIRED"}
            retain(_key(child["task_id"]), child)
            children.append({"task_id": child["task_id"], "parent_task_id": parent["task_id"],
                             "scope_sha256": _digest({k: child.get(k) for k in SCOPE}),
                             "revision": 1, "execution_held": True})
    retain(handoff_key, {"target_sha": legacy, "state": "CYCLE_REVIEW_REQUIRED",
           "handoff_revision": 1, "cursor": "gap:retained", "executed_tasks": 2,
           "published": 0, "production_writes": 0, "external_ai_calls": 0,
           "publication_authorized": False, "quality_gaps_closed": 0,
           "learning_handoff": {"target_sha": legacy, "review_identities": parents,
                                "retained_child_receipts": children, "editorial_hold_ids": [],
                                "publication_authorized": False}})
    retain(review_key, {"target_sha": legacy, "state": "INDEPENDENT_REVIEW_REQUIRED",
           "handoff_revision": 1, "publication_authorized": False, "quality_gaps_closed": 0,
           "all_processes_running": False, "rows": reviews})
    completion = SimpleNamespace(pending_quality_review=lambda task: completions.get(task["task_id"]))
    transaction = store.checkpoint_transition_transaction
    with transaction(handoff_key) as txn:
        historical = {key: txn.payload_digest(key, 1) for key in (handoff_key, review_key)}
        # Only the historical content pins are substituted for synthetic records.
        monkeypatch.setattr(transition, "LEGACY_PAYLOAD_DIGESTS", historical)
        inventory = transition.transition_inventory(store, completion, txn, candidate)
        packet = transition.rehearse_carryover(store, completion, old_sha=legacy, candidate_sha=candidate)
    assert (packet["retained_parent_count"], packet["retained_child_count"],
            sum(row["attempt_markers"] for row in packet["parent_receipts"])) == (2, 3, 3)
    assert packet["fresh_review_count"] == packet["executed_retries"] == 0
    with pytest.raises(ValueError, match="Independent inventory approval"):
        transition.apply_carryover(store, completion, candidate_sha=candidate, approved_inventory="f"*64)

    @contextmanager
    def interrupted(key):
        with transaction(key) as txn:
            yield txn
            raise RuntimeError("Interrupted before commit")

    with monkeypatch.context() as fault:
        fault.setattr(store, "checkpoint_transition_transaction", interrupted)
        with pytest.raises(RuntimeError, match="Interrupted before commit"):
            transition.apply_carryover(store, completion, candidate_sha=candidate, approved_inventory=inventory)
    assert store.current(handoff_key) == originals[handoff_key]
    assert store.current(transition.TRANSITION_KEY) is None

    @contextmanager
    def lost_ack(key):
        with transaction(key) as txn:
            yield txn
        raise RuntimeError("Acknowledgement lost after commit")

    with monkeypatch.context() as fault:
        fault.setattr(store, "checkpoint_transition_transaction", lost_ack)
        with pytest.raises(RuntimeError, match="Acknowledgement lost"):
            transition.apply_carryover(store, completion, candidate_sha=candidate, approved_inventory=inventory)
    restarted = PostgresTaskCheckpoints(PostgresKnowledgeLedger(postgres_dsn))
    marker = transition.apply_carryover(restarted, completion, candidate_sha=candidate,
                                       approved_inventory=inventory)
    migrated = restarted.current(handoff_key)
    assert migrated["revision"] == 2 and migrated["payload"]["executed_tasks"] == 0
    assert migrated["payload"]["learning_handoff"]["retained_child_receipts"] == children
    assert marker == restarted.current(transition.TRANSITION_KEY)["payload"]
    from dataclasses import replace
    from qa.preview_governance import Authorization, require_checkpoint_scope

    owner = Authorization("SINGLE_OWNER", "1" * 64, "2" * 64, "11", "11", "fixture_worker",
                          "3" * 64, candidate, "55", "1", 1000, 1100, inventory)
    with restarted.catalog_execution_guard(handoff_key) as acquired:
        assert acquired
        require_checkpoint_scope(restarted, owner)
        with pytest.raises(RuntimeError, match="fingerprint mismatch"):
            require_checkpoint_scope(restarted, replace(owner, checkpoint_fingerprint="f" * 64))
        with pytest.raises(RuntimeError, match="fingerprint mismatch"):
            require_checkpoint_scope(restarted, replace(owner, target_sha="c" * 40))
    assert all(restarted.current(key) == cp for key, cp in originals.items() if key != handoff_key)
    assert transition.permits_fresh_review(restarted, migrated, originals[review_key])
    with transaction(handoff_key) as txn:
        assert {key: txn.payload_digest(key, 1) for key in historical} == historical
        assert len(txn.history(transition.TRANSITION_KEY, 1)) == 1

    # A retained dependency can advance while both visible handoff/review
    # revisions stay fixed. A lost-ACK replay must detect that drift too.
    child_key = _key(children[0]["task_id"])
    retained_child = restarted.current(child_key)
    assert restarted.append(child_key, {**retained_child["payload"], "fixture_note": "advanced"},
                            expected_revision=retained_child["revision"]) == "COMMITTED"
    assert restarted.current(handoff_key) == migrated
    assert restarted.current(review_key) == originals[review_key]
    with pytest.raises(ValueError, match="Child inventory changed"):
        transition.apply_carryover(restarted, completion, candidate_sha=candidate,
                                   approved_inventory=inventory)
    assert restarted.current(transition.TRANSITION_KEY)["payload"] == marker
    from hashlib import sha256
    from qa import preview_unified_preflight as preflight
    import subprocess

    root = Path(__file__).resolve().parents[1]
    synthetic = reviewed_claim(knowledge_id="qa:issue64-inventory")
    journal = (json.dumps(synthetic) + "\n").encode()
    files = {
        "typed_knowledge_seed_v3.json": json.dumps({"records": [synthetic]}).encode(),
        "validated_knowledge.jsonl": journal,
        "validated_knowledge.jsonl.sha256": sha256(journal).hexdigest().encode(),
    }
    with pytest.raises(RuntimeError, match="carryover receipt does not match"):
        preflight.inspect_worker(root, restarted._ledger, restarted, "c"*40)
    def git_show(args, **kwargs):
        prefix = f"{legacy}:data/warehouse/"
        assert args[:2] == ["git","show"] and args[2].startswith(prefix)
        return files[args[2].removeprefix(prefix)]
    with monkeypatch.context() as artifacts:
        artifacts.setattr(subprocess, "check_output", git_show)
        def verify_expected(_, ledger, expected):
            assert ledger is restarted._ledger
            assert [row["knowledge_id"] for row in expected] == [synthetic["knowledge_id"]]
            return {"ledger_preflight_pass": True}
        artifacts.setattr(preflight, "_inspect", verify_expected)
        assert preflight.inspect_worker(root, restarted._ledger, restarted, candidate)["expected_inventory_sha"] == legacy
        assert restarted.append(handoff_key, {**migrated["payload"],"handoff_revision":3},
                                expected_revision=2) == "COMMITTED"
        assert preflight.inspect_worker(root, restarted._ledger, restarted, candidate)["ledger_preflight_pass"]
        files["validated_knowledge.jsonl.sha256"] = b"0"*64
        with pytest.raises(RuntimeError, match="historical inventory unavailable"):
            preflight.inspect_worker(root, restarted._ledger, restarted, candidate)
    with pytest.raises(ValueError, match="advanced state"):
        transition.apply_carryover(restarted, completion, candidate_sha=candidate, approved_inventory=inventory)
    _execution_receipt(record_property,processes=("24","28"),inventory_sha256=inventory,
                       transition_sha256=_digest(marker),handoff_revision=migrated["revision"],
                       owner_fingerprint_matched=True, owner_mismatch_rejected=True,
                       parents=2,children=3,attempts=3)


@pytest.mark.usefixtures("isolated_review_settings")
def test_shared_answer_feedback_retained_and_replayed(postgres_dsn,tmp_path,monkeypatch,record_property):
    from intelligence_orchestrator import IntelligenceOrchestrator
    from knowledge_recognition import recognize
    from unittest.mock import Mock
    from memory_brain import MemoryBrain

    monkeypatch.setenv("VERCEL_ENV","qa")
    monkeypatch.setenv("HDVIA_TASK_CHECKPOINT_BACKEND","postgres")
    monkeypatch.setenv("HDVIA_KNOWLEDGE_LEDGER_BACKEND","postgres")
    monkeypatch.setenv("HDVIA_QA_KNOWLEDGE_DATABASE_URL",postgres_dsn)
    monkeypatch.setenv("HDVIA_AUTOMATION_STOP","0")
    ledger=PostgresKnowledgeLedger(postgres_dsn)
    with ledger._connect() as conn:
        epoch=conn.execute("SELECT epoch FROM hdvia_knowledge.ledger_version WHERE singleton").fetchone()[0]
    ledger.initialize_empty_foundation(expected_epoch=epoch)
    subject=next(e for e in recognize("Lịch sử Mỹ Sơn")["entities"] if e["entity_id"]=="dst:my-son")
    payload={"answer":"Chưa đủ thông tin","data_status":"UNKNOWN","places":[subject],
             "cognition":{"action":"LOOKUP","total":1,"complete":False,"fulfilled":0,
                          "coverage":[{"entity_id":subject["entity_id"],"topic_id":"topic:09","status":"MISSING"}]}}
    a=IntelligenceOrchestrator(tmp_path/"producer")
    a.collector=Mock()
    def finalize(orch):
        return orch.finalize_user_answer({},"Lịch sử Mỹ Sơn", "HISTORY",[],[subject],payload,
                  retain_feedback=True)["cognitive_control"]["research_feedback"]
    first=finalize(a)
    assert first["state"]=="HELD_FOR_REVIEW" and first["retained_count"]==1
    b=IntelligenceOrchestrator(tmp_path/"consumer")
    assert finalize(b)["retained_count"]==1
    tasks=list(MemoryBrain(tmp_path/"restart").data["tasks"].values())
    assert len(tasks)==1 and tasks[0]["_shared_task_revision"]==1
    assert tasks[0]["status"]=="WAIT_APPROVED_EXECUTOR"
    assert tasks[0]["review_only"] and tasks[0]["execution_authorized"] is False
    assert tasks[0]["source_read_authorized"] is False and tasks[0]["publication_authorized"] is False
    result=a.execute_research_cycle({"research":{"tasks":tasks}},max_tasks=1)
    assert result["skipped_held_tasks"]==1 and result["executed_tasks"]==0
    a.collector.collect.assert_not_called()
    assert ledger.snapshot()==()
    monkeypatch.setenv("HDVIA_AUTOMATION_STOP","1")
    assert finalize(b)["state"]=="HOLD_ISOLATED_FEEDBACK_REQUIRED"
    _execution_receipt(record_property,processes=("07","10","21","24"),
                       handoff=("evaluation","research"),task_id=tasks[0]["task_id"],
                       checkpoint_revision=tasks[0]["_shared_task_revision"],state=first["state"],
                       executed_tasks=result["executed_tasks"],
                       execution_authorized=tasks[0]["execution_authorized"])


def test_shared_independent_research_workers_do_not_serialize_unrelated_tasks(postgres_dsn,tmp_path,monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    from intelligence_orchestrator import IntelligenceOrchestrator
    from research_brain import task_identity
    from memory_brain import MemoryBrain

    monkeypatch.setenv("VERCEL_ENV","qa")
    monkeypatch.setenv("HDVIA_TASK_CHECKPOINT_BACKEND","postgres")
    monkeypatch.setenv("HDVIA_KNOWLEDGE_LEDGER_BACKEND","postgres")
    monkeypatch.setenv("HDVIA_QA_KNOWLEDGE_DATABASE_URL",postgres_dsn)
    monkeypatch.setenv("HDVIA_AUTOMATION_STOP","0")
    ledger=PostgresKnowledgeLedger(postgres_dsn)
    with ledger._connect() as conn:
        epoch=conn.execute("SELECT epoch FROM hdvia_knowledge.ledger_version WHERE singleton").fetchone()[0]
    ledger.initialize_empty_foundation(expected_epoch=epoch)
    barrier=Barrier(2,timeout=5)
    class Collector:
        def collect(self,task,limit):
            barrier.wait()
            return {"sources":[],"observations":[]}
    workers=[IntelligenceOrchestrator(tmp_path/f"worker-{i}") for i in range(2)]
    tasks=[{"entity_id":f"qa:independent:{i}","entity":f"Fixture {i}",
            "question":"Fixture?", "domain":"HISTORY","publication_policy":"REVIEW_REQUIRED"}
           for i in range(2)]
    for worker,task in zip(workers,tasks):
        task["task_id"]=task_identity(task)
        worker.memory.remember_task(task)
        worker.collector=Collector()
    def run(i):
        return workers[i].execute_research_cycle({"research":{"tasks":[tasks[i]]}},
                  max_tasks=1,source_limit=1,generate_followups=False)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(run,range(2)))
    assert all(r["executed_tasks"]==1 and r["promoted_claims"]==0 for r in results)
    assert set(MemoryBrain(tmp_path/"restart").data["tasks"])=={t["task_id"] for t in tasks}
    assert ledger.snapshot()==()


@pytest.mark.parametrize("disposition",["normal","zero","stopped","partial",
    "crash_after_prepare","crash_partial_after_prepare","crash_tampered_prepare",
    "crash_changed_completion","stopped_full","rollover"])
def test_clean_branch_coordinated_candidate_batch(postgres_dsn,tmp_path,monkeypatch,disposition):
    from intelligence_orchestrator import IntelligenceOrchestrator
    from research_brain import task_identity
    from qa.clean_foundation_research import run_batch, inspect_batch, CYCLE_KEY, recovery_review, reconcile_unstarted_batch, observe_current_batch, RECEIPT_KEY
    import subprocess
    from psycopg.conninfo import conninfo_to_dict
    # This lane is restricted to the disposable loopback CI fixture.
    if conninfo_to_dict(postgres_dsn).get("host")!="127.0.0.1":
        pytest.skip("Clean-branch coordinator requires disposable loopback fixture")
    for k,v in {"GITHUB_REF":"refs/heads/1.0","GITHUB_ACTIONS":"true",
                "GITHUB_EVENT_NAME":"push","GITHUB_REPOSITORY":"thanhhaitk01/hdvia",
                "VERCEL_ENV":"qa","HDVIA_AUTOMATION_STOP":"0",
                "HDVIA_TASK_CHECKPOINT_BACKEND":"postgres","HDVIA_KNOWLEDGE_LEDGER_BACKEND":"postgres",
                "HDVIA_QA_KNOWLEDGE_DATABASE_URL":postgres_dsn}.items():
        monkeypatch.setenv(k,v)
    monkeypatch.setenv("GITHUB_SHA",subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip())
    ledger=PostgresKnowledgeLedger(postgres_dsn)
    with ledger._connect() as conn:
        epoch=conn.execute("SELECT epoch FROM hdvia_knowledge.ledger_version WHERE singleton").fetchone()[0]
    ledger.initialize_empty_foundation(expected_epoch=epoch)
    monkeypatch.setenv("HDVIA_CLEAN_QA_EPOCH",str(epoch))
    a=IntelligenceOrchestrator(tmp_path/"a")
    b=IntelligenceOrchestrator(tmp_path/"b")
    with monkeypatch.context() as mp:
        mp.setenv("HDVIA_CLEAN_QA_EPOCH",str(uuid4()))
        with pytest.raises(RuntimeError,match="Clean candidate epoch mismatch"):
            run_batch(b)
    assert inspect_batch(a)["state"]=="NO_BATCH_RECEIPT"
    assert run_batch(b)["state"]=="IDLE_NO_ELIGIBLE_TASK"
    base={"entity_id":"qa:fixture","entity":"Fixture","domain":"HISTORY","parent_task_id":"qa:parent",
          "status":"QUEUED","publication_policy":"REVIEW_REQUIRED",
          "publication_authorized":False,"curator_approved_for_publication":False}
    def task(question,**changes):
        row={**base,"question":question,**changes}
        return {**row,"task_id":task_identity(row)}
    allowed=task("Fixture approved?",execution_authorized=True,source_read_authorized=True)
    held=task("Fixture held?",execution_authorized=False,source_read_authorized=False)
    unspecified=task("Fixture unspecified?")
    a.memory.remember_tasks([allowed,held,unspecified])
    calls=[]
    def collect(task,limit):
        calls.append(task["task_id"])
        return {"sources":[],"observations":[]}
    b.collector.collect=collect
    with a.memory._shared.catalog_execution_guard(CYCLE_KEY) as acquired:
        assert acquired
        assert run_batch(b)["state"]=="HOLD_BUSY"
    assert calls==[]
    if disposition=="stopped_full":
        # Stop arrives after the last actual completion, before batch close.
        # Recovery is now safe but must not repeat the provider or grant work.
        from qa.clean_foundation_research import reconcile_partial_batch
        execute=b.execute_research_cycle
        def stop_after_last_completion(*args,**kwargs):
            result=execute(*args,**kwargs)
            monkeypatch.setenv("HDVIA_AUTOMATION_STOP","1")
            return result
        with monkeypatch.context() as mp:
            mp.setattr(b,"execute_research_cycle",stop_after_last_completion)
            out=run_batch(b)
        assert out["state"]=="HOLD_STOPPED_BATCH"
        before=inspect_batch(a)
        assert before["confirmed_completions"]==1 and calls==[allowed["task_id"]]
        assert run_batch(a)["state"]=="HOLD_STOPPED"
        restarted=IntelligenceOrchestrator(tmp_path/"stopped-full-restart")
        restarted.collector.collect=lambda *a,**kw:pytest.fail("Recovery repeated provider work")
        assert reconcile_partial_batch(restarted,expected_revision=before["revision"])["state"]=="RECONCILED_STOPPED_FULL_BATCH"
        after=inspect_batch(a)
        assert after["state"]=="BATCH_RECEIPTS_RECONCILED_REVIEW_REQUIRED"
        assert after["confirmed_completions"]==1 and after["revision"]==before["revision"]+1
        assert reconcile_partial_batch(a,expected_revision=before["revision"])["state"]=="HOLD_RECOVERY_REVISION_MISMATCH"
        assert run_batch(restarted)["state"]=="HOLD_STOPPED"
        assert calls==[allowed["task_id"]] and ledger.snapshot()==()
        return
    if disposition=="rollover":
        # Complete a candidate and then dispatch a different approved task.
        # An independent reviewer must still discover the first review after
        # the current receipt has advanced, without calling either provider.
        from qa.clean_foundation_monitor import inspect_archived_batch, list_archived_reviews, archived_review_key
        def synthetic(row,limit):
            calls.append(row["task_id"])
            return {"sources":[],"observations":[{"source":"wikipedia",
                "source_url":"https://example.invalid/rollover-fixture", "locator":"QA only",
                "confidence":.9,"value":"Synthetic rollover observation",
                "question":row["question"],"entity_id":row["entity_id"],"domain":row["domain"]}]}
        b.collector.collect=synthetic
        first=run_batch(b)
        assert first["executed_tasks"]==1 and first["result"]["evidence_records_written"]==1
        rev=first["receipt_revision"]
        assert list_archived_reviews(ledger,os.environ["GITHUB_SHA"])["revisions"]==[]
        second=task("Fixture different approved?",execution_authorized=True,source_read_authorized=True)
        a.memory.remember_task(second)
        assert run_batch(b)["executed_tasks"]==1
        assert calls==[allowed["task_id"],second["task_id"]]
        assert inspect_batch(a)["revision"]>rev
        from psycopg import connect,sql
        from psycopg.conninfo import make_conninfo
        monitor_user="hdvia_qa_monitor_"+uuid4().hex
        role=sql.Identifier(monitor_user)
        password=uuid4().hex+uuid4().hex
        with connect(postgres_dsn,autocommit=True) as admin:
            admin.execute(sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(role,sql.Literal(password)))
            try:
                admin.execute(sql.SQL("GRANT USAGE ON SCHEMA hdvia_knowledge TO {}").format(role))
                admin.execute(sql.SQL("GRANT SELECT ON hdvia_knowledge.ledger_version, hdvia_knowledge.task_checkpoint_revision TO {}").format(role))
                monitor=PostgresKnowledgeLedger(make_conninfo(postgres_dsn,user=monitor_user,password=password))
                args={"require_limited_role":True,"expected_login":monitor_user,"expected_epoch":epoch}
                sha=os.environ["GITHUB_SHA"]
                queued=list_archived_reviews(monitor,sha,**args)
                assert queued["revisions"]==[rev]
                archived=inspect_archived_batch(monitor,sha,receipt_revision=rev,**args)
                assert archived["state"]=="ARCHIVED_EDITORIAL_REVIEW_REQUIRED"
                assert archived["confirmed_completions"]==1 and archived["revision"]==rev
                assert archived["review_inputs"][0]["task_id"]==allowed["task_id"]
                assert len(archived["review_inputs"][0]["evidence_ids"])==1
                assert archived["publication_authorized"] is False
                assert archived["runtime_accepted"] is False
                assert list_archived_reviews(monitor,sha,after_revision=rev,**args)["revisions"]==[]
                restarted=IntelligenceOrchestrator(tmp_path/"rollover-restart")
                assert inspect_archived_batch(monitor,sha,receipt_revision=rev,**args)==archived
                assert run_batch(restarted)["state"]=="IDLE_NO_ELIGIBLE_TASK"
                from qa.clean_foundation_research import retain_monitor_feedback,retest_unpublished_candidate,review_retained_retest
                feedback=retain_monitor_feedback(restarted,monitor_dsn=monitor._dsn,receipt_revision=rev)
                assert feedback["state"]=="REVIEW_PLAN_RETAINED" and feedback["plan"]["process_id"]=="27"
                assert feedback["receipt_revision"]==rev and feedback["observation"]==archived
                assert retain_monitor_feedback(restarted,monitor_dsn=monitor._dsn,receipt_revision=rev)==feedback
                retest=retest_unpublished_candidate(restarted,feedback_key=feedback["feedback_key"],
                            task_id=allowed["task_id"],receipt_revision=rev)
                assert retest["state"]=="CANDIDATE_NEGATIVE_CONTROL_PASSED" and retest["actual_answer_retested"]
                assert review_retained_retest(restarted,retest_key=retest["retest_key"])["state"]=="HOLD_STALE_RETEST"
                reviewed=review_retained_retest(restarted,retest_key=retest["retest_key"],receipt_revision=rev)
                assert reviewed["state"]=="RETEST_REVIEW_REQUIRED" and reviewed["process_id"]=="27"
                assert reviewed["quality_gaps_closed"]==0 and not reviewed["release_authorized"]
                from qa import clean_foundation_research as review_worker
                review_archived_queue=review_worker.review_archived_queue
                # A busy archive and an interrupted retest must leave the same
                # revision pending for the next bounded pass after restart.
                for stage,state in (("retain_monitor_feedback","HOLD_BUSY"),
                                    ("retest_unpublished_candidate","HOLD_RETEST_INPUT_CHANGED"),
                                    ("review_retained_retest","HOLD_STALE_RETEST")):
                    with monkeypatch.context() as interrupted:
                        interrupted.setattr(review_worker,stage,lambda *a,**kw:{"state":state})
                        blocked=review_archived_queue(restarted,monitor_dsn=monitor._dsn,limit=1)
                        assert blocked["state"]=="HOLD_ARCHIVED_REVIEW_INCOMPLETE"
                        assert blocked["next_cursor"]==0 and blocked["has_more"]
                        assert blocked["rows"]==[] and blocked["provider_calls"]==0
                        assert blocked["blocked_review"]["receipt_revision"]==rev
                        assert blocked["blocked_review"]["state"]==state
                scan=review_archived_queue(restarted,monitor_dsn=monitor._dsn,limit=1)
                assert scan["state"]=="ARCHIVED_REVIEW_PASS_RETAINED" and scan["next_cursor"]==rev
                assert scan["quality_gaps_closed"]==0 and scan["provider_calls"]==0
                assert scan["rows"][0]["items"][0]["state"]=="RETEST_REVIEW_REQUIRED"
                assert scan["rows"][0]["feedback_key"]==feedback["feedback_key"]
                assert review_archived_queue(restarted,monitor_dsn=monitor._dsn,after_revision=rev)["rows"]==[]
                monkeypatch.setenv("HDVIA_AUTOMATION_STOP","1")
                assert review_archived_queue(restarted,monitor_dsn=monitor._dsn)["state"]=="HOLD_STOPPED"
                monkeypatch.setenv("HDVIA_AUTOMATION_STOP","0")
                archive_key=archived_review_key(rev)
                old=a.memory._shared.current(archive_key)
                assert old["revision"]==1
                assert a.memory._shared.append(archive_key,{**old["payload"],"tampered":True},expected_revision=1)=="COMMITTED"
                assert inspect_archived_batch(monitor,sha,receipt_revision=rev,**args)["state"]=="HOLD_INVALID_ARCHIVED_REVIEW"
                assert review_retained_retest(restarted,retest_key=retest["retest_key"],receipt_revision=rev)["state"]=="HOLD_STALE_RETEST"
                assert ledger.snapshot()==() and len(calls)==2
            finally:
                admin.execute(sql.SQL("DROP OWNED BY {}").format(role))
                admin.execute(sql.SQL("DROP ROLE {}").format(role))
        return
    if disposition.startswith("crash_"):
        # A real research outcome is durable, but the batch closing write
        # is interrupted. Recovery must never call the provider again.
        partial=disposition=="crash_partial_after_prepare"
        if partial:
            second=task("Fixture second approved?",execution_authorized=True,source_read_authorized=True)
            a.memory.remember_task(second)
        execute=b.execute_research_cycle
        shared=b.memory._shared
        append=shared.append
        def interrupt_close(key,payload,*,expected_revision):
            if key==RECEIPT_KEY and payload.get("state")=="REVIEW_REQUIRED":
                raise RuntimeError("Fixture closing write interrupted")
            return append(key,payload,expected_revision=expected_revision)
        def execute_selected(payload,**kwargs):
            if partial:
                return execute({"research":{"tasks":payload["research"]["tasks"][:1]}},
                               **{**kwargs,"max_tasks":1})
            return execute(payload,**kwargs)
        with monkeypatch.context() as mp:
            mp.setattr(shared,"append",interrupt_close)
            mp.setattr(b,"execute_research_cycle",execute_selected)
            with pytest.raises(RuntimeError,match="Fixture closing write interrupted"):
                run_batch(b)
        assert len(calls)==1 and ledger.snapshot()==()
        start=inspect_batch(a)
        assert start["state"]=="HOLD_INTERRUPTED_BATCH_REVIEW"
        recovery=recovery_review(a)
        assert recovery["process_id"]=="28"
        assert recovery["next_action"]=="RESTORE_EXACT_PREPARED_CLOSE_WHILE_STOPPED"
        assert recovery["execution_authorized"] is False
        from qa.clean_foundation_research import recover_prepared_batch, reconcile_partial_batch
        from qa.clean_foundation_monitor import prepared_close_key, inspect_prepared_close
        prepared_key=prepared_close_key(start["revision"])
        prepared=a.memory._shared.current(prepared_key)
        assert prepared["revision"]==1
        assert inspect_prepared_close(ledger,os.environ["GITHUB_SHA"],
                                      start_revision=start["revision"])["confirmed_completions"]==1
        restarted=IntelligenceOrchestrator(tmp_path/"restart-after-close-failure")
        restarted.collector.collect=lambda *a,**kw:pytest.fail("Recovery repeated provider work")
        assert recover_prepared_batch(restarted,expected_revision=start["revision"])["state"]=="HOLD_STOP_REQUIRED"
        monkeypatch.setenv("HDVIA_AUTOMATION_STOP","1")
        assert recover_prepared_batch(restarted,expected_revision=start["revision"]+1)["state"]=="HOLD_RECOVERY_REVISION_MISMATCH"
        with a.memory._shared.catalog_execution_guard(CYCLE_KEY) as acquired:
            assert acquired
            assert recover_prepared_batch(restarted,expected_revision=start["revision"])["state"]=="HOLD_BUSY"
        if disposition=="crash_changed_completion":
            cid=prepared["payload"]["close"]["completions"][0]["completion_id"]
            key="completion:"+cid
            previous=a.memory._shared.current(key)
            assert a.memory._shared.append(key,{**previous["payload"],"changed_fixture":True},
                            expected_revision=previous["revision"])=="COMMITTED"
            assert recover_prepared_batch(restarted,expected_revision=start["revision"])["state"]=="HOLD_COMPLETION_REVISION_NOT_ADVANCED"
            assert inspect_batch(a)==start and len(calls)==1 and ledger.snapshot()==()
            return
        if disposition=="crash_tampered_prepare":
            assert a.memory._shared.append(prepared_key,{**prepared["payload"],"tampered":True},
                        expected_revision=1)=="COMMITTED"
            assert recover_prepared_batch(restarted,expected_revision=start["revision"])["state"]=="HOLD_INVALID_PREPARED_CLOSE"
            assert inspect_batch(a)==start
            assert calls and len(calls)==1 and ledger.snapshot()==()
            return
        restored=recover_prepared_batch(restarted,expected_revision=start["revision"])
        assert restored["state"]=="RESTORED_PREPARED_BATCH"
        assert restored["confirmed_completions"]==1 and restored["provider_calls"]==0
        assert restored["execution_authorized"] is False
        after=inspect_batch(a)
        assert after["revision"]==start["revision"]+1
        assert recover_prepared_batch(restarted,expected_revision=start["revision"])["state"]=="HOLD_RECOVERY_REVISION_MISMATCH"
        if partial:
            assert after["state"]=="HOLD_PARTIAL_BATCH"
            assert reconcile_partial_batch(restarted,expected_revision=after["revision"])["state"]=="RECONCILED_PARTIAL_BATCH"
        else:
            assert after["state"]=="BATCH_RECEIPTS_RECONCILED_REVIEW_REQUIRED"
        assert recovery_review(a)["process_id"]=="27"
        assert run_batch(restarted)["state"]=="HOLD_STOPPED"
        assert len(calls)==1 and ledger.snapshot()==()
        return
    if disposition=="partial":
        from qa.clean_foundation_research import reconcile_partial_batch
        second=task("Fixture second approved?",execution_authorized=True,source_read_authorized=True)
        a.memory.remember_task(second)
        execute=b.execute_research_cycle
        def partial(payload,**kwargs):
            # Exercise one actual selected task, not a fabricated completion.
            return execute({"research":{"tasks":payload["research"]["tasks"][:1]}},
                           **{**kwargs,"max_tasks":1})
        with monkeypatch.context() as mp:
            mp.setattr(b,"execute_research_cycle",partial)
            out=run_batch(b)
        assert out["state"]=="HOLD_PARTIAL_BATCH"
        assert out["executed_tasks"]==1 and len(calls)==1
        first=inspect_batch(a)
        assert first["confirmed_completions"]==1
        assert run_batch(a)["state"]=="HOLD_PARTIAL_BATCH"
        assert reconcile_partial_batch(a,expected_revision=first["revision"])["state"]=="HOLD_STOP_REQUIRED"
        monkeypatch.setenv("HDVIA_AUTOMATION_STOP","1")
        assert reconcile_partial_batch(a,expected_revision=first["revision"]+1)["state"]=="HOLD_RECOVERY_REVISION_MISMATCH"
        assert reconcile_unstarted_batch(a,expected_revision=first["revision"])["state"]=="HOLD_RECOVERY_REVISION_MISMATCH"
        assert reconcile_partial_batch(a,expected_revision=first["revision"])["state"]=="RECONCILED_PARTIAL_BATCH"
        assert inspect_batch(a)["confirmed_completions"]==1
        assert recovery_review(a)["process_id"]=="27"
        assert run_batch(b)["state"]=="HOLD_STOPPED"
        monkeypatch.setenv("HDVIA_AUTOMATION_STOP","0")
        assert run_batch(b)["state"]=="CANDIDATE_BATCH_REVIEW_REQUIRED"
        assert len(calls)==2 and set(calls)=={allowed["task_id"],second["task_id"]}
        from qa.clean_foundation_monitor import inspect_archived_batch
        archived=inspect_archived_batch(ledger,os.environ["GITHUB_SHA"],receipt_revision=first["revision"]+1)
        assert archived["state"]=="ARCHIVED_EDITORIAL_REVIEW_REQUIRED" and archived["confirmed_completions"]==1
        assert ledger.snapshot()==()
        return
    if disposition!="normal":
        # Simulate the existing bounded executor declining work after
        # selection. No source read and no attempt were made.
        monkeypatch.setattr(b,"execute_research_cycle",lambda *a,**kw:{
            "collected":[],"executed_tasks":0,"promoted_claims":0,
            "verified_claims":0,"stopped":disposition=="stopped"})
        expected="HOLD_STOPPED_BATCH" if disposition=="stopped" else "HOLD_NO_EXECUTION"
        assert run_batch(b)["state"]==expected
        assert observe_current_batch()["state"]==expected
        assert recovery_review(a)["process_id"]=="28"
        monkeypatch.setenv("HDVIA_AUTOMATION_STOP","0")
        assert run_batch(a)["state"]==expected
        revision=inspect_batch(a)["revision"]
        assert reconcile_unstarted_batch(a,expected_revision=revision)["state"]=="HOLD_STOP_REQUIRED"
        monkeypatch.setenv("HDVIA_AUTOMATION_STOP","1")
        assert reconcile_unstarted_batch(a,expected_revision=revision+1)["state"]=="HOLD_RECOVERY_REVISION_MISMATCH"
        assert reconcile_unstarted_batch(a,expected_revision=revision)["state"]=="RECONCILED_UNSTARTED_BATCH"
        recovered=observe_current_batch()
        assert recovered["revision"]==revision+1
        assert recovered["state"]=="BATCH_RECEIPTS_RECONCILED_REVIEW_REQUIRED"
        assert recovered["confirmed_completions"]==0
        assert recovery_review(a)["process_id"]=="27"
        assert run_batch(a)["state"]=="HOLD_STOPPED"
        assert calls==[] and ledger.snapshot()==()
        # Neither recovery nor the monitor may change task grants.
        stored=a.memory._shared.current(a.memory._task_key(allowed["task_id"]))
        assert stored["payload"]["execution_authorized"] is True
        assert stored["payload"]["publication_authorized"] is False
        return
    out=run_batch(b)
    assert out["state"]=="CANDIDATE_BATCH_REVIEW_REQUIRED"
    assert out["executed_tasks"]==1 and calls==[allowed["task_id"]]
    assert not out["publication_authorized"] and ledger.snapshot()==()
    execution=out["result"]
    evaluation=execution["collected"][0]["evaluation"]
    assert a.learning_memory.get_shared(allowed,evaluation) is not None
    children=execution["next_tasks"]
    assert children and execution["durably_queued_followups"]==len(children)
    restarted=IntelligenceOrchestrator(tmp_path/"restart-learning")
    for child in children:
        retained=restarted.memory.data["tasks"][child["task_id"]]
        assert retained["parent_task_id"]==allowed["task_id"]
        assert retained["review_only"] is True
        assert retained["publication_policy"]=="REVIEW_REQUIRED"
        assert all(retained[k] is False for k in ("execution_authorized",
                   "source_read_authorized","publication_authorized","curator_approved_for_publication"))
    observation=inspect_batch(a)
    assert observation["state"]=="BATCH_RECEIPTS_RECONCILED_REVIEW_REQUIRED"
    assert observation["confirmed_completions"]==1 and observation["revision"]==2
    assert observe_current_batch()==observation
    assert not observation["independent_monitor_verified"]
    # Separate effective read-only role on the disposable database. This
    # proves least-privilege receipt access, not a separate deployed monitor.
    from psycopg import connect,sql
    from contextlib import contextmanager
    from qa.clean_foundation_monitor import inspect_snapshot,monitor_permissions
    role=sql.Identifier("hdvia_qa_monitor_"+uuid4().hex)
    sha=os.environ["GITHUB_SHA"]
    assert inspect_snapshot(ledger,sha,require_limited_role=True)["state"]=="HOLD_MONITOR_PRIVILEGES"
    with connect(postgres_dsn,autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE ROLE {} NOLOGIN").format(role))
        try:
            admin.execute(sql.SQL("GRANT USAGE ON SCHEMA hdvia_knowledge TO {}").format(role))
            admin.execute(sql.SQL("GRANT SELECT ON hdvia_knowledge.ledger_version, hdvia_knowledge.task_checkpoint_revision TO {}").format(role))
            class ReadRole:
                _timeouts=staticmethod(ledger._timeouts)
                @contextmanager
                def _connect(self):
                    with connect(postgres_dsn) as conn:
                        # Set the effective role before the observer's first
                        # transaction; commit only this session setting.
                        conn.execute(sql.SQL("SET ROLE {}").format(role))
                        conn.commit()
                        yield conn
            assert inspect_snapshot(ReadRole(),sha,require_limited_role=True)==observation
            admin.execute(sql.SQL("GRANT EXECUTE ON FUNCTION hdvia_knowledge.append_task_checkpoint(text,integer,jsonb) TO {}").format(role))
            assert inspect_snapshot(ReadRole(),sha,require_limited_role=True)["state"]=="HOLD_MONITOR_PRIVILEGES"
        finally:
            admin.execute(sql.SQL("DROP OWNED BY {}").format(role))
            admin.execute(sql.SQL("DROP ROLE {}").format(role))
    assert run_batch(b)["state"]=="IDLE_NO_ELIGIBLE_TASK"
    monkeypatch.setenv("HDVIA_AUTOMATION_STOP","1")
    assert run_batch(b)["state"]=="HOLD_STOPPED"
    assert calls==[allowed["task_id"]]
    monkeypatch.setenv("HDVIA_AUTOMATION_STOP","0")
    pending=task("Fixture interruption?",execution_authorized=True,source_read_authorized=True)
    a.memory.remember_task(pending)
    def interrupted(*args,**kwargs):
        raise RuntimeError("Fixture interruption")
    monkeypatch.setattr(b,"execute_research_cycle",interrupted)
    with pytest.raises(RuntimeError,match="Fixture interruption"):
        run_batch(b)
    assert inspect_batch(a)["state"]=="HOLD_INTERRUPTED_BATCH_REVIEW"
    assert run_batch(a)["state"]=="HOLD_INTERRUPTED_BATCH_REVIEW"
    assert calls==[allowed["task_id"]]
    plan=recovery_review(a)
    assert plan["process_id"]=="28" and not plan["execution_authorized"]
    revision=inspect_batch(a)["revision"]
    assert reconcile_unstarted_batch(a,expected_revision=revision)["state"]=="HOLD_STOP_REQUIRED"
    monkeypatch.setenv("HDVIA_AUTOMATION_STOP","1")
    assert reconcile_unstarted_batch(a,expected_revision=revision+1)["state"]=="HOLD_RECOVERY_REVISION_MISMATCH"
    assert reconcile_unstarted_batch(a,expected_revision=revision)["state"]=="RECONCILED_UNSTARTED_BATCH"
    assert recovery_review(a)["process_id"]=="27"
    assert run_batch(a)["state"]=="HOLD_STOPPED"
    assert ledger.snapshot()==() and calls==[allowed["task_id"]]
    # A new interrupted run with an actual durable attempt is never cleared
    # by the no-new-attempt reconciliation.
    monkeypatch.setenv("HDVIA_AUTOMATION_STOP","0")
    def attempted_then_interrupted(*args,**kwargs):
        assert b.completion_ledger.begin_shared_attempt(pending,enforce_cooldown=True)
        raise RuntimeError("Fixture attempt interrupted")
    monkeypatch.setattr(b,"execute_research_cycle",attempted_then_interrupted)
    with pytest.raises(RuntimeError,match="Fixture attempt interrupted"):
        run_batch(b)
    monkeypatch.setenv("HDVIA_AUTOMATION_STOP","1")
    revision=inspect_batch(a)["revision"]
    assert reconcile_unstarted_batch(a,expected_revision=revision)["state"]=="HOLD_TASK_OR_ATTEMPT_CHANGED"
    assert recovery_review(a)["process_id"]=="28"
    assert ledger.snapshot()==() and calls==[allowed["task_id"]]
    # A falsely closed interrupted batch cannot hide an observed attempt.
    shared=a.memory._shared
    previous=shared.current(RECEIPT_KEY)
    assert shared.append(RECEIPT_KEY,{**previous["payload"],"state":"REVIEW_REQUIRED",
                                     "completions":[]},expected_revision=revision)=="COMMITTED"
    assert observe_current_batch()["state"]=="HOLD_UNRECONCILED_ATTEMPT"
    monkeypatch.setenv("HDVIA_AUTOMATION_STOP","0")
    assert run_batch(a)["state"]=="HOLD_UNRECONCILED_ATTEMPT"
    assert calls==[allowed["task_id"]]


def test_native_tick_cross_slot_guard_on_disposable_postgres(postgres_dsn):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    from persistent_db import PersistentConnection
    from vercel_automation_tick import run_tick, run_watch_refresh
    from vercel_process_routing import read_receipts
    from psycopg.pq import TransactionStatus

    class CheckedClose(PersistentConnection):
        def close(self):
            status=self.raw.info.transaction_status
            super().close()
            assert status==TransactionStatus.IDLE

    def guarded_db():
        return CheckedClose(postgres_dsn,backend="postgres")

    def db():
        return PersistentConnection(postgres_dsn,backend="postgres")
    conn=db()
    try:
        # Exercise the actual operator migration, including its constraints.
        migration=Path(__file__).resolve().parents[1]/"migrations/004_native_vercel_automation.sql"
        conn.execute(migration.read_text(encoding="utf8"))
        conn.commit()
    finally:
        conn.close()
    entered,release=Event(),Event()
    calls=[]
    def refresh(limit):
        calls.append(limit)
        entered.set()
        if not release.wait(8):
            raise RuntimeError("Fixture wait expired")
        return {"ok":True,"count":1,"failed":0}
    with ThreadPoolExecutor(max_workers=1) as pool:
        future=pool.submit(run_tick,db,refresh,clock=lambda:600)
        try:
            assert entered.wait(5)
            busy=run_tick(db,lambda _:pytest.fail("Busy tick called provider"),clock=lambda:900)
            assert busy["status"]=="HOLD_TICK_BUSY"
            manual=run_watch_refresh(db,lambda:pytest.fail("Busy manual refresh called provider"),enabled=lambda:True)
            assert manual["status"]=="HOLD_TICK_BUSY"
            assert read_receipts(db,clock=lambda:600)["state"]=="HOLD_TICK_RECONCILIATION"
        finally:
            release.set()
        assert future.result(timeout=5)["status"]=="WEATHER_COMPLETED"
    assert run_tick(db,lambda _:pytest.fail("Duplicate tick called provider"),clock=lambda:600)["status"]=="ALREADY_CLAIMED"
    assert run_tick(db,lambda _:{"ok":True,"count":0,"failed":0},clock=lambda:900)["status"]=="WEATHER_COMPLETED"
    assert read_receipts(db,clock=lambda:900)["state"]=="RECEIPT_PRESENT"
    def manual_refresh():
        assert run_tick(db,lambda _:pytest.fail("Native tick overlapped manual refresh"),clock=lambda:1200)["status"]=="HOLD_TICK_BUSY"
        return {"ok":True,"count":0,"failed":0}
    assert run_watch_refresh(guarded_db,manual_refresh,enabled=lambda:True)["ok"]
    def failed_refresh():
        raise RuntimeError("Injected refresh failure")
    with pytest.raises(RuntimeError,match="Injected refresh failure"):
        run_watch_refresh(guarded_db,failed_refresh,enabled=lambda:True)
    assert run_watch_refresh(guarded_db,lambda:{"ok":True},enabled=lambda:True)["ok"]
    assert read_receipts(db,clock=lambda:900)["latest"]["slot"]==3
    assert calls==[3]


def test_native_tick_actual_weather_refresh_and_receipt(postgres_dsn,monkeypatch):
    """Exercise actual refresh, durable slot, limit, stop, and receipt observer."""
    from datetime import datetime,timedelta
    from zoneinfo import ZoneInfo
    import app as hd
    from persistent_db import PersistentConnection
    from vercel_automation_tick import run_tick
    from vercel_process_routing import read_receipts
    def db():
        return PersistentConnection(postgres_dsn,backend="postgres")
    c=db()
    try:
        migration=Path(__file__).resolve().parents[1]/"migrations/004_native_vercel_automation.sql"
        c.execute(migration.read_text(encoding="utf8"))
        c.execute("""CREATE TABLE weather_watch_points (
            id INTEGER PRIMARY KEY AUTOINCREMENT,name TEXT NOT NULL,
            lat REAL NOT NULL,lon REAL NOT NULL,latest_weather_json TEXT NOT NULL DEFAULT '[]',
            last_checked_at TEXT,active INTEGER NOT NULL DEFAULT 1,
            updated_at TEXT NOT NULL)""")
        for i in range(4):
            c.execute("INSERT INTO weather_watch_points(name,lat,lon,updated_at) VALUES(?,?,?,?)",
                      (f"QA point {i}",1.0,1.0,"fixture"))
        c.commit()
    finally:
        c.close()
    monkeypatch.setattr(hd,"db",db)
    monkeypatch.setattr(hd,"known_person_name",lambda name:False)
    today=datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).date()
    forecast=[{"date":(today+timedelta(days=i)).isoformat(),"code":1,
               "tmin":20,"tmax":25,"rain":10,"wind":2} for i in range(7)]
    calls=[]
    def provider(place):
        calls.append(place["name"])
        return forecast
    monkeypatch.setattr(hd.engine,"weather_provider",provider)
    def refresh(limit):
        return hd._refresh_weather_watch(limit,enabled=lambda:True)
    assert run_tick(db,refresh,clock=lambda:600)["status"]=="WEATHER_COMPLETED"
    assert len(calls)==3
    assert run_tick(db,refresh,clock=lambda:600)["status"]=="ALREADY_CLAIMED"
    assert len(calls)==3
    assert read_receipts(db,clock=lambda:600)["latest"]["weather_count"]==3
    c=db()
    try:
        rows=c.execute("SELECT latest_weather_json FROM weather_watch_points ORDER BY id").fetchall()
        assert [len(json.loads(row["latest_weather_json"])) for row in rows]==[7,7,7,0]
    finally:
        c.close()
    # A stop after the provider call must leave that point untouched.
    active=True
    def stop_provider(place):
        nonlocal active
        calls.append(place["name"])
        active=False
        return forecast
    monkeypatch.setattr(hd.engine,"weather_provider",stop_provider)
    stopped=run_tick(db,lambda limit:hd._refresh_weather_watch(limit,enabled=lambda:active),
                     clock=lambda:900,enabled=lambda:active)
    assert stopped["status"]=="HOLD_RECONCILE"
    assert read_receipts(db,clock=lambda:900)["state"]=="HOLD_TICK_RECONCILIATION"
    assert len(calls)==4
    c=db()
    try:
        row=c.execute("SELECT latest_weather_json,last_checked_at FROM weather_watch_points WHERE id=4").fetchone()
        assert row["latest_weather_json"]=="[]" and row["last_checked_at"] is None
    finally:
        c.close()
    # Stop cleared by the caller; resume in a new slot, never the held slot.
    active=True
    monkeypatch.setattr(hd.engine,"weather_provider",provider)
    assert run_tick(db,refresh,clock=lambda:900)["status"]=="HOLD_RECONCILE"
    assert len(calls)==4
    assert run_tick(db,refresh,clock=lambda:1200)["weather_count"]==1
    assert len(calls)==5
    assert read_receipts(db,clock=lambda:1200)["state"]=="RECEIPT_PRESENT"


def test_phase1_research_weather_parallel_stop_and_resume(postgres_dsn,tmp_path,monkeypatch,record_property):
    """Real two-lane integration: both providers in flight, one stop, two durable receipts."""
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    from datetime import datetime,timedelta
    from zoneinfo import ZoneInfo
    from psycopg.conninfo import conninfo_to_dict
    from intelligence_orchestrator import IntelligenceOrchestrator
    from research_brain import task_identity
    from research_task_admission import research_stopped
    from qa.clean_foundation_research import run_batch,inspect_batch,reconcile_partial_batch
    from vercel_automation_tick import run_tick
    from vercel_process_routing import read_receipts
    from persistent_db import PersistentConnection
    import base64
    import subprocess
    import time
    import app as hd
    if conninfo_to_dict(postgres_dsn).get("host")!="127.0.0.1":
        pytest.skip("Clean combined lanes require disposable loopback CI")
    for k,v in {"GITHUB_REF":"refs/heads/1.0","GITHUB_ACTIONS":"true",
                "GITHUB_EVENT_NAME":"push","GITHUB_REPOSITORY":"thanhhaitk01/hdvia",
                "GITHUB_SHA":subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),
                "VERCEL_ENV":"qa","HDVIA_AUTOMATION_STOP":"0",
                "HDVIA_TASK_CHECKPOINT_BACKEND":"postgres","HDVIA_KNOWLEDGE_LEDGER_BACKEND":"postgres",
                "HDVIA_QA_KNOWLEDGE_DATABASE_URL":postgres_dsn}.items():
        monkeypatch.setenv(k,v)
    for k in ("VERCEL","DATABASE_URL","POSTGRES_URL","NEON_DATABASE_URL","NEON_POSTGRES_URL",
              "NEON_DATABASE_URL_UNPOOLED","POSTGRES_PRISMA_URL","SUPABASE_DB_URL","HDVIA_PREVIEW_DATABASE_URL"):
        monkeypatch.delenv(k,raising=False)
    ledger=PostgresKnowledgeLedger(postgres_dsn)
    with ledger._connect() as conn:
        epoch=conn.execute("SELECT epoch FROM hdvia_knowledge.ledger_version WHERE singleton").fetchone()[0]
    ledger.initialize_empty_foundation(expected_epoch=epoch)
    monkeypatch.setenv("HDVIA_CLEAN_QA_EPOCH",str(epoch))
    def db():
        return PersistentConnection(postgres_dsn,backend="postgres")
    c=db()
    try:
        c.execute((Path(__file__).resolve().parents[1]/"migrations/004_native_vercel_automation.sql").read_text())
        c.execute("""CREATE TABLE weather_watch_points (
            id INTEGER PRIMARY KEY AUTOINCREMENT,name TEXT NOT NULL,lat REAL NOT NULL,lon REAL NOT NULL,
            latest_weather_json TEXT NOT NULL DEFAULT '[]',last_checked_at TEXT,active INTEGER NOT NULL DEFAULT 1,
            updated_at TEXT NOT NULL)""")
        c.execute("INSERT INTO weather_watch_points(name,lat,lon,updated_at) VALUES(?,?,?,?)",("Synthetic point",1.,1.,"fixture"))
        c.commit()
    finally:
        c.close()
    monkeypatch.setattr(hd,"db",db)
    monkeypatch.setattr(hd,"known_person_name",lambda name:False)
    today=datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).date()
    forecast=[{"date":(today+timedelta(days=i)).isoformat(),"code":1,"tmin":20,"tmax":25,"rain":10,"wind":2} for i in range(7)]
    producer=IntelligenceOrchestrator(tmp_path/"producer")
    worker=IntelligenceOrchestrator(tmp_path/"research")
    restarted=IntelligenceOrchestrator(tmp_path/"restart")
    task={"entity_id":"qa:parallel","entity":"Synthetic subject","domain":"HISTORY",
          "question":"Synthetic historical fixture?","parent_task_id":"qa:parent","status":"QUEUED",
          "publication_policy":"REVIEW_REQUIRED","publication_authorized":False,
          "curator_approved_for_publication":False,"execution_authorized":True,"source_read_authorized":True}
    task["task_id"]=task_identity(task)
    producer.memory.remember_task(task)
    source_started,weather_started,release=Event(),Event(),Event()
    source_calls=[]; weather_calls=[]
    def source(row,limit):
        source_calls.append(row["task_id"])
        source_started.set()
        assert release.wait(8)
        return {"sources":[],"observations":[]}
    def weather(place):
        weather_calls.append(place["name"])
        weather_started.set()
        assert release.wait(8)
        return forecast
    worker.collector.collect=source
    restarted.collector.collect=lambda *a,**kw:pytest.fail("Duplicate provider execution")
    monkeypatch.setattr(hd.engine,"weather_provider",weather)
    # The disposable monitor owns the signing key. The research worker
    # receives a run-bound signature and public key through its normal gate.
    private_key=tmp_path/"monitor.pem"
    subprocess.run(["openssl","genpkey","-algorithm","ED25519","-out",private_key],check=True)
    monkeypatch.setenv("HDVIA_QA_MONITOR_PUBLIC_KEY",subprocess.check_output(
        ["openssl","pkey","-in",private_key,"-pubout"],text=True))
    monkeypatch.setenv("GITHUB_RUN_ID","101")
    monkeypatch.setenv("GITHUB_RUN_ATTEMPT","1")
    def signed_monitor(*, issued_at, stopped=False):
        packet={"target_sha":os.environ["GITHUB_SHA"],"run_id":"101","run_attempt":"1",
                "issued_at":issued_at,"stopped":stopped,"signals":[],
                "security_state":{"revision":0,"latched_components":[]}}
        raw=json.dumps(packet)
        receipt=tmp_path/"monitor-receipt.json"
        receipt.write_text(raw,encoding="utf-8")
        signature=subprocess.check_output(
            ["openssl","pkeyutl","-sign","-inkey",private_key,"-rawin","-in",receipt])
        monkeypatch.setenv("HDVIA_QA_MONITOR_RECEIPT",raw)
        monkeypatch.setenv("HDVIA_QA_MONITOR_SIGNATURE",base64.b64encode(signature).decode("ascii"))

    for age, stopped in ((301, False), (0, True)):
        signed_monitor(issued_at=int(time.time())-age,stopped=stopped)
        assert run_batch(worker,require_monitor=True)["state"]=="HOLD_INDEPENDENT_MONITOR"
    assert inspect_batch(worker)["revision"]==0
    assert source_calls==[]
    signed_monitor(issued_at=int(time.time()))
    select = worker.retained_followup_batch
    def select_then_hold(**kwargs):
        selected=select(**kwargs)
        assert selected
        signed_monitor(issued_at=int(time.time()),stopped=True)
        return selected
    with monkeypatch.context() as selection:
        selection.setattr(worker,"retained_followup_batch",select_then_hold)
        assert run_batch(worker,require_monitor=True)["state"]=="HOLD_INDEPENDENT_MONITOR"
        assert inspect_batch(worker)["revision"]==0 and source_calls==[]
    signed_monitor(issued_at=int(time.time()))
    weather_permitted=Event()
    weather_permitted.set()
    enabled=lambda:not research_stopped() and weather_permitted.is_set()
    refresh=lambda limit:hd._refresh_weather_watch(limit,enabled=enabled)
    with ThreadPoolExecutor(max_workers=2) as pool:
        r=pool.submit(run_batch,worker,require_monitor=True)
        w=pool.submit(run_tick,db,refresh,clock=lambda:600,enabled=enabled)
        try:
            assert source_started.wait(8) and weather_started.wait(8),"Both independent lanes must overlap"
            assert run_batch(restarted,require_monitor=True)["state"]=="HOLD_BUSY"
            assert run_tick(db,refresh,clock=lambda:900,enabled=enabled)["status"]=="HOLD_TICK_BUSY"
            signed_monitor(issued_at=int(time.time()),stopped=True)
            weather_permitted.clear()
        finally:
            release.set()
        research=r.result(timeout=12)
        weather_result=w.result(timeout=12)
    assert research["state"]=="HOLD_STOPPED_BATCH" and research["executed_tasks"]==1
    assert weather_result["status"]=="HOLD_RECONCILE"
    assert source_calls==[task["task_id"]] and weather_calls==["Synthetic point"]
    assert read_receipts(db,clock=lambda:600)["state"]=="HOLD_TICK_RECONCILIATION"
    restored=inspect_batch(restarted)
    assert restored["confirmed_completions"]==1
    assert run_batch(restarted,require_monitor=True)["state"]=="HOLD_INDEPENDENT_MONITOR"
    monkeypatch.setenv("HDVIA_AUTOMATION_STOP","1")
    assert reconcile_partial_batch(restarted,expected_revision=restored["revision"])["state"]=="RECONCILED_STOPPED_FULL_BATCH"
    c=db()
    try:
        assert c.execute("SELECT latest_weather_json FROM weather_watch_points").fetchone()[0]=="[]"
    finally:
        c.close()
    assert run_batch(restarted,require_monitor=True)["state"]=="HOLD_STOPPED"
    assert run_tick(db,refresh,clock=lambda:900,enabled=enabled)["status"]=="HOLD_DISABLED"
    monkeypatch.setenv("HDVIA_AUTOMATION_STOP","0")
    signed_monitor(issued_at=int(time.time()))
    weather_permitted.set()
    assert run_batch(restarted,require_monitor=True)["state"]=="IDLE_NO_ELIGIBLE_TASK"
    assert run_tick(db,refresh,clock=lambda:600,enabled=enabled)["status"]=="HOLD_RECONCILE"
    assert run_tick(db,refresh,clock=lambda:900,enabled=enabled)["status"]=="WEATHER_COMPLETED"
    assert source_calls==[task["task_id"]] and len(weather_calls)==2
    assert ledger.snapshot()==()
    tick=read_receipts(db,clock=lambda:900)
    assert tick["state"]=="RECEIPT_PRESENT"
    _execution_receipt(record_property,processes=("09","18","20","21","23","24","26","28"),
                       sha=os.environ["GITHUB_SHA"],task_id=task["task_id"],batch_revision=restored["revision"],
                       research_state=research["state"],weather_hold=weather_result["status"],
                       weather_final=tick["latest"],source_calls=len(source_calls),
                       monitor_provenance="DISPOSABLE_TEST_SIGNER")


def test_clean_candidate_worker_real_limited_login(postgres_dsn,tmp_path,monkeypatch):
    """Actual orchestrator under a disposable LOGIN, not an owner or mocked store."""
    from psycopg import connect,sql
    from psycopg.conninfo import conninfo_to_dict,make_conninfo
    from intelligence_orchestrator import IntelligenceOrchestrator
    from research_brain import task_identity
    from qa.clean_foundation_research import run_batch,inspect_batch,RECEIPT_KEY,retain_monitor_feedback,retest_unpublished_candidate
    from qa.preview_unified_preflight import require_worker_permissions
    import subprocess
    cfg=conninfo_to_dict(postgres_dsn)
    if cfg.get("host")!="127.0.0.1":
        pytest.skip("Clean candidate worker requires disposable loopback fixture")
    for k,v in {"GITHUB_REF":"refs/heads/1.0","GITHUB_ACTIONS":"true",
                "GITHUB_EVENT_NAME":"push","GITHUB_REPOSITORY":"thanhhaitk01/hdvia",
                "GITHUB_SHA":subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),
                "VERCEL_ENV":"qa","HDVIA_AUTOMATION_STOP":"0",
                "HDVIA_TASK_CHECKPOINT_BACKEND":"postgres","HDVIA_KNOWLEDGE_LEDGER_BACKEND":"postgres",
                "HDVIA_QA_KNOWLEDGE_DATABASE_URL":postgres_dsn}.items():
        monkeypatch.setenv(k,v)
    owner=PostgresKnowledgeLedger(postgres_dsn)
    with owner._connect() as conn:
        epoch=conn.execute("SELECT epoch FROM hdvia_knowledge.ledger_version WHERE singleton").fetchone()[0]
    owner.initialize_empty_foundation(expected_epoch=epoch)
    monkeypatch.setenv("HDVIA_CLEAN_QA_EPOCH",str(epoch))
    producer=IntelligenceOrchestrator(tmp_path/"producer")
    task={"entity_id":"qa:limited-worker","entity":"QA Fixture","domain":"HISTORY",
          "question":"Fixture candidate?","parent_task_id":"qa:parent","status":"QUEUED",
          "publication_policy":"REVIEW_REQUIRED","publication_authorized":False,
          "curator_approved_for_publication":False,"execution_authorized":True,
          "source_read_authorized":True}
    task["task_id"]=task_identity(task)
    producer.memory.remember_task(task)
    user="hdvia_qa_worker_"+uuid4().hex
    role=sql.Identifier(user)
    password=uuid4().hex+uuid4().hex
    worker_dsn=make_conninfo(postgres_dsn,user=user,password=password)
    with connect(postgres_dsn,autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(role,sql.Literal(password)))
        try:
            admin.execute(sql.SQL("GRANT USAGE ON SCHEMA hdvia_knowledge TO {}").format(role))
            admin.execute(sql.SQL("GRANT SELECT ON hdvia_knowledge.current_claim, hdvia_knowledge.claim_revision, hdvia_knowledge.ledger_version, hdvia_knowledge.task_checkpoint_revision TO {}").format(role))
            admin.execute(sql.SQL("GRANT EXECUTE ON FUNCTION hdvia_knowledge.append_task_checkpoint(text,integer,jsonb) TO {}").format(role))
            monkeypatch.setenv("HDVIA_QA_KNOWLEDGE_DATABASE_URL",worker_dsn)
            restricted=PostgresKnowledgeLedger(worker_dsn)
            assert require_worker_permissions(restricted, expected_role=user)["worker_permissions_pass"]
            with pytest.raises(RuntimeError, match="worker identity mismatch"):
                require_worker_permissions(restricted, expected_role=user + "_other")
            worker=IntelligenceOrchestrator(tmp_path/"worker")
            calls=[]
            def collect(row,limit):
                calls.append(row["task_id"])
                return {"sources":[],"observations":[{
                    "source":"wikipedia","source_url":"https://example.invalid/fixture",
                    "locator":"Fixture section","confidence":.9,"value":"Synthetic QA observation",
                    "question":row["question"],"entity_id":row["entity_id"],
                    "domain":row["domain"]}]}
            worker.collector.collect=collect
            # Excess privilege blocks actual dispatch before any new receipt.
            admin.execute(sql.SQL("GRANT EXECUTE ON FUNCTION hdvia_knowledge.append_revision(text,integer,jsonb) TO {}").format(role))
            with pytest.raises(RuntimeError,match="Clean candidate worker privilege mismatch"):
                run_batch(worker)
            assert calls==[] and producer.memory._shared.current(RECEIPT_KEY) is None
            admin.execute(sql.SQL("REVOKE EXECUTE ON FUNCTION hdvia_knowledge.append_revision(text,integer,jsonb) FROM {}").format(role))
            assert require_worker_permissions(restricted)["worker_permissions_pass"]
            outcome=run_batch(worker)
            assert outcome["state"]=="CANDIDATE_BATCH_REVIEW_REQUIRED"
            assert outcome["executed_tasks"]==1 and calls==[task["task_id"]]
            assert outcome["result"]["evidence_records_written"]==1
            assert outcome["result"]["promoted_claims"]==0 and owner.snapshot()==()
            assert inspect_batch(worker)["confirmed_completions"]==1
            # Use a real separate LOGIN, not SET ROLE under the owner.
            monitor_user="hdvia_qa_monitor_"+uuid4().hex
            monitor_role=sql.Identifier(monitor_user)
            monitor_password=uuid4().hex+uuid4().hex
            monitor_dsn=make_conninfo(postgres_dsn,user=monitor_user,password=monitor_password)
            admin.execute(sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(
                monitor_role,sql.Literal(monitor_password)))
            try:
                admin.execute(sql.SQL("GRANT USAGE ON SCHEMA hdvia_knowledge TO {}").format(monitor_role))
                admin.execute(sql.SQL("GRANT SELECT ON hdvia_knowledge.ledger_version, hdvia_knowledge.task_checkpoint_revision TO {}").format(monitor_role))
                feedback=retain_monitor_feedback(worker,monitor_dsn=monitor_dsn)
                assert feedback["state"]=="REVIEW_PLAN_RETAINED"
                assert feedback["plan"]["process_id"]=="27"
                assert feedback["plan"]["next_action"]=="REVIEW_EXACT_CANDIDATE_OUTCOMES"
                assert feedback["receipt_revision"]==2
                batch=producer.memory._shared.current(RECEIPT_KEY)["payload"]
                inputs=batch["review_inputs"]
                assert len(inputs)==1 and inputs[0]["task_id"]==task["task_id"]
                assert inputs[0]["evidence_ids"]==outcome["result"]["collected"][0]["evidence_ledger"]["evidence_ids"]
                assert len(inputs[0]["evidence_ids"])==1
                assert inputs[0]["quality_state"] in {"WAITING_CURATOR","EVIDENCE_INCOMPLETE"}
                assert not feedback["execution_authorized"] and not feedback["independent_monitor_verified"]
                assert retain_monitor_feedback(worker,monitor_dsn=monitor_dsn)==feedback
                retained=producer.memory._shared.current(feedback["feedback_key"])
                assert retained["revision"]==1 and retained["payload"]["plan"]==feedback["plan"]
                retest=retest_unpublished_candidate(worker,feedback_key=feedback["feedback_key"],task_id=task["task_id"])
                assert retest["state"]=="CANDIDATE_NEGATIVE_CONTROL_PASSED"
                assert retest["actual_answer_retested"] and retest["public_ledger_unchanged"]
                assert not retest["exact_candidate_visible"] and not retest["quality_gap_closed"]
                # Process 27 retains the actual retest diagnostic through a
                # new worker instance; no raw answer or publication grant.
                restart=IntelligenceOrchestrator(tmp_path/"restart-retest")
                saved=restart.memory._shared.current(retest["retest_key"])
                assert saved["revision"]==1
                assert saved["payload"]["feedback_key"]==feedback["feedback_key"]
                assert saved["payload"]["receipt_revision"]==feedback["receipt_revision"]
                assert saved["payload"]["diagnostic"]["answer_sha256"]==retest["answer_sha256"]
                assert saved["payload"]["diagnostic"]["execution_authorized"] is False
                assert saved["payload"]["diagnostic"]["quality_gap_closed"] is False
                assert "answer" not in saved["payload"]["diagnostic"]
                from qa.clean_foundation_research import review_retained_retest
                review=review_retained_retest(restart,retest_key=retest["retest_key"])
                assert review["process_id"]=="27"
                assert review["state"]=="RETEST_REVIEW_REQUIRED"
                assert review["release_authorized"] is False and review["quality_gaps_closed"]==0
                assert owner.snapshot()==() and calls==[task["task_id"]]
                assert retest_unpublished_candidate(worker,feedback_key=feedback["feedback_key"],
                       task_id="qa:wrong-task")["state"]=="HOLD_EXACT_TASK_REVIEW_MISSING"
                with pytest.raises(RuntimeError,match="Distinct disposable monitor"):
                    retain_monitor_feedback(worker,monitor_dsn=worker_dsn)
                admin.execute(sql.SQL("GRANT EXECUTE ON FUNCTION hdvia_knowledge.append_task_checkpoint(text,integer,jsonb) TO {}").format(monitor_role))
                assert retain_monitor_feedback(worker,monitor_dsn=monitor_dsn)["state"]=="HOLD_MONITOR_PRIVILEGES"
                assert producer.memory._shared.current(feedback["feedback_key"])==retained
            finally:
                admin.execute(sql.SQL("DROP OWNED BY {}").format(monitor_role))
                admin.execute(sql.SQL("DROP ROLE {}").format(monitor_role))
            assert run_batch(worker)["state"]=="IDLE_NO_ELIGIBLE_TASK"
            assert calls==[task["task_id"]]
            # The database itself forbids publication, not just application policy.
            with pytest.raises(LedgerUnavailable):
                restricted.append(reviewed_claim(knowledge_id="qa:forbidden-publication"),expected_revision=0)
            assert owner.snapshot()==()
            # A retained candidate evidence revision changing after handoff
            # must prevent further dispatch rather than count as a quality pass.
            eid=inputs[0]["evidence_ids"][0]
            store=producer.memory._shared
            original=store.current("evidence:"+eid)
            assert store.append("evidence:"+eid,{**original["payload"],
                          "publication_status":"CHANGED_FIXTURE"},
                          expected_revision=original["revision"])=="COMMITTED"
            assert inspect_batch(worker)["state"]=="HOLD_CANDIDATE_EVIDENCE_CHANGED"
            assert review_retained_retest(worker,retest_key=retest["retest_key"])["state"]=="HOLD_STALE_RETEST"
            assert run_batch(worker)["state"]=="HOLD_CANDIDATE_EVIDENCE_CHANGED"
            # A completion with unchanged IDs but an additional revision
            # is not the exact completion committed by the selected batch.
            completion_key="completion:"+inputs[0]["completion_id"]
            prior=store.current(completion_key)
            assert store.append(completion_key,{**prior["payload"],"qa_changed":True},
                         expected_revision=prior["revision"])=="COMMITTED"
            assert inspect_batch(worker)["state"]=="HOLD_COMPLETION_REVISION_NOT_ADVANCED"
            assert run_batch(worker)["state"]=="HOLD_COMPLETION_REVISION_NOT_ADVANCED"
            assert calls==[task["task_id"]] and owner.snapshot()==()
        finally:
            admin.execute(sql.SQL("DROP OWNED BY {}").format(role))
            admin.execute(sql.SQL("DROP ROLE {}").format(role))


def test_clean_guide_scenarios_on_initialized_empty_shared_ledger(postgres_dsn,monkeypatch,tmp_path):
    """Same 12 prompts, actual clean shared authority, zero acquired facts."""
    import subprocess
    from qa.frozen_answer_scope import clean_snapshot_retest
    from qa.guide_scenario_review import run_scenarios
    from task_checkpoint_store import configured_task_checkpoints
    from conversation_engine import ConversationIntelligenceEngine
    from selfqa_feedback_loop import offline
    sha=subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip()
    for key,value in {"VERCEL_ENV":"qa","GITHUB_ACTIONS":"true",
        "GITHUB_REPOSITORY":"thanhhaitk01/hdvia","GITHUB_EVENT_NAME":"push",
        "GITHUB_REF":"refs/heads/1.0","GITHUB_SHA":sha,
        "HDVIA_KNOWLEDGE_LEDGER_BACKEND":"postgres","HDVIA_TASK_CHECKPOINT_BACKEND":"postgres",
        "HDVIA_QA_KNOWLEDGE_DATABASE_URL":postgres_dsn,"HDVIA_PUBLISHED_COGNITION":"1",
        "HDVIA_AUTOMATION_STOP":"0","HDVIA_PRODUCTION_LEDGER_READ":"0",
        "HDVIA_BETA3_COGNITION_PREVIEW":"0","HDVIA_PREVIEW_TYPED_SEED":"0",
        "HDVIA_AI_AUTO_ENRICH":"0","HDVIA_AUTO_ENTITY_RESOLVE":"0",
        "HDVIA_AUTO_KNOWLEDGE_ENRICH":"0"}.items():
        monkeypatch.setenv(key,value)
    for key in ("VERCEL","DATABASE_URL","POSTGRES_URL","NEON_DATABASE_URL","NEON_POSTGRES_URL"):
        monkeypatch.delenv(key,raising=False)
    ledger=PostgresKnowledgeLedger(postgres_dsn)
    with ledger._connect() as conn:
        epoch=conn.execute("SELECT epoch FROM hdvia_knowledge.ledger_version WHERE singleton").fetchone()[0]
    ledger.initialize_empty_foundation(expected_epoch=epoch)
    assert ledger.snapshot()==()
    with offline():
        engine=ConversationIntelligenceEngine()
    empty_answers={}
    def observe(row,consumer,*,lookup):
        return run_scenarios(consumer,sha,observe_answer=lambda ident,answer: empty_answers.__setitem__(ident,answer))
    report=clean_snapshot_retest({},engine,ledger=ledger,store=configured_task_checkpoints(),
                                expected_epoch=epoch,retest=observe)
    report["knowledge_authority"]="INITIALIZED_EMPTY_DISPOSABLE_POSTGRES"
    print("HDVIA_GUIDE_SCENARIO_RECEIPT "+json.dumps(report,ensure_ascii=False,sort_keys=True))
    assert report.get("state")!="HOLD_LEDGER_CHANGED_DURING_RETEST"
    assert report["cases_evaluated"]==12 and ledger.snapshot()==()
    assert not any(r["state"]=="EXECUTION_ERROR" for r in report["rows"])
    assert not any(r.get("knowledge_input_state")=="LEDGER_UNAVAILABLE" for r in report["rows"])
    narration=[r for r in report["rows"] if r["competency"]=="narration"]
    assert all(r["typed_action"]=="GUIDE_SCRIPT" and r["data_status"]=="UNKNOWN" for r in narration)
    assert narration[0]["answer_sha256"]!=narration[1]["answer_sha256"]
    assert "OUTPUT_LANGUAGE_NOT_VERIFIED" in narration[1]["guide_delivery_gaps"]
    assert all(r["state"]=="STRUCTURAL_GAP" for r in narration)
    cases={r["case_id"]:r for r in report["rows"]}
    assert cases["E01"]["requested_year"]=="1900"
    assert cases["E01"]["typed_action"]=="LOOKUP" and cases["E01"]["missing_scope_count"]==1
    assert "place_context_missing" not in cases["O01"]["failure_codes"]
    assert cases["S01"]["actual_intent"]=="CURRENT_STATUS"
    assert {row["field"] for row in cases["S01"]["operational_scope"]["fields"]}=={"price","opening_hours"}
    assert cases["S01"]["state"]=="STRUCTURAL_GAP"
    assert not report["independent_evaluation_verified"] and not report["data_acquisition_authorized"]


    # The second phase measures actual knowledge use, not a live research
    # cycle. Every assertion below is a disposable fixture, never a fact
    # about the real destination. Use the real ledger and event fan-out;
    # do not mock retrieval, selection confirmation or answer composition.
    from knowledge_recognition import recognize
    from knowledge_event_bus import KnowledgeEventBus
    from knowledge_sync_engine import KnowledgeSyncEngine
    def identity(name):
        recognized=recognize(name)
        matches=[e for e in recognized["entities"] if e["is_geographic"]]
        assert len(matches)==1 and not recognized.get("ambiguities")
        return matches[0]["entity_id"],matches[0]["name"]
    myson=identity("Mỹ Sơn")
    hoian=identity("Hội An")
    hue=identity("Huế")
    specs=(
        ("ms_history",myson,"HISTORY","topic:09",1900),
        ("ms_other_year",myson,"HISTORY","topic:09",1910),
        ("ms_culture",myson,"CULTURE","topic:18",None),
        ("ha_history",hoian,"HISTORY","topic:09",None),
        ("ha_culture",hoian,"CULTURE","topic:18",None),
        ("ha_arch",hoian,"ARCHITECTURE","topic:27",None),
        ("hue_arch",hue,"ARCHITECTURE","topic:27",None),
        ("ha_food",hoian,"FOOD","topic:26",None),
        ("ha_origin",hoian,"FOOD","topic:26/origin",None),
    )
    values={}
    bus=KnowledgeEventBus(tmp_path/"scenario-fixtures")
    sync=KnowledgeSyncEngine(tmp_path/"scenario-consumer")
    for key,(eid,name),domain,topic,year in specs:
        # Unique markers allow exact inclusion and exclusion checks even
        # when the source text is very short. Distinct slots prevent the
        # two deliberately different event years being treated as a conflict.
        value=f"Dữ kiện QA giả lập [{key}], không phải thông tin thực tế."
        values[key]=value
        url=f"https://example.invalid/qa/{key}"
        claim=reviewed_claim(knowledge_id="qa:scenario:"+key,entity_id=eid,entity=name,
             topic_id=topic,domain=domain,question=f"QA {key}",value=value,
             claim_slot=key,event_year=year,sources=[url],
             provenance=[{"source":"Synthetic fixture","url":url,"locator":"QA only"}])
        assert ledger.append(claim,expected_revision=0)=="COMMITTED"
        bus.publish("KNOWLEDGE_VERIFIED",ledger.current(claim["knowledge_id"]))
    assert sync.sync()["processed"]==len(specs)
    assert len(ledger.snapshot())==len(specs)
    # A new response to every fixed prompt, using the same consumer and
    # actual snapshot guard. No synthetic text in the emitted receipt.
    captured={}
    def capture(ident,answer):
        captured[ident]=answer
    def populated(row,consumer,*,lookup):
        return run_scenarios(consumer,sha,observe_answer=capture)
    learned=clean_snapshot_retest({},engine,ledger=ledger,store=configured_task_checkpoints(),
                                 expected_epoch=epoch,retest=populated)
    assert learned.get("state")!="HOLD_LEDGER_CHANGED_DURING_RETEST"
    assert learned["suite_sha256"]==report["suite_sha256"]
    assert not any(r["state"]=="EXECUTION_ERROR" for r in learned["rows"])
    def selected_keys(answer):
        return {kid.removeprefix("qa:scenario:") for e in answer.get("knowledge_evidence",[])
                for kid in e.get("claim_ids",[]) if kid.startswith("qa:scenario:")}
    expected={
        "I01":{"ms_history","ms_other_year","ha_culture"},
        "R01":{"ha_arch","hue_arch"},
        "E01":{"ms_history"},
        "S02":{"ha_food","ha_origin"},
    }
    for case,keys in expected.items():
        answer=captured[case]
        assert selected_keys(answer)==keys,(case,selected_keys(answer))
        assert all(values[k] in answer["answer"] for k in keys),case
        assert all(values[k] not in answer["answer"] for k in values.keys()-keys),case
    guide=captured["G01"]
    assert selected_keys(guide)=={"ms_history","ms_other_year","ms_culture"}
    delivery=guide["cognition"]["guide_quality"]
    assert delivery["mode"]=="ON_COACH" and delivery["audience"]=="STUDENTS"
    assert delivery["spoken_facets"]==2 and delivery["fact_count"]==3
    assert delivery["duration_fit"] is not True and not delivery["accepted"]
    from guide_structure import guide_delivery_review
    guide_audit=guide_delivery_review("Thuyết minh trên xe về lịch sử và văn hóa Mỹ Sơn 5 phút cho học sinh",["script"],guide)
    assert "DURATION_NOT_CONFIRMED" in guide_audit["gaps"]
    assert "RENDER_EVIDENCE_MISMATCH" not in guide_audit["gaps"]
    assert "RENDER_PARAGRAPH_MISMATCH" not in guide_audit["gaps"]
    # Background history alone must never be represented as a supported cause.
    causal=captured["R02"]
    assert causal["cognition"]["complete"] is False
    assert causal["answer_scope_gaps"] and causal["cognition"]["causal_scope_unresolved"]
    assert captured["G02"]["cognition"]["guide_quality"]["output_language_state"]=="HOLD_TRANSLATION_REVIEW"
    from qa.guide_fixture_benchmark import evaluate_answers
    independent_empty=evaluate_answers(empty_answers,values,phase="empty")
    independent_learned=evaluate_answers(captured,values,phase="reviewed")
    assert independent_empty["controls_pass"]==12,independent_empty
    assert independent_learned["controls_pass"]==12,independent_learned
    assert independent_empty["synthetic_requests_fulfilled"]==0
    assert independent_learned["synthetic_requests_fulfilled"]==4
    # Negative control: the benchmark fails wrong-subject substitution or a
    # hidden translation limitation even when engine metadata is unchanged.
    wrong={**captured,"E01":{**captured["E01"],"answer":captured["E01"]["answer"]+values["ha_arch"]}}
    assert evaluate_answers(wrong,values,phase="reviewed")["controls_pass"]==11
    wrong={**captured,"G02":{**captured["G02"],"answer":captured["G02"]["answer"].split("\n",1)[1]}}
    assert evaluate_answers(wrong,values,phase="reviewed")["controls_pass"]==11
    # Withdraw the exact year fixture and re-run the same warmed consumer.
    assert ledger.append({"knowledge_id":"qa:scenario:ms_history","status":"REVOKED"},
                         expected_revision=1)=="COMMITTED"
    captured.clear()
    withdrawn=clean_snapshot_retest({},engine,ledger=ledger,store=configured_task_checkpoints(),
                                   expected_epoch=epoch,retest=populated)
    assert withdrawn.get("state")!="HOLD_LEDGER_CHANGED_DURING_RETEST"
    assert not any(r["state"]=="EXECUTION_ERROR" for r in withdrawn["rows"])
    assert not selected_keys(captured["E01"])
    assert captured["E01"]["data_status"]=="UNKNOWN"
    assert captured["E01"]["cognition"]["requested_year"]=="1900"
    assert values["ms_history"] not in captured["E01"]["answer"]
    assert values["ms_other_year"] not in captured["E01"]["answer"]
    assert selected_keys(captured["I01"])=={"ms_other_year","ha_culture"}
    independent_withdrawn=evaluate_answers(captured,values,phase="withdrawn")
    assert independent_withdrawn["controls_pass"]==12,independent_withdrawn
    assert independent_withdrawn["synthetic_requests_fulfilled"]==3
    for result in (independent_empty,independent_learned,independent_withdrawn):
        print("HDVIA_GUIDE_FIXTURE_BENCHMARK "+json.dumps(result,sort_keys=True))
    learned["knowledge_authority"]="DISPOSABLE_SYNTHETIC_REVIEWED_FIXTURES"
    withdrawn["knowledge_authority"]="DISPOSABLE_SYNTHETIC_WITHDRAWAL"
    for phase in (learned,withdrawn):
        print("HDVIA_GUIDE_SCENARIO_RECEIPT "+json.dumps(phase,ensure_ascii=False,sort_keys=True))
        assert phase["independent_quality_score"] is None and not phase["release_authorized"]


    # Test evidence-backed reasoning separately: a reviewed annotation is
    # not interchangeable with general historical background.
    explanation_query="Vì sao Mỹ Sơn có giá trị lịch sử?"
    def add_explanation(key,value):
        url="https://example.invalid/qa/"+key
        claim=reviewed_claim(knowledge_id="qa:scenario:"+key,entity_id=myson[0],entity=myson[1],
            topic_id="topic:09",domain="HISTORY",question="Synthetic explanation",
            value=value,claim_slot=key,sources=[url],
            provenance=[{"source":"Synthetic fixture","url":url,"locator":"QA only"}],
            explanation_annotations=[{"aspect":"CAUSE","target_key":"qa_historical_value",
                "request_keys":["vi sao co gia tri lich su"],
                "review_status":"ANNOTATED_EXISTING_REVIEWED_CLAIM","excerpt":value}])
        assert ledger.append(claim,expected_revision=0)=="COMMITTED"
        bus.publish("KNOWLEDGE_VERIFIED",ledger.current(claim["knowledge_id"]))
        assert sync.sync()["processed"]==1
    def explanation_retest(row,consumer,*,lookup):
        return consumer.answer(explanation_query,allow_inline_research=False)
    def explain():
        return clean_snapshot_retest({},engine,ledger=ledger,store=configured_task_checkpoints(),
                                     expected_epoch=epoch,retest=explanation_retest)
    value="Căn cứ giải thích QA giả lập A, không phải dữ kiện lịch sử thực tế."
    add_explanation("cause_a",value)
    explanation=explain()
    assert explanation["cognition"]["action"]=="EXPLAIN"
    assert value in explanation["answer"] and selected_keys(explanation)=={"cause_a"}
    assert explanation["knowledge_evidence"][0]["claim_revisions"]==[
        {"knowledge_id":"qa:scenario:cause_a","revision":1}]
    assert not explanation["cognition"]["complete"]
    add_explanation("cause_b","Căn cứ giải thích QA giả lập B, không phải dữ kiện lịch sử thực tế.")
    conflict=explain()
    assert conflict["cognition"]["action"]=="EXPLAIN" and conflict["data_status"]=="CONFLICT"
    assert not conflict["knowledge_evidence"] and value not in conflict["answer"]
    for key in ("cause_a","cause_b"):
        assert ledger.append({"knowledge_id":"qa:scenario:"+key,"status":"REVOKED"},
                             expected_revision=1)=="COMMITTED"
    after=explain()
    assert value not in after["answer"] and not selected_keys(after)&{"cause_a","cause_b"}
    assert after["data_status"]!="VERIFIED" and not after["cognition"]["complete"]


    # Positive delivery control: explicitly concise Vietnamese draft, no
    # prescribed duration or translation. A full spoken guide without a
    # duration now has a five-minute target; this small fixture cannot fill
    # it and must still report the duration gap.
    guide_full_query="Thuyết minh tại điểm Mỹ Sơn về lịch sử và văn hóa"
    guide_query=guide_full_query+" ngắn gọn"
    interpretive_value="Ý nghĩa QA giả lập về di sản, không phải nhận định thực tế."
    url="https://example.invalid/qa/guide_significance"
    claim=reviewed_claim(knowledge_id="qa:scenario:guide_significance",entity_id=myson[0],
        entity=myson[1],topic_id="topic:09",domain="HISTORY",question="Synthetic guide significance",
        value=interpretive_value,claim_slot="guide_significance",sources=[url],
        provenance=[{"source":"Synthetic fixture","url":url,"locator":"QA only"}],
        explanation_annotations=[{"aspect":"SIGNIFICANCE","target_key":"qa_historical_value",
            "request_keys":["phan tich gia tri lich su"],
            "review_status":"ANNOTATED_EXISTING_REVIEWED_CLAIM","excerpt":interpretive_value}])
    assert ledger.append(claim,expected_revision=0)=="COMMITTED"
    bus.publish("KNOWLEDGE_VERIFIED",ledger.current(claim["knowledge_id"]))
    assert sync.sync()["processed"]==1

    def guide_snapshot(query=guide_query):
        def retest_guide(row,consumer,*,lookup):
            return consumer.answer(query,allow_inline_research=False)
        return clean_snapshot_retest({},engine,ledger=ledger,store=configured_task_checkpoints(),
                                     expected_epoch=epoch,retest=retest_guide)

    def assert_default_duration_gap(result, keys):
        report=result["cognition"]["guide_quality"]
        audit=guide_delivery_review(guide_full_query,["script"],result)
        assert selected_keys(result)==keys
        assert report["delivery_request"]["duration_state"]=="DEFAULT"
        assert report["delivery_request"]["duration_minutes"]==30
        assert report["duration_target"]["target_seconds"]==1800
        assert report["duration_target"]["state"]=="BELOW_TARGET"
        assert report["duration_target"]["missing_units"]>0 and not report["duration_fit"]
        assert audit["state"]=="DELIVERY_REVIEW_REQUIRED"
        assert audit["gaps"]==["DURATION_NOT_CONFIRMED"],audit["gaps"]
        assert not report["accepted"] and not audit["publication_authorized"]
    assert_default_duration_gap(guide_snapshot(guide_full_query),
                                {"ms_other_year","ms_culture","guide_significance"})
    result=guide_snapshot()
    report=result["cognition"]["guide_quality"]
    audit=guide_delivery_review(guide_query,["script"],result)
    assert selected_keys(result)=={"ms_other_year","ms_culture","guide_significance"}
    assert interpretive_value in result["answer"]
    assert report["spoken_facets"]==2 and report["fact_count"]==3
    assert report["rendered_interpretive_fact_count"]==1
    assert report["interpretive_cue_count"]==1
    assert report["body_editorial"]["spoken_units"]==report["spoken_units"]
    assert audit["state"]=="DRAFT_STRUCTURE_PRESENT",audit["gaps"]
    assert not audit["truth_verified"] and not report["accepted"]
    assert not audit["publication_authorized"]
    from self_qa_loop import evaluate_case
    grade=evaluate_case(guide_query,"GUIDE",result)
    assert not grade["ok"] and "guide_draft_review_required" in grade["failures"]
    assert grade["quality_feedback"]["guide_evidence_scope_traceable"] is True
    assert "EVIDENCE_AND_SCOPE_REVIEW" not in grade["quality_feedback"]["repair_routes"]
    assert ledger.append({"knowledge_id":"qa:scenario:guide_significance","status":"REVOKED"},
                         expected_revision=1)=="COMMITTED"
    withdrawn_guide=guide_snapshot()
    after_report=withdrawn_guide["cognition"]["guide_quality"]
    after_audit=guide_delivery_review(guide_query,["script"],withdrawn_guide)
    assert selected_keys(withdrawn_guide)=={"ms_other_year","ms_culture"}
    assert interpretive_value not in withdrawn_guide["answer"]
    assert after_report["rendered_interpretive_fact_count"]==0
    assert after_report["interpretive_cue_count"]==0
    assert after_report["spoken_facets"]==2 and after_report["fact_count"]==2
    assert after_audit["state"]=="DRAFT_STRUCTURE_PRESENT",after_audit["gaps"]
    assert not after_report["accepted"]
    assert_default_duration_gap(guide_snapshot(guide_full_query),{"ms_other_year","ms_culture"})
    print("HDVIA_GUIDE_DEPTH_RECEIPT "+json.dumps({
        "target_sha":sha,"scope":"DISPOSABLE_SYNTHETIC_GUIDE_POSITIVE_AND_WITHDRAWAL",
        "with_interpretive_evidence":{"state":audit["state"],"facts":report["fact_count"],
            "facets":report["spoken_facets"],"interpretive_facts":report["rendered_interpretive_fact_count"]},
        "after_withdrawal":{"state":after_audit["state"],"facts":after_report["fact_count"],
            "facets":after_report["spoken_facets"],"interpretive_facts":after_report["rendered_interpretive_fact_count"]},
        "independent_quality_score":None,"publication_authorized":False,"runtime_verified":False
    },sort_keys=True))


    # QA-only durable evolution review: use the existing append-only
    # checkpoint ledger, not production knowledge or any model provider.
    from hdvia_evolution_control import retain_quality_history
    from qa.evolution_safety import digest
    rows=[{"entity_name":"QA fixture","domain":"GUIDE","query":f"Synthetic {i}","ok":True}
          for i in range(300)]
    suite=digest(sorted(digest([r["entity_name"],r["domain"],r["query"]]) for r in rows))
    def quality_report(revision,failed):
        cases=[{**row,"ok":i not in failed} for i,row in enumerate(rows)]
        return {"target_sha":revision,"questions_evaluated":300,"quality_checks":cases,
                "passed":sum(row["ok"] for row in cases)}
    history=[quality_report("a"*40,{0,1}),quality_report("b"*40,{1,299}),
             quality_report("c"*40,{1}),quality_report("d"*40,{299})]
    with monkeypatch.context() as locked:
        locked.setenv("HDVIA_AUTOMATION_STOP","1")
        # Route one exact scoped code review into the stopped shared ledger.
        # Only digests and review status survive a restart; never source text.
        from hdvia_evolution_control import retain_scoped_patch_review
        from qa.evolution_safety import proposal_request
        import hashlib
        baseline="def f(x):\n    return x\n"
        request=proposal_request("a"*40,"evolution:"+"b"*64,"ANSWER_EXECUTION_REPAIR")
        patch={"target":"f","before_sha256":hashlib.sha256(baseline.encode()).hexdigest(),
               "replacement":"def f(x):\n    return x+1\n"}
        def retain_patch():
            return retain_scoped_patch_review(request,"conversation_engine.py",baseline,patch,
                       expected_base_sha256=hashlib.sha256(baseline.encode()).hexdigest())
        patch_first=retain_patch()
        assert patch_first["state"]=="RETAINED_FOR_REVIEW" and patch_first["checkpoint_revision"]==1
        assert retain_patch()["state"]=="ALREADY_RETAINED"
        assert not patch_first["execution_authorized"] and not patch_first["source_write_authorized"]
        payload=configured_task_checkpoints().current(patch_first["checkpoint_key"])["payload"]
        assert payload["patch_review_id"]==patch_first["patch_review_id"]
        assert "replacement" not in payload and baseline not in str(payload)
        with configured_task_checkpoints().catalog_execution_guard(patch_first["checkpoint_key"]) as acquired:
            assert acquired and retain_patch()["state"]=="HOLD_CHECKPOINT_BUSY"
        competing={**patch,"replacement":"def f(x):\n    return x-1\n"}
        def retain_competing():
            return retain_scoped_patch_review(request,"conversation_engine.py",baseline,competing,
                       expected_base_sha256=hashlib.sha256(baseline.encode()).hexdigest())
        scope_key="qa:patch-scope:"+digest([request["base_sha"],"conversation_engine.py","f"])
        with configured_task_checkpoints().catalog_execution_guard(scope_key) as acquired:
            assert acquired and retain_competing()["state"]=="HOLD_CHECKPOINT_BUSY"
        conflict=retain_competing()
        assert conflict["state"]=="HOLD_COMPETING_PATCH_REVIEW" and conflict["retained"]
        assert conflict["conflicting_review_ids"]==[patch_first["patch_review_id"]]
        assert not conflict["integration_authorized"] and not conflict["execution_authorized"]
        assert retain_competing()==conflict
        earlier=retain_patch()
        assert earlier["state"]=="HOLD_COMPETING_PATCH_REVIEW"
        assert earlier["conflicting_review_ids"]==[conflict["patch_review_id"]]
        assert configured_task_checkpoints().current(patch_first["checkpoint_key"])["payload"]==payload
        print("HDVIA_SCOPED_PATCH_LEDGER_RECEIPT "+json.dumps(patch_first,sort_keys=True))
        print("HDVIA_SCOPED_PATCH_CONFLICT_RECEIPT "+json.dumps(conflict,sort_keys=True))
        def retain(items):
            return retain_quality_history("a"*40,items,expected_suite_sha256=suite)
        assert retain(history)["state"]=="HOLD_HISTORY_SEQUENCE"
        first=retain(history[:2])
        assert first["state"]=="RETAINED_FOR_REVIEW" and first["checkpoint_revision"]==1
        assert retain(history[:2])["state"]=="ALREADY_RETAINED"
        divergent=[history[0],quality_report("b"*40,{1}),history[2]]
        assert retain(divergent)["state"]=="HOLD_HISTORY_PREFIX_MISMATCH"
        # Simulate loss of the acknowledgement AFTER the durable commit.
        # A new caller must recover the committed revision, not repeat it.
        from task_checkpoint_store import PostgresTaskCheckpoints
        from knowledge_ledger import LedgerUnavailable
        import pytest
        real_append=PostgresTaskCheckpoints.append
        def lost_ack(self,key,payload,*,expected_revision):
            state=real_append(self,key,payload,expected_revision=expected_revision)
            if key==first["checkpoint_key"]:
                assert state=="COMMITTED"
                raise LedgerUnavailable("Synthetic lost acknowledgement")
            return state
        with monkeypatch.context() as interrupted:
            interrupted.setattr(PostgresTaskCheckpoints,"append",lost_ack)
            with pytest.raises(LedgerUnavailable,match="Synthetic lost acknowledgement"):
                retain(history[:3])
        second=retain(history[:3])
        assert second["state"]=="ALREADY_RETAINED" and second["checkpoint_revision"]==2
        assert second["review_state"]=="HOLD_PRIOR_REGRESSION_REVIEW"
        assert retain(history[:2])["state"]=="HOLD_HISTORY_SEQUENCE"
        # Independent callers may not advance a busy history. Once the
        # guard is released, the same request is eligible for review.
        with configured_task_checkpoints().catalog_execution_guard(first["checkpoint_key"]) as acquired:
            assert acquired
            busy=retain(history)
            assert busy["state"]=="HOLD_CHECKPOINT_BUSY" and not busy["persisted"]
            assert configured_task_checkpoints().current(first["checkpoint_key"])["revision"]==2
        third=retain(history)
        assert third["checkpoint_revision"]==3 and third["review_state"]=="HOLD_REGRESSION"
        assert retain(history)["state"]=="ALREADY_RETAINED"
        saved=configured_task_checkpoints().current(third["checkpoint_key"])
        assert saved["revision"]==3 and saved["payload"]["history_id"]==third["history_id"]
        assert len(saved["payload"]["historical_regression_case_ids"])==1
        assert len(saved["payload"]["open_regression_case_ids"])==1
        assert "Synthetic" not in json.dumps(saved)
        assert not third["release_authorized"] and not third["execution_authorized"]
        print("HDVIA_QUALITY_HISTORY_CHECKPOINT_RECEIPT "+json.dumps({
            "checkpoint_revision":saved["revision"],"state":third["state"],
            "review_state":third["review_state"],"raw_query_retained":False,
            "lost_ack_recovered":True,"concurrent_guard_observed":True,
            "release_authorized":False,"runtime_verified":False},sort_keys=True))


def test_clean_media_answer_rejects_unlicensed_and_revoked_revision(tmp_path, monkeypatch, record_property):
    from conversation_engine import ConversationIntelligenceEngine
    import media_warehouse as media
    from selfqa_feedback_loop import offline

    original = media.build_media_record(
        entity_id="poi:dragon-bridge-da-nang", entity_name="Cầu Rồng",
        candidate={"url":"https://example.invalid/qa-bridge.jpg",
                   "source_url":"https://example.invalid/qa-file","license":"CC0","artist":"QA fixture"},
        score=95,confidence="HIGH",
        evidence={"visual_verification":{"status":"VERIFIED","score":95,"verdict":"MATCH",
                  "observed_subjects":["Cầu Rồng"],"contradictions":[]}})
    index = tmp_path/"synthetic-media.json"
    monkeypatch.setattr(media,"MEDIA_INDEX",index)
    engine = ConversationIntelligenceEngine()
    def query(row, text):
        index.write_text(json.dumps({"records":[row]}),encoding="utf-8")
        with offline():
            return engine.answer(text,allow_inline_research=False)

    question = "Ảnh đại diện Cầu Rồng Đà Nẵng"
    restricted = query({**original,"license":"All rights reserved"}, question)
    assert original["url"] not in restricted["answer"]
    assert not restricted.get("media_evidence")
    allowed = query(original, question)
    assert allowed["data_status"]=="VERIFIED"
    assert allowed["media_evidence"][0]["entity_id"]==original["entity_id"]
    assert allowed["media_evidence"][0]["url"]==original["url"]
    assert "QA fixture" in allowed["answer"]
    latest = query(original, "Ảnh đại diện mới nhất Cầu Rồng Đà Nẵng")
    assert latest["data_status"]=="PARTIAL" and latest["media_freshness_verified"] is False
    withdrawn = query({**original,"verified":False,"status":"REVOKED"}, question)
    assert original["url"] not in withdrawn["answer"] and not withdrawn.get("media_evidence")
    _execution_receipt(record_property,processes=("04","05","06","08","22"),
                       entity_id=original["entity_id"],media_id=original["media_id"],
                       allowed_state=allowed["data_status"],latest_state=latest["data_status"],
                       restricted_state=restricted["data_status"],withdrawn_state=withdrawn["data_status"])


def test_scoped_knowledge_trial_matches_current_revision_and_real_consumer(postgres_dsn, monkeypatch):
    from psycopg.types.json import Jsonb
    from knowledge_layer import load_scoped_qa_claims, knowledge_read_scope
    from knowledge_cognition import plan_query, synthesize, synthesize_scoped_qa
    from knowledge_recognition import recognize
    from selfqa_feedback_loop import offline

    monkeypatch.setenv("VERCEL_ENV", "qa")
    monkeypatch.setenv("HDVIA_KNOWLEDGE_LEDGER_BACKEND", "postgres")
    monkeypatch.setenv("HDVIA_QA_KNOWLEDGE_DATABASE_URL", postgres_dsn)
    monkeypatch.setenv("HDVIA_TASK_CHECKPOINT_BACKEND", "file")
    ledger = PostgresKnowledgeLedger(postgres_dsn)
    pair = ("dst:my-son", "topic:09")
    with pytest.raises(LedgerUnavailable):
        ledger.scoped_snapshot([pair])
    with ledger._connect() as conn:
        epoch = conn.execute("SELECT epoch FROM hdvia_knowledge.ledger_version WHERE singleton").fetchone()[0]
    ledger.initialize_empty_foundation(expected_epoch=epoch)
    version, rows = load_scoped_qa_claims([pair])
    assert rows == ()
    claim = reviewed_claim(knowledge_id="qa:scoped-first")
    unrelated = reviewed_claim(knowledge_id="qa:scoped-unrelated", entity_id="dst:hue", entity="Huế")
    other_topic = reviewed_claim(knowledge_id="qa:scoped-other-topic", topic_id="topic:18")
    for row in (claim, unrelated, other_topic):
        assert ledger.append(row, expected_revision=0) == "COMMITTED"
    next_version, rows = load_scoped_qa_claims([pair, ("dst:hue","topic:18")])
    assert next_version[0] == version[0] and next_version[1] > version[1]
    assert rows == (claim,)
    with offline():
        plan = plan_query("Lịch sử Mỹ Sơn", recognize("Lịch sử Mỹ Sơn"), "HISTORY")
        assert plan and plan["action"] == "LOOKUP"
        # The exact same consumer renders and traces the same claim. The
        # trial must not depend on a full snapshot for its synthesis step.
        ordinary = synthesize(plan)
        from unittest.mock import patch
        with patch("knowledge_cognition._typed_index", side_effect=AssertionError("full read")):
            scoped = synthesize_scoped_qa(plan)
        assert scoped["knowledge_evidence"] and scoped["knowledge_evidence"] == ordinary["knowledge_evidence"]
        assert scoped["answer"] == ordinary["answer"]
        assert scoped["scoped_read_trial"]["public_row_count"] == 1
    with knowledge_read_scope(), pytest.raises(LedgerUnavailable):
        load_scoped_qa_claims([pair])
    with pytest.raises(ValueError):
        ledger.scoped_snapshot([("dst:my-son","bad")])
    extra = reviewed_claim(knowledge_id="qa:scoped-extra")
    assert ledger.append(extra, expected_revision=0) == "COMMITTED"
    with pytest.raises(LedgerUnavailable):
        load_scoped_qa_claims([pair], limit=1)
    assert ledger.append({"knowledge_id":extra["knowledge_id"], "status":"REVOKED"}, expected_revision=1) == "COMMITTED"
    assert ledger.append({"knowledge_id":claim["knowledge_id"], "status":"REVOKED"}, expected_revision=1) == "COMMITTED"
    assert load_scoped_qa_claims([pair])[1] == ()
    # A later out-of-band revision cannot restore a withdrawn claim.
    with ledger._connect() as conn:
        conn.execute("INSERT INTO hdvia_knowledge.claim_revision(claim_id,revision,payload) VALUES(%s,3,%s)",
                     (claim["knowledge_id"], Jsonb({k:v for k,v in claim.items() if k not in {"knowledge_id","revision"}})))
    assert load_scoped_qa_claims([pair])[1] == ()
    assert next(json.loads(raw) for raw in ledger.snapshot()
                if json.loads(raw)["knowledge_id"] == claim["knowledge_id"])["status"] == "REVOKED"
    # Moving a claim to a different scope invalidates the old lookup too.
    moved = reviewed_claim(knowledge_id="qa:scope-move")
    assert ledger.append(moved, expected_revision=0) == "COMMITTED"
    assert ledger.append({**moved,"entity_id":"dst:hue","entity":"Huế","revision":2},
                         expected_revision=1) == "COMMITTED"
    assert load_scoped_qa_claims([pair])[1] == ()
    # The same reader and real synthesis handle exact subject explanations
    # and reviewed relations; fixtures are explicitly synthetic.
    left={"entity_id":"dst:my-son","name":"Mỹ Sơn"}
    right={"entity_id":"dst:hoi-an","name":"Hội An"}
    middle="qa:middle"
    val="Synthetic QA evidence only, not a real historical claim."
    def link(target):
        return {"target_entity_id":target,"relation_type":"HISTORICAL_ASSOCIATION",
                "review_status":"ANNOTATED_EXISTING_REVIEWED_CLAIM","excerpt":val}
    explain=reviewed_claim(knowledge_id="qa:scoped-explain",value=val,
        explanation_annotations=[{"aspect":"SIGNIFICANCE","target_key":"qa_value",
          "request_keys":["phan tich gia tri lich su"],
          "review_status":"ANNOTATED_EXISTING_REVIEWED_CLAIM","excerpt":val}])
    direct=reviewed_claim(knowledge_id="qa:scoped-direct",value=val,
                          relation_links=[link(right["entity_id"])])
    incoming_a=reviewed_claim(knowledge_id="qa:scoped-incoming-a",entity_id=middle,entity="Synthetic middle",
                              value=val,relation_links=[link(left["entity_id"])])
    incoming_b=reviewed_claim(knowledge_id="qa:scoped-incoming-b",entity_id=middle,entity="Synthetic middle",
                              topic_id="topic:18",value=val,relation_links=[link(right["entity_id"])])
    for row in (explain,direct,incoming_a,incoming_b):
        assert ledger.append(row,expected_revision=0)=="COMMITTED"
    relation_plan={"action":"RELATION","pair_subjects":[left,right]}
    explain_plan={"action":"EXPLAIN","explain_subject":left,"analysis_key":"phan tich gia tri lich su"}
    from unittest.mock import patch
    with offline():
        for trial in (explain_plan,relation_plan):
            ordinary=synthesize(trial)
            with patch("knowledge_cognition._typed_index",side_effect=AssertionError("full read")):
                scoped=synthesize_scoped_qa(trial)
            assert ordinary["knowledge_evidence"] and scoped["knowledge_evidence"]==ordinary["knowledge_evidence"]
            assert scoped["answer"]==ordinary["answer"]
        assert ledger.append({"knowledge_id":direct["knowledge_id"],"status":"REVOKED"},expected_revision=1)=="COMMITTED"
        ordinary=synthesize(relation_plan)
        with patch("knowledge_cognition._typed_index",side_effect=AssertionError("full read")):
            scoped=synthesize_scoped_qa(relation_plan)
        assert not scoped["knowledge_evidence"]
        assert scoped["cognition"]["synthesis"]==ordinary["cognition"]["synthesis"]
        assert scoped["cognition"]["synthesis"]["indirect_evidence_review_count"]==1
        assert not scoped["cognition"]["synthesis"]["indirect_evidence_publication_authorized"]
        with pytest.raises(LedgerUnavailable):
            synthesize_scoped_qa(relation_plan,limit=1)
    monkeypatch.setenv("VERCEL_ENV", "production")
    with pytest.raises(LedgerUnavailable):
        ledger.scoped_subject_snapshot([left["entity_id"]])
    with pytest.raises(LedgerUnavailable):
        load_scoped_qa_claims([pair])
    with pytest.raises(LedgerUnavailable):
        ledger.scoped_snapshot([pair])


def test_shared_research_dispatch_backpressure_drains_or_defers_without_new_attempt(postgres_dsn,tmp_path,monkeypatch):
    """Real retained event journal, worker and consumer; synthetic QA only."""
    from intelligence_orchestrator import IntelligenceOrchestrator
    from research_brain import task_identity
    from task_checkpoint_store import configured_task_checkpoints
    from selfqa_feedback_loop import offline

    monkeypatch.setenv("VERCEL_ENV","qa")
    monkeypatch.setenv("HDVIA_TASK_CHECKPOINT_BACKEND","postgres")
    monkeypatch.setenv("HDVIA_KNOWLEDGE_LEDGER_BACKEND","postgres")
    monkeypatch.setenv("HDVIA_QA_KNOWLEDGE_DATABASE_URL",postgres_dsn)
    monkeypatch.setenv("HDVIA_AUTOMATION_STOP","0")
    ledger=PostgresKnowledgeLedger(postgres_dsn)
    with ledger._connect() as conn:
        epoch=conn.execute("SELECT epoch FROM hdvia_knowledge.ledger_version WHERE singleton").fetchone()[0]
    ledger.initialize_empty_foundation(expected_epoch=epoch)
    store=configured_task_checkpoints()
    calls=[]
    class Collector:
        def collect(self,task,limit):
            calls.append(task["task_id"])
            return {"sources":[],"observations":[]}
    with offline():
        orch=IntelligenceOrchestrator(tmp_path/"worker")
        orch.collector=Collector()
        def task(i):
            row={"entity_id":"qa:pressure","entity":"Synthetic fixture",
                 "topic_id":"topic:09","domain":"HISTORY","question":f"Synthetic question {i}",
                 "publication_policy":"REVIEW_REQUIRED"}
            row["task_id"]=task_identity(row)
            return row
        def execute(row):
            return orch.execute_research_cycle({"research":{"tasks":[row]}},
                max_tasks=1,source_limit=1,generate_followups=False,max_pending_dispatches=1)
        future=reviewed_claim(knowledge_id="qa:future-dispatch")
        event=orch.events.publish("KNOWLEDGE_VERIFIED",future)
        first=task(1)
        report=execute(first)
        assert not calls and report["executed_tasks"]==0
        pressure=report["dispatch_backpressure"]
        assert pressure["state"]=="DEFER_PENDING_DISPATCH"
        assert pressure["replay_attempted"] and pressure["processed"]==0
        assert pressure["replay_metrics"]["pending_scanned"]==1
        assert pressure["replay_metrics"]["pending_deferred"]==1
        assert pressure["replay_metrics"]["dispatch_attempts"]==0
        assert pressure["replay_metrics"]["consumer_confirmed"] is False
        assert pressure["replay_metrics"]["publication_authorized"] is False
        assert pressure["deferred_new_starts"] and pressure["pending_at_least"]==1
        assert orch.completion_ledger.get(first) is None
        assert store.current("knowledge-dispatch:"+event["event_id"]) is None
        assert ledger.snapshot()==()
        # Resolve the out-of-order event through the disposable test fixture,
        # not by bypassing the worker's gate or granting publication.
        assert ledger.append(future,expected_revision=0)=="COMMITTED"
        report=execute(first)
        pressure=report["dispatch_backpressure"]
        assert calls==[first["task_id"]] and report["executed_tasks"]==1
        assert pressure["state"]=="BELOW_HIGH_WATER" and pressure["processed"]==1
        assert pressure["replay_metrics"]["head_dispatch_attempts"]==1
        assert pressure["replay_metrics"]["pending_deferred"]==0
        assert pressure["replay_metrics"]["elapsed_ms"]>=0
        assert pressure["pending_at_least"]==0 and not pressure["deferred_new_starts"]
        saved=store.current("knowledge-dispatch:"+event["event_id"])
        assert saved["payload"]["consumer_confirmed"] is False
        assert saved["payload"]["status"]=="READY_FOR_DOWNSTREAM_CONSUMPTION"
        second=task(2)
        report=execute(second)
        assert calls==[first["task_id"],second["task_id"]]
        assert report["dispatch_backpressure"]["processed"]==0
        assert not report["dispatch_backpressure"]["replay_attempted"]
        with pytest.raises(ValueError):
            orch.execute_research_cycle({"research":{"tasks":[second]}},max_pending_dispatches=0)


def test_scoped_cognition_planning_generation_and_unrelated_inventory(postgres_dsn,monkeypatch):
    """Disposable synthetic inventory; no real data and no production grant."""
    from time import perf_counter
    from unittest.mock import patch
    from knowledge_cognition import answer_scoped_qa, plan_query, synthesize
    from knowledge_recognition import recognize
    from selfqa_feedback_loop import offline

    monkeypatch.setenv("VERCEL_ENV","qa")
    monkeypatch.setenv("HDVIA_KNOWLEDGE_LEDGER_BACKEND","postgres")
    monkeypatch.setenv("HDVIA_QA_KNOWLEDGE_DATABASE_URL",postgres_dsn)
    monkeypatch.setenv("HDVIA_TASK_CHECKPOINT_BACKEND","file")
    ledger=PostgresKnowledgeLedger(postgres_dsn)
    with ledger._connect() as conn:
        epoch=conn.execute("SELECT epoch FROM hdvia_knowledge.ledger_version WHERE singleton").fetchone()[0]
    ledger.initialize_empty_foundation(expected_epoch=epoch)
    claim=reviewed_claim(knowledge_id="qa:planning-scope")
    assert ledger.append(claim,expected_revision=0)=="COMMITTED"
    query="Lịch sử Mỹ Sơn"
    recognition=recognize(query)
    with offline():
        ordinary=synthesize(plan_query(query,recognition,"HISTORY"))
        assert ordinary["knowledge_evidence"]
        with ledger._connect() as conn:
            # Non-public synthetic rows only: exercise the physical index
            # without importing any actual tourism facts.
            conn.execute("INSERT INTO hdvia_knowledge.claim_revision(claim_id,revision,payload) "
                         "SELECT 'qa:inventory:'||i,1,jsonb_build_object("
                         "'status','CANDIDATE','entity_id','qa:unrelated:'||i,"
                         "'topic_id','topic:09') FROM generate_series(1,1000000) i")
            conn.execute("ANALYZE hdvia_knowledge.claim_revision")
        started=perf_counter()
        with patch("knowledge_cognition._typed_index",side_effect=AssertionError("global index")), \
             patch.object(PostgresKnowledgeLedger,"snapshot",side_effect=AssertionError("full ledger")):
            scoped=answer_scoped_qa(query,recognition,"HISTORY")
            assert scoped["answer"]==ordinary["answer"]
            assert scoped["knowledge_evidence"]==ordinary["knowledge_evidence"]
            receipt=scoped["scoped_read_trial"]
            assert receipt["planning_public_rows"]==receipt["public_row_count"]==1
            assert receipt["planning_and_synthesis_same_generation"]
            assert not receipt["production_authorized"]
            print("HDVIA_SCOPED_TRIAL "+json.dumps({"synthetic_unrelated_rows":1000000,
                 "planning_public_rows":1,"synthesis_public_rows":1,
                 "elapsed_ms":round((perf_counter()-started)*1000,2),
                 "full_snapshot_used":False,"production_authorized":False}))
            # Simulate a concurrent revision between planning and retrieval.
            def changed(*a,**kw):
                result=plan_query(*a,**kw)
                assert ledger.append({"knowledge_id":claim["knowledge_id"],"status":"REVOKED"},
                                     expected_revision=1)=="COMMITTED"
                return result
            with patch("knowledge_cognition.plan_query",side_effect=changed):
                with pytest.raises(LedgerUnavailable,match="between planning and synthesis"):
                    answer_scoped_qa(query,recognition,"HISTORY")
            withdrawn=answer_scoped_qa(query,recognition,"HISTORY")
            assert withdrawn is not None and not withdrawn["knowledge_evidence"]
            assert withdrawn["scoped_read_trial"]["public_row_count"]==0
    monkeypatch.setenv("VERCEL_ENV","production")
    with pytest.raises(LedgerUnavailable):
        answer_scoped_qa(query,recognition,"HISTORY")


def test_scoped_consumer_feedback_retains_exact_selection_without_full_snapshot(postgres_dsn,tmp_path,monkeypatch):
    from knowledge_sync_engine import KnowledgeSyncEngine
    from knowledge_event_bus import KnowledgeEventBus
    from research_completion_ledger import ResearchCompletionLedger
    from research_result_evaluator import ResearchResultEvaluator
    from unittest.mock import patch
    from selfqa_feedback_loop import offline
    monkeypatch.setenv("VERCEL_ENV","qa")
    monkeypatch.setenv("HDVIA_KNOWLEDGE_LEDGER_BACKEND","postgres")
    monkeypatch.setenv("HDVIA_TASK_CHECKPOINT_BACKEND","postgres")
    monkeypatch.setenv("HDVIA_QA_KNOWLEDGE_DATABASE_URL",postgres_dsn)
    ledger=PostgresKnowledgeLedger(postgres_dsn)
    with ledger._connect() as conn:
        epoch=conn.execute("SELECT epoch FROM hdvia_knowledge.ledger_version WHERE singleton").fetchone()[0]
    ledger.initialize_empty_foundation(expected_epoch=epoch)
    claim=reviewed_claim(knowledge_id="qa:scoped-feedback")
    assert ledger.append(claim,expected_revision=0)=="COMMITTED"
    bus=KnowledgeEventBus(tmp_path)
    sync=KnowledgeSyncEngine(tmp_path)
    bus.publish("KNOWLEDGE_VERIFIED",claim)
    receipt=sync.sync()
    task={k:claim[k] for k in ("entity_id","entity","question","topic_id","domain")}
    promotion={"promoted":True,"record":claim}
    with offline(),patch.object(PostgresKnowledgeLedger,"snapshot",side_effect=AssertionError("full ledger")):
        selected=sync.confirm_research_consumption(task,promotion,receipt)
        assert selected["consumer_confirmed"] and selected["read_mode"]=="EXACT_FACET"
        assert selected["revision"]==1 and not selected["quality_gap_closed"]
        evidence={"status":"VERIFIED"}
        evaluation=ResearchResultEvaluator().evaluate(task,evidence,[],
                   pipeline={"promotion":promotion,"sync":receipt,"consumer_check":selected})
        completion=ResearchCompletionLedger(tmp_path)
        completion.mark(task,evaluation,evidence)
        saved=completion.get(task)
        assert saved["consumer_check"]["read_mode"]=="EXACT_FACET"
        assert saved["quality_state"]=="WAITING_FULL_ANSWER_RETEST" and not saved["quality_gap_closed"]
        assert ledger.append({"knowledge_id":claim["knowledge_id"],"status":"REVOKED"},
                             expected_revision=1)=="COMMITTED"
        after=sync.confirm_research_consumption(task,promotion,receipt)
        assert not after["consumer_confirmed"] and after["status"]=="CURRENT_REVISION_MISMATCH"


def test_clean_scoped_conversation_runs_actual_answer_and_rejects_stale_revision(postgres_dsn,tmp_path,monkeypatch):
    """Same real conversation route and frozen dispatch rules; no source reads."""
    import subprocess
    from psycopg.conninfo import conninfo_to_dict
    from unittest.mock import patch
    from conversation_engine import ConversationIntelligenceEngine
    from qa.frozen_answer_scope import clean_snapshot_retest
    from task_checkpoint_store import configured_task_checkpoints
    from knowledge_event_bus import KnowledgeEventBus
    from knowledge_sync_engine import KnowledgeSyncEngine

    if conninfo_to_dict(postgres_dsn).get("host")!="127.0.0.1":
        pytest.skip("Clean answer review requires disposable loopback fixture")
    sha=subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip()
    for k,v in {"VERCEL_ENV":"qa","GITHUB_ACTIONS":"true","GITHUB_REPOSITORY":"thanhhaitk01/hdvia",
                "GITHUB_EVENT_NAME":"push","GITHUB_REF":"refs/heads/1.0","GITHUB_SHA":sha,
                "HDVIA_KNOWLEDGE_LEDGER_BACKEND":"postgres","HDVIA_TASK_CHECKPOINT_BACKEND":"postgres",
                "HDVIA_QA_KNOWLEDGE_DATABASE_URL":postgres_dsn,"HDVIA_AUTOMATION_STOP":"0",
                "HDVIA_PUBLISHED_COGNITION":"1","HDVIA_PRODUCTION_LEDGER_READ":"0",
                "HDVIA_BETA3_COGNITION_PREVIEW":"0","HDVIA_PREVIEW_TYPED_SEED":"0",
                "HDVIA_AI_AUTO_ENRICH":"0","HDVIA_AUTO_ENTITY_RESOLVE":"0",
                "HDVIA_AUTO_KNOWLEDGE_ENRICH":"0"}.items():
        monkeypatch.setenv(k,v)
    for k in ("VERCEL","DATABASE_URL","POSTGRES_URL","NEON_DATABASE_URL","NEON_POSTGRES_URL",
              "NEON_DATABASE_URL_UNPOOLED","POSTGRES_PRISMA_URL","SUPABASE_DB_URL",
              "HDVIA_PREVIEW_DATABASE_URL"):
        monkeypatch.delenv(k,raising=False)
    ledger=PostgresKnowledgeLedger(postgres_dsn)
    with ledger._connect() as conn:
        epoch=conn.execute("SELECT epoch FROM hdvia_knowledge.ledger_version WHERE singleton").fetchone()[0]
    ledger.initialize_empty_foundation(expected_epoch=epoch)
    claim=reviewed_claim(knowledge_id="qa:conversation-scope")
    other=reviewed_claim(knowledge_id="qa:conversation-unrelated",entity_id="dst:hue",entity="Huế",
                         question="Lịch sử Huế",value="Synthetic unrelated fixture.")
    store=configured_task_checkpoints()
    bus=KnowledgeEventBus(tmp_path)
    sync=KnowledgeSyncEngine(tmp_path)
    for record in (claim,other):
        assert ledger.append(record,expected_revision=0)=="COMMITTED"
        bus.publish("KNOWLEDGE_VERIFIED",record)
    assert sync.sync()["processed"]==2
    engine=ConversationIntelligenceEngine()
    row={k:claim[k] for k in ("entity_id","topic_id","domain","question")}
    def actual(row,consumer,*,lookup):
        return consumer.answer(row["question"],allow_inline_research=False)
    def review(scoped,callback=actual,request=row):
        return clean_snapshot_retest(request,engine,ledger=ledger,store=store,expected_epoch=epoch,
                                     retest=callback,scoped=scoped)
    ordinary=review(False)
    assert ordinary["knowledge_evidence"] and claim["value"] in ordinary["answer"]
    with patch.object(PostgresKnowledgeLedger,"snapshot",side_effect=AssertionError("full ledger")):
        scoped=review(True)
        assert scoped["answer"]==ordinary["answer"]
        assert scoped["knowledge_evidence"]==ordinary["knowledge_evidence"]
        assert scoped["scoped_conversation_trial"]["selected_rows"]==1
        assert scoped["scoped_conversation_trial"]["full_snapshot_used"] is False
        assert scoped["scoped_conversation_trial"]["production_authorized"] is False
        with pytest.raises(ValueError):
            review(True,request={**row,"question":"Lịch sử Mỹ Sơn và Huế"})
        with pytest.raises(ValueError):
            review(True,request={**row,"question":"Lịch sử Mỹ Sơn năm 1900"})
        # Simulate a committed revision immediately after the real answer
        # returns, but before the final generation/dispatch verification.
        real=ledger.scoped_subject_snapshot
        calls=0
        def changed(*args,**kw):
            nonlocal calls
            calls+=1
            return real(*args,**kw)
        # Trigger withdrawal before the second snapshot reads its version.
        version_method=ledger.scoped_version
        original_current=ledger._connect
        connections=0
        def connection():
            nonlocal connections
            connections+=1
            if connections==3:
                assert PostgresKnowledgeLedger(postgres_dsn).append(
                    {"knowledge_id":claim["knowledge_id"],"status":"REVOKED"},
                    expected_revision=1)=="COMMITTED"
            return original_current()
        with patch.object(ledger,"_connect",side_effect=connection):
            stale=review(True)
        assert stale["state"]=="HOLD_LEDGER_CHANGED_DURING_RETEST"
        assert stale["answer"]=="" and not stale["knowledge_evidence"]
        missing=review(True)
        assert not missing["knowledge_evidence"]
        assert missing["scoped_conversation_trial"]["selected_rows"]==0
    monkeypatch.setenv("VERCEL_ENV","production")
    with pytest.raises(RuntimeError):
        review(True)


def test_phase1_independent_official_fixture_adapters_and_scoped_comparison(postgres_dsn,tmp_path,monkeypatch):
    import subprocess
    from psycopg.conninfo import conninfo_to_dict
    from unittest.mock import patch
    from conversation_engine import ConversationIntelligenceEngine
    from qa.frozen_answer_scope import clean_snapshot_retest
    from task_checkpoint_store import configured_task_checkpoints
    from knowledge_event_bus import KnowledgeEventBus
    from knowledge_sync_engine import KnowledgeSyncEngine
    from source_research_engine import SourceResearchEngine
    from source_intake_contract import intake_advice
    from official_document_adapter import ADAPTERS, FIXTURE_FORMATS, FIELDS, decode_fixture_document
    from evidence_engine import EvidenceEngine
    from research_brain import task_identity
    from knowledge_recognition import recognize
    from selfqa_feedback_loop import offline
    if conninfo_to_dict(postgres_dsn).get("host")!="127.0.0.1":
        pytest.skip("Requires disposable loopback CI")
    sha=subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip()
    for k,v in {"VERCEL_ENV":"qa","GITHUB_ACTIONS":"true","GITHUB_REPOSITORY":"thanhhaitk01/hdvia",
                "GITHUB_EVENT_NAME":"push","GITHUB_REF":"refs/heads/1.0","GITHUB_SHA":sha,
                "HDVIA_KNOWLEDGE_LEDGER_BACKEND":"postgres","HDVIA_TASK_CHECKPOINT_BACKEND":"postgres",
                "HDVIA_QA_KNOWLEDGE_DATABASE_URL":postgres_dsn,"HDVIA_AUTOMATION_STOP":"0",
                "HDVIA_PUBLISHED_COGNITION":"1","HDVIA_PRODUCTION_LEDGER_READ":"0",
                "HDVIA_BETA3_COGNITION_PREVIEW":"0","HDVIA_PREVIEW_TYPED_SEED":"0",
                "HDVIA_AI_AUTO_ENRICH":"0","HDVIA_AUTO_ENTITY_RESOLVE":"0",
                "HDVIA_AUTO_KNOWLEDGE_ENRICH":"0"}.items():
        monkeypatch.setenv(k,v)
    for k in ("VERCEL","DATABASE_URL","POSTGRES_URL","NEON_DATABASE_URL","NEON_POSTGRES_URL",
              "NEON_DATABASE_URL_UNPOOLED","POSTGRES_PRISMA_URL","SUPABASE_DB_URL",
              "HDVIA_PREVIEW_DATABASE_URL"):
        monkeypatch.delenv(k,raising=False)
    ledger=PostgresKnowledgeLedger(postgres_dsn)
    with ledger._connect() as conn:
        epoch=conn.execute("SELECT epoch FROM hdvia_knowledge.ledger_version WHERE singleton").fetchone()[0]
    ledger.initialize_empty_foundation(expected_epoch=epoch)
    task={"entity_id":"dst:my-son","entity":"Mỹ Sơn","domain":"HISTORY",
          "question":"Lịch sử Mỹ Sơn","topic_id":"topic:09","review_lane":True,
          "required_claim_scopes":[{"entity_id":"dst:my-son","topic_id":"topic:09"}],
          "review_source_allowlist":list(ADAPTERS),"execution_authorized":True,
          "source_read_authorized":True,"publication_policy":"REVIEW_REQUIRED",
          "curator_approved_for_publication":False}
    task["task_id"]=task_identity(task)
    docs={key:{"synthetic":True,"locator":url,"entity_id":"dst:my-son",
               "topic_id":"topic:09","record_id":"qa:"+key,"label":"Synthetic test record only"}
          for key,url in ADAPTERS.items()}
    collector=SourceResearchEngine(qa_official_fixtures=docs)
    with offline():
        result=collector.collect(task,limit=2)
        assert result["observation_count"]==2
        assert len(result["official_adapter_trial"]["families"])==2
        assert result["official_adapter_trial"]["external_calls"]==0
        assert not result["execution_ok"] and not result["reference_review"]["network_reachable"]
        assert EvidenceEngine().assess(result["observations"],"HISTORY")["status"]=="UNVERIFIED"
        advice=intake_advice(task)
        assert len(advice["official_fixture_adapter_candidates"])==2
        assert advice["independent_scoped_document_adapters"]==0
        assert not collector.collect({**task,"source_read_authorized":False})["observations"]
        assert len(collector.collect({**task,"review_source_allowlist":[list(ADAPTERS)[0]]})["observations"])==1
        bad={k:{**v,"entity_id":"dst:hue"} for k,v in docs.items()}
        assert not SourceResearchEngine(qa_official_fixtures=bad).collect(task)["observations"]
        # Exercise actual byte parsing instead of only pre-normalized dicts.
        import csv, io, hashlib
        from xml.etree.ElementTree import Element, SubElement, tostring
        encoded={}
        for key,doc in docs.items():
            values={**doc,"synthetic":"true"}
            if FIXTURE_FORMATS[key]=="XML_REVIEW_EXPORT_V1":
                root=Element("review_record")
                for field in FIELDS:
                    SubElement(root,field).text=values[field]
                raw=tostring(root,encoding="utf-8")
            else:
                buffer=io.StringIO(newline="")
                writer=csv.writer(buffer)
                writer.writerow(FIELDS)
                writer.writerow([values[field] for field in FIELDS])
                raw=buffer.getvalue().encode("utf-8")
            encoded[key]={"format":FIXTURE_FORMATS[key],"body":raw,
                          "sha256":hashlib.sha256(raw).hexdigest()}
            assert decode_fixture_document(key,encoded[key])==doc
            assert decode_fixture_document(key,{**encoded[key],"sha256":"0"*64}) is None
        binary=SourceResearchEngine(qa_official_fixtures=encoded).collect(task,limit=2)
        assert binary["observation_count"]==2
        assert all(o["value"]["raw_document_sha256"]==encoded[o["source"]]["sha256"]
                   for o in binary["observations"])
        assert EvidenceEngine().assess(binary["observations"],"HISTORY")["status"]=="UNVERIFIED"
        malformed=b'<!DOCTYPE review_record [<!ENTITY x "test">]><review_record>&x;</review_record>'
        xmlkey="unesco_world_heritage_list"
        assert decode_fixture_document(xmlkey,{"format":FIXTURE_FORMATS[xmlkey],
            "body":malformed,"sha256":hashlib.sha256(malformed).hexdigest()}) is None
        csvkey="vn_designated_monuments"
        extra=encoded[csvkey]["body"]+encoded[csvkey]["body"]
        assert decode_fixture_document(csvkey,{"format":FIXTURE_FORMATS[csvkey],
            "body":extra,"sha256":hashlib.sha256(extra).hexdigest()}) is None
        # The normal collector must not infer live authority from fixture
        # support, even if the task has a review allowlist.
        assert not SourceResearchEngine().collect(task)["observations"]
    # Same byte envelopes now travel through the actual bounded scheduler,
    # not just the direct collector. The ordinary lane must remain closed.
    from intelligence_orchestrator import IntelligenceOrchestrator
    from qa.clean_foundation_research import run_batch, inspect_batch
    monkeypatch.setenv("HDVIA_CLEAN_QA_EPOCH",str(epoch))
    from psycopg import connect,sql
    from psycopg.conninfo import make_conninfo
    from uuid import uuid4
    from qa.clean_foundation_research import retain_monitor_feedback,retest_unpublished_candidate,review_retained_retest
    producer=IntelligenceOrchestrator(tmp_path/"official-fixture-producer")
    producer.collector=SourceResearchEngine(qa_official_fixtures=encoded)
    task.update(status="QUEUED",publication_authorized=False)
    producer.memory.remember_task(task)
    # No grant by opting in under a privileged owner; no live collector.
    with pytest.raises(RuntimeError,match="Distinct limited official fixture worker"):
        run_batch(producer,official_fixture_review=True)
    held={**task,"question":"Lịch sử Mỹ Sơn chưa được phép nghiên cứu","source_read_authorized":False}
    held["task_id"]=task_identity(held)
    producer.memory.remember_task(held)
    mismatched={**task,"question":"Kiến trúc Mỹ Sơn","topic_id":"topic:27",
                "required_claim_scopes":[{"entity_id":"dst:my-son","topic_id":"topic:27"}]}
    mismatched["task_id"]=task_identity(mismatched)
    producer.memory.remember_task(mismatched)
    with connect(postgres_dsn,autocommit=True) as admin:
        worker_user="hdvia_qa_worker_"+uuid4().hex
        monitor_user="hdvia_qa_monitor_"+uuid4().hex
        roles=[sql.Identifier(worker_user),sql.Identifier(monitor_user)]
        password=uuid4().hex
        for role in roles:
            admin.execute(sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(role,sql.Literal(password)))
        try:
            for role in roles:
                admin.execute(sql.SQL("GRANT USAGE ON SCHEMA hdvia_knowledge TO {}").format(role))
                admin.execute(sql.SQL("GRANT SELECT ON hdvia_knowledge.ledger_version, hdvia_knowledge.task_checkpoint_revision TO {}").format(role))
            admin.execute(sql.SQL("GRANT SELECT ON hdvia_knowledge.current_claim, hdvia_knowledge.claim_revision TO {}").format(roles[0]))
            admin.execute(sql.SQL("GRANT EXECUTE ON FUNCTION hdvia_knowledge.append_task_checkpoint(text,integer,jsonb) TO {}").format(roles[0]))
            worker_dsn=make_conninfo(postgres_dsn,user=worker_user,password=password)
            monitor_dsn=make_conninfo(postgres_dsn,user=monitor_user,password=password)
            monkeypatch.setenv("HDVIA_QA_KNOWLEDGE_DATABASE_URL",worker_dsn)
            orch=IntelligenceOrchestrator(tmp_path/"official-fixture-worker")
            # An explicit mode must not accept the ordinary network collector,
            # decoded dicts or unverifiable fixture bytes.
            with pytest.raises(RuntimeError,match="Validated offline official fixture collector"):
                run_batch(orch,official_fixture_review=True)
            orch.collector=SourceResearchEngine(qa_official_fixtures=docs)
            with pytest.raises(RuntimeError,match="Validated offline official fixture collector"):
                run_batch(orch,official_fixture_review=True)
            orch.collector=SourceResearchEngine(qa_official_fixtures=encoded)
            assert run_batch(orch)["state"]=="IDLE_NO_ELIGIBLE_TASK"
            result=run_batch(orch,limit=4,source_limit=2,official_fixture_review=True)
            assert result["state"]=="CANDIDATE_BATCH_REVIEW_REQUIRED"
            assert result["executed_tasks"]==1 and result["selected"]==1
            assert result["result"]["promoted_claims"]==result["result"]["verified_claims"]==0
            ids=result["result"]["collected"][0]["evidence_ledger"]["evidence_ids"]
            assert len(ids)==2 and len(set(ids))==2
            for eid in ids:
                retained=orch.evidence_ledger.get_shared(eid)
                assert retained["topic_id"]==task["topic_id"]
                assert retained["value_excerpt"]["raw_document_sha256"]==encoded[retained["source"]]["sha256"]
                assert retained["value_excerpt"]["synthetic"] is True
                assert retained["publication_status"]=="NOT_PUBLISHED"
            assert inspect_batch(orch)["confirmed_completions"]==1
            feedback=retain_monitor_feedback(orch,monitor_dsn=monitor_dsn)
            assert feedback["state"]=="REVIEW_PLAN_RETAINED"
            retest=retest_unpublished_candidate(orch,feedback_key=feedback["feedback_key"],task_id=task["task_id"])
            assert retest["state"]=="CANDIDATE_NEGATIVE_CONTROL_PASSED"
            assert retest["actual_answer_retested"] and retest["public_ledger_unchanged"]
            restarted=IntelligenceOrchestrator(tmp_path/"official-fixture-restarted")
            review=review_retained_retest(restarted,retest_key=retest["retest_key"])
            assert review["state"]=="RETEST_REVIEW_REQUIRED" and review["quality_gaps_closed"]==0
            assert run_batch(orch,official_fixture_review=True)["executed_tasks"]==0
            assert ledger.snapshot()==()
            print("HDVIA_OFFICIAL_FIXTURE_BATCH_RECEIPT "+json.dumps({
                "source_families":binary["official_adapter_trial"]["families"],
                "executed_tasks":result["executed_tasks"],"evidence_records":len(ids),
                "confirmed_completions":1,"separate_limited_worker":True,
                "separate_read_only_monitor":True,"retest_state":retest["state"],
                "review_state":review["state"],"publication_authorized":False,"external_calls":0},
                sort_keys=True))
        finally:
            monkeypatch.setenv("HDVIA_QA_KNOWLEDGE_DATABASE_URL",postgres_dsn)
            for role in reversed(roles):
                admin.execute(sql.SQL("DROP OWNED BY {}").format(role))
                admin.execute(sql.SQL("DROP ROLE {}").format(role))
    assert ledger.snapshot()==()
    store=configured_task_checkpoints()
    bus=KnowledgeEventBus(tmp_path)
    sync=KnowledgeSyncEngine(tmp_path)
    for record in (reviewed_claim(knowledge_id="qa:compare-a",value="Synthetic A historical text."),
                   reviewed_claim(knowledge_id="qa:compare-b",entity_id="dst:hue",entity="Huế",
                                  question="Lịch sử Huế",value="Synthetic B historical text."),
                   reviewed_claim(knowledge_id="qa:compare-unrelated",entity_id="dst:hoi-an",entity="Hội An",
                                  question="Lịch sử Hội An",value="Synthetic C unrelated text."),
                   reviewed_claim(knowledge_id="qa:food-a",domain="FOOD",topic_id="topic:26",
                                  question="Ẩm thực Mỹ Sơn",value="Synthetic food fixture."),
                   reviewed_claim(knowledge_id="qa:culture-a",domain="CULTURE",topic_id="topic:18",
                                  question="Văn hóa Mỹ Sơn",value="Synthetic culture fixture.")):
        assert ledger.append(record,expected_revision=0)=="COMMITTED"
        bus.publish("KNOWLEDGE_VERIFIED",record)
    assert sync.sync()["processed"]==5
    engine=ConversationIntelligenceEngine()
    def actual(row,consumer,*,lookup):
        return consumer.answer(row["question"],allow_inline_research=False)
    query="So sánh lịch sử Mỹ Sơn và Huế"
    ids=[e["entity_id"] for e in recognize(query)["entities"]]
    assert set(ids)=={"dst:my-son","dst:hue"}
    requests=[{"question":query,"entity_ids":ids,"domain":"HISTORY","topic_id":"topic:09"},
              {"question":"Ẩm thực Mỹ Sơn","entity_id":"dst:my-son","domain":"FOOD","topic_id":"topic:26"},
              {"question":"Lịch sử và văn hóa Mỹ Sơn","entity_id":"dst:my-son","domain":"GENERAL_QA",
               "topic_ids":["topic:09","topic:18"]},
              {"question":"Thuyết minh lịch sử Mỹ Sơn","entity_id":"dst:my-son","domain":"GUIDE_SCRIPT",
               "topic_id":"topic:09"},
              {"question":"Thuyết minh lịch sử và văn hóa Mỹ Sơn","entity_id":"dst:my-son",
               "domain":"GUIDE_SCRIPT","topic_ids":["topic:09","topic:18"]}]
    def run(row,scoped):
        return clean_snapshot_retest(row,engine,ledger=ledger,store=store,expected_epoch=epoch,
                                     retest=actual,scoped=scoped)
    for row in requests:
        ordinary=run(row,False)
        assert ordinary["knowledge_evidence"]
        with patch.object(PostgresKnowledgeLedger,"snapshot",side_effect=AssertionError("full ledger")):
            result=run(row,True)
        assert result["answer"]==ordinary["answer"]
        assert result["knowledge_evidence"]==ordinary["knowledge_evidence"]
        assert not result["scoped_conversation_trial"]["production_authorized"]
        assert result["scoped_conversation_trial"]["selected_rows"] < 5
        if row["domain"]=="GUIDE_SCRIPT":
            assert result["cognition"]["action"]=="GUIDE_SCRIPT"
            assert result["cognition"]["complete"] is False
        if row.get("topic_ids"):
            assert set(row["topic_ids"])<=set(result["cognition"]["topics"])
    monkeypatch.setenv("VERCEL_ENV","production")
    with pytest.raises(RuntimeError):
        collector.collect(task)


def test_shared_dispatch_quota_real_postgres(postgres_dsn, tmp_path, monkeypatch):
    """Exercise cursor SQL, CAS, quota and restart on a disposable DB only."""
    from knowledge_event_bus import KnowledgeEventBus
    from knowledge_sync_engine import KnowledgeSyncEngine
    from task_checkpoint_store import configured_task_checkpoints

    monkeypatch.setenv("VERCEL_ENV", "qa")
    monkeypatch.setenv("HDVIA_KNOWLEDGE_LEDGER_BACKEND", "postgres")
    monkeypatch.setenv("HDVIA_TASK_CHECKPOINT_BACKEND", "postgres")
    monkeypatch.setenv("HDVIA_QA_KNOWLEDGE_DATABASE_URL", postgres_dsn)
    monkeypatch.setenv("HDVIA_AUTOMATION_STOP", "1")
    ledger = PostgresKnowledgeLedger(postgres_dsn)
    with ledger._connect() as conn:
        epoch = conn.execute("SELECT epoch FROM hdvia_knowledge.ledger_version WHERE singleton").fetchone()[0]
    ledger.initialize_empty_foundation(expected_epoch=epoch)
    store = configured_task_checkpoints()
    bus = KnowledgeEventBus(tmp_path / "producer")
    kind = "KNOWLEDGE_UPDATED"
    payloads = [{"knowledge_id": f"qa:dispatch-quota-{i}", "revision": 1} for i in range(250)]
    payloads.sort(key=lambda payload: bus.identity(kind, payload))
    def key(payload):
        return "knowledge-dispatch:" + bus.identity(kind, payload)

    for payload in payloads[100:]:
        bus.publish(kind, payload)
    first = KnowledgeSyncEngine(tmp_path / "first").sync()
    assert first["processed"] == 100
    cursor = store.current(KnowledgeSyncEngine.REPLAY_CURSOR_KEY)
    assert cursor["revision"] == 1
    assert cursor["payload"]["after_key"] == "knowledge-event:" + bus.identity(kind, payloads[199])
    for payload in payloads[:100]:
        bus.publish(kind, payload)
    second = KnowledgeSyncEngine(tmp_path / "restart").sync()
    assert second["processed"] == 100
    assert second["head_dispatch_attempts"] == second["tail_dispatch_attempts"] == 50
    assert second["tail_quota_reserved"]
    assert all(store.current(key(payload)) is not None for payload in payloads[200:])
    assert len(store.pending_knowledge_events()) == 50
    third = KnowledgeSyncEngine(tmp_path / "finish").sync()
    assert third["processed"] == 50
    assert store.pending_knowledge_events() == []
    receipts = store.current_many([key(payload) for payload in payloads])
    assert len(receipts) == 250
    assert all(row["revision"] == 1 and row["payload"]["consumer_confirmed"] is False
               and row["payload"]["status"] == "UPDATE_NOTIFICATION_ONLY"
               and not row["payload"]["targets"] for row in receipts.values())
    assert ledger.snapshot() == ()


def test_selection_receipt_reconciliation_after_interruption(postgres_dsn,tmp_path,monkeypatch):
    """Lost readback, replay, cross-scope selection and a bad dispatch in a disposable DB."""
    from knowledge_event_bus import KnowledgeEventBus
    from knowledge_sync_engine import KnowledgeSyncEngine, confirm_cognition_selection
    from research_result_evaluator import ResearchResultEvaluator
    from task_checkpoint_store import configured_task_checkpoints
    from selfqa_feedback_loop import offline
    from unittest.mock import patch

    monkeypatch.setenv("VERCEL_ENV","qa")
    monkeypatch.setenv("HDVIA_KNOWLEDGE_LEDGER_BACKEND","postgres")
    monkeypatch.setenv("HDVIA_TASK_CHECKPOINT_BACKEND","postgres")
    monkeypatch.setenv("HDVIA_QA_KNOWLEDGE_DATABASE_URL",postgres_dsn)
    ledger=PostgresKnowledgeLedger(postgres_dsn)
    with ledger._connect() as conn:
        epoch=conn.execute("SELECT epoch FROM hdvia_knowledge.ledger_version WHERE singleton").fetchone()[0]
    ledger.initialize_empty_foundation(expected_epoch=epoch)
    claim=reviewed_claim(knowledge_id="qa:readback")
    assert ledger.append(claim,expected_revision=0)=="COMMITTED"
    bus, sync=KnowledgeEventBus(tmp_path), KnowledgeSyncEngine(tmp_path)
    event=bus.publish("KNOWLEDGE_VERIFIED",claim)
    receipt=sync.sync()
    assert receipt["processed"]==1
    task={k:claim[k] for k in ("entity_id","entity","question","topic_id","domain")}
    promotion={"promoted":True,"record":claim}
    current=sync._shared.current
    observed=[]
    def interrupted(key,*args,**kwargs):
        if key.startswith("knowledge-consumer:"):
            observed.append(key)
            raise LedgerUnavailable("Synthetic readback interruption")
        return current(key,*args,**kwargs)
    with offline(), patch.object(PostgresKnowledgeLedger,"snapshot",side_effect=AssertionError("full ledger")):
        with patch.object(sync._shared,"current",side_effect=interrupted):
            held=sync.confirm_research_consumption(task,promotion,receipt)
            assert not held["consumer_confirmed"] and held["status"]=="CONSUMER_CHECK_UNAVAILABLE"
        key,=observed
        original=current(key)
        assert original["revision"]==1 and original["payload"]["ui_delivery_confirmed"] is False
        selected=sync.confirm_research_consumption(task,promotion,receipt)
        assert selected["consumer_confirmed"] and selected["dispatch_event_id"]==event["event_id"]
        assert current(key)==original and sync.sync()["processed"]==0
        expanded=dict(task,required_claim_scopes=[
            {"topic_id":tid,"entity_id":task["entity_id"]} for tid in ("topic:09","topic:25")])
        partial=sync.confirm_research_consumption(expanded,promotion,receipt)
        assert partial["consumer_confirmed"] and not partial["complete_traceable_scope"]
        result=ResearchResultEvaluator().evaluate(expanded,{"status":"VERIFIED"},[],
            pipeline={"promotion":promotion,"sync":receipt,"consumer_check":partial})
        assert result["quality_state"]=="WAITING_REMAINING_SCOPE" and not result["quality_gap_closed"]
        wrong=dict(task,event_year=1951)
        assert not sync.confirm_research_consumption(wrong,promotion,receipt)["consumer_confirmed"]
        mismatched=ResearchResultEvaluator().evaluate(wrong,{"status":"VERIFIED"},[],
            pipeline={"promotion":promotion,"sync":receipt,"consumer_check":selected})
        assert mismatched["consumer_check"]=={"status":"HOLD_CONSUMER_SCOPE","consumer_confirmed":False}
        assert mismatched["quality_state"]=="WAITING_ACTUAL_ANSWER_RETEST"
        store=configured_task_checkpoints()
        dispatch_key="knowledge-dispatch:"+event["event_id"]
        payload=current(dispatch_key)["payload"]
        assert store.append(dispatch_key,dict(payload,domain="FOOD"),expected_revision=1)=="COMMITTED"
        assert not sync.confirm_research_consumption(task,promotion,receipt)["consumer_confirmed"]
        assert not confirm_cognition_selection(claim["entity_id"],claim["topic_id"],{
            "claim_ids":[claim["knowledge_id"]],"claim_revisions":[{"knowledge_id":claim["knowledge_id"],"revision":1}]})
        assert current(key)==original
