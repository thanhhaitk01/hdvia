import json
import os
from types import SimpleNamespace
from uuid import UUID
from unittest.mock import MagicMock, Mock, patch
import pytest
from qa import reviewed_qa_preflight as p


EPOCH = UUID("d12b1566-e94b-4da2-921b-40d98424d31c")


@pytest.fixture
def probe():
    # patch.dict owns all test environment changes to avoid reintroducing
    # the synthetic DSN after this fixture restores the original settings.
    env = dict(HDVIA_QA_EXPECTED_HOST="qa.example.invalid", HDVIA_QA_EXPECTED_DATABASE="qa_test",
               HDVIA_QA_EXPECTED_EPOCH=str(EPOCH), VERCEL_ENV="qa", HDVIA_AUTOMATION_STOP="1",
               HDVIA_KNOWLEDGE_LEDGER_BACKEND="postgres", HDVIA_TASK_CHECKPOINT_BACKEND="postgres",
               HDVIA_UNIFIED_PREVIEW_SHA="a"*40, HDVIA_QA_EXPECTED_WORKER_ROLE="readonly_probe",
               HDVIA_QA_KNOWLEDGE_DATABASE_URL="sensitive-placeholder",
               HDVIA_QA_EXPECTED_REVOKED_INVENTORY_SHA256="b"*64)
    with patch.dict(os.environ, env, clear=True), patch.object(p, "checkout_matches", return_value=True) as git, \
            patch.object(p, "checkout_tree", return_value="c" * 40), \
            patch.object(p,"configured_postgres") as db, patch.object(p,"require_worker_permissions") as role, \
            patch.object(p,"inspect_worker") as inspect:
        db.return_value._driver.conninfo.conninfo_to_dict.return_value = dict(
            host="qa.example.invalid", dbname="qa_test", user="readonly_probe", sslmode="require")
        inspect.return_value = dict(schema_present=True, checkpoint_read=True, ledger_preflight_pass=True,
            alignment=dict(expected_records=2, current_records=2, expected_public_records=1,
                           current_public_records=1, exact_expected=2, all_expected_exact=True,
                           outside_baseline_revoked_sha256="b"*64))
        db.return_value.scoped_version.return_value = (EPOCH, 42)
        yield git,db,role,inspect


@pytest.mark.parametrize("key,val", [
    ("VERCEL_ENV","production"),("VERCEL_ENV","preview"),("HDVIA_AUTOMATION_STOP","0"),
    ("HDVIA_UNIFIED_PREVIEW_SHA","abc"),("HDVIA_QA_EXPECTED_WORKER_ROLE",""),
    ("HDVIA_KNOWLEDGE_LEDGER_BACKEND","file"),("HDVIA_TASK_CHECKPOINT_BACKEND","file"),
    ("HDVIA_PRODUCTION_KNOWLEDGE_READ_URL","private"),("HDVIA_PREVIEW_DATABASE_URL","private"),
    ("HDVIA_QA_KNOWLEDGE_DATABASE_URL","")])
def test_fail_before_connect(probe,key,val):
    original = os.environ.get("HDVIA_AUTOMATION_STOP")
    settings = {**os.environ, key: val}
    with patch.object(p, "os", SimpleNamespace(environ=settings)):
        assert p.inspect_stopped(".")["state"]=="HOLD"
    assert os.environ.get("HDVIA_AUTOMATION_STOP") == original == "1"
    probe[1].assert_not_called()


def test_wrong_checkout(probe):
    probe[0].return_value=False
    assert p.inspect_stopped(".")["stage"]=="checkout"
    probe[1].assert_not_called()


@pytest.mark.parametrize("k,v",[("all_expected_exact", False),("current_public_records",0),
    ("expected_public_records",0),("exact_expected",1),("current_records",None)])
def test_inventory_hold(probe,k,v):
    probe[3].return_value["alignment"][k]=v
    assert p.inspect_stopped(".")["state"]=="HOLD"


@pytest.mark.parametrize("index",[0,1,2,3])
def test_redaction(probe,index):
    probe[index].side_effect=RuntimeError("sensitive-placeholder")
    r=p.inspect_stopped(".")
    assert r["state"]=="HOLD" and "sensitive-placeholder" not in str(r)


def test_checkout_changed(probe):
    probe[0].side_effect=[True,False]
    assert p.inspect_stopped(".")["state"]=="HOLD"


def test_not_release(probe):
    r=p.inspect_stopped(".")
    assert r["state"]=="INVENTORY_MATCH_ONLY" and r["web_acceptance"]=="PENDING"
    assert not any(r[k] for k in ("execution_authorized","publication_authorized","deployment_authorized"))
    probe[2].assert_called_once_with(probe[1].return_value,expected_role="readonly_probe")
    assert probe[3].call_args.args[-1]=="a"*40


@pytest.mark.parametrize("new",[(EPOCH,43),("other",42),None])
def test_changed_generation_or_epoch(probe, new):
    probe[1].return_value.scoped_version.side_effect = [(EPOCH,42),new]
    result = p.inspect_stopped(".")
    assert result["stage"]=="recheck" and result["state"]=="HOLD"


def test_valid_technical_checkout(tmp_path):
    import subprocess
    def git(*args):
        return subprocess.check_output(["git",*args],cwd=tmp_path,text=True).strip()
    git("init","-q")
    git("-c","user.name=QA","-c","user.email=example@example.invalid",
        "commit","--allow-empty","-m","technical fixture")
    sha=git("rev-parse","HEAD")
    assert p.checkout_matches(tmp_path, sha)
    assert not p.checkout_matches(tmp_path, "0"*40)
    (tmp_path/"unexpected").write_text("changed")
    assert not p.checkout_matches(tmp_path,sha)


@pytest.mark.parametrize("bad", ["", "invalid", str(UUID(int=0))])
def test_missing_or_invalid_reviewed_epoch(probe, bad):
    os.environ["HDVIA_QA_EXPECTED_EPOCH"] = bad
    assert p.inspect_stopped(".")["state"] == "HOLD"
    probe[1].assert_not_called()


@pytest.mark.parametrize("version", [(UUID(int=1), 42), (EPOCH, -1), (EPOCH, True)])
def test_reject_unreviewed_version_before_snapshot(probe, version):
    probe[1].return_value.scoped_version.return_value = version
    report = p.inspect_stopped(".")
    assert report["state"] == "HOLD" and report["stage"] == "ledger_version"
    assert str(EPOCH) not in str(report)
    probe[3].assert_not_called()


def test_impossible_public_total(probe):
    probe[3].return_value["alignment"]["current_public_records"] = 3
    assert p.inspect_stopped(".")["state"] == "HOLD"


@pytest.mark.parametrize("sha", ["", "b"*40])
def test_github_run_must_match_checkout(probe, sha):
    os.environ.update(GITHUB_ACTIONS="true", GITHUB_SHA=sha)
    assert p.inspect_stopped(".")["state"] == "HOLD"
    probe[1].assert_not_called()


@pytest.mark.parametrize("field,value", [
    ("host", "other.example.invalid"), ("hostaddr", "192.0.2.1"),
    ("dbname", "other"), ("user", "other_role"), ("port", "5433"),
    ("service", "other"), ("options", "endpoint=other"), ("sslmode", "disable"),
])
def test_reject_target_before_database_access(probe, field, value):
    ledger = probe[1].return_value
    ledger._driver.conninfo.conninfo_to_dict.return_value[field] = value
    result = p.inspect_stopped(".")
    assert result["state"] == "HOLD" and result["stage"] == "target"
    assert "sensitive-placeholder" not in str(result)
    probe[2].assert_not_called()
    ledger.scoped_version.assert_not_called()
    probe[3].assert_not_called()


@pytest.mark.parametrize("key", ["PGHOSTADDR", "PGSERVICE", "PGOPTIONS", "PGPORT"])
def test_conflicting_defaults(probe, key):
    os.environ[key] = "other"
    assert p.inspect_stopped(".")["state"] == "HOLD"
    probe[2].assert_not_called()


@pytest.mark.parametrize("key", ["HDVIA_QA_EXPECTED_HOST", "HDVIA_QA_EXPECTED_DATABASE"])
def test_no_unreviewed_target(probe, key):
    del os.environ[key]
    assert key in p.inspect_stopped(".")["unmet"]
    probe[1].assert_not_called()


def test_driver_parses_without_connecting(probe):
    driver = pytest.importorskip("psycopg")
    from knowledge_ledger import PostgresKnowledgeLedger
    with patch.object(driver, "connect", side_effect=AssertionError) as connect:
        url = "postgresql://readonly_probe@qa.example.invalid:5432/qa_test?sslmode=require"
        assert p.target_matches(PostgresKnowledgeLedger(url), os.environ)
        for suffix in ("&host=other.invalid", "&dbname=other", "&user=other", "&sslmode=disable"):
            assert not p.target_matches(PostgresKnowledgeLedger(url + suffix), os.environ)
        connect.assert_not_called()


def test_selfqa_stays_held_without_preflight(probe):
    probe[3].return_value["ledger_preflight_pass"] = False
    with patch.object(p, "score_stopped_qa") as score:
        result = p.inspect_stopped(".", selfqa=True)
    score.assert_not_called()
    assert result["state"] == "HOLD" and "selfqa" not in result


def test_selfqa_discards_results_when_the_ledger_changes(probe):
    probe[1].return_value.scoped_version.side_effect = [(EPOCH, 42), (EPOCH, 43)]
    with patch.object(p, "score_stopped_qa", return_value={"content": {"passed": 300}}) as score:
        result = p.inspect_stopped(".", selfqa=True)
    ledger, store, sha, tree = score.call_args.args
    assert ledger is probe[1].return_value and store._ledger is ledger and sha == "a" * 40
    assert tree == "c" * 40
    assert result["state"] == "HOLD" and result["stage"] == "recheck" and "selfqa" not in result


def test_selfqa_scores_the_fixed_catalog_on_one_snapshot(probe, monkeypatch, tmp_path):
    import json
    import knowledge_layer
    import knowledge_sync_engine
    from test_knowledge_publication_regressions import reviewed_claim

    ledger = probe[1].return_value
    row = reviewed_claim(entity_id="dst:hue", entity="Huế", publication_authorized=True,
                         publication_status="APPROVED_FOR_PUBLICATION")
    ledger.snapshot.return_value = (json.dumps(row),)
    monkeypatch.setattr(knowledge_layer, "configured_postgres", lambda: ledger)
    selection = knowledge_sync_engine.confirm_cognition_selection
    with patch.object(p.PostgresTaskCheckpoints, "current_many", return_value={}) as dispatch, \
            patch.object(p.PostgresTaskCheckpoints, "append", side_effect=AssertionError) as append, \
            patch.object(knowledge_sync_engine, "confirm_cognition_selection", wraps=selection) as confirm:
        result = p.inspect_stopped(".", selfqa=True)
    assert dispatch.call_count == 2
    assert confirm.call_count > 0
    append.assert_not_called()
    assert result["state"] == "QA_DIAGNOSTIC_ONLY", result
    score = result["selfqa"]
    assert score["execution"]["executed"] == 300 and not score["execution"]["errors"]
    assert score["ledger_states"]["QA_LEDGER_AVAILABLE"] > 0
    assert sum(score["ledger_states"].values()) == 300
    assert len(score["cases"]) == 300 and len(score["references"]) == 15
    assert all("answer" not in case and "question" not in case for case in score["cases"])
    assert result["web_acceptance"] == "PENDING" and result["deployment_authorized"] is False
    # Run an actual scored snapshot through the same verifier used by the admin.
    # All data and the key in this test are synthetic and local to the test.
    from qa.acceptance_board import readiness
    from qa import selfqa_quality_gate as gate
    from release_integrity_signature import manifest, sign_manifest
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
    folder = tmp_path / "board" / "quality"
    folder.mkdir(parents=True)
    key = Ed25519PrivateKey.generate()
    public = tmp_path / "public.pem"
    public.write_bytes(key.public_key().public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo))
    raw = json.dumps(result).encode()
    envelope = manifest("a" * 40, {gate.ARTIFACT: raw})
    (folder / gate.ARTIFACT).write_bytes(raw)
    (folder / "manifest.json").write_text(json.dumps(envelope))
    (folder / "signature.hex").write_text(sign_manifest(envelope, key))
    pin = tmp_path / "approval.json"
    pin.write_text(json.dumps(dict(candidate_sha="a"*40, candidate_tree="c"*40, generation=42,
                                   target_sha256=p.target_fingerprint(os.environ, (EPOCH, 42)),
                                   content_sha256=score["content_receipt"]["content_sha256"],
                                   evaluation=gate.evaluation_identity())))
    settings = {"HDVIA_QA_APPROVED_RESULT_FILE": str(pin), "HDVIA_QA_BOARD_DIRECTORY": str(folder.parent),
                "HDVIA_QA_BOARD_PUBLIC_KEY_FILE": str(public)}
    quality = gate.selected_result(settings)
    assert quality["state"] == "BELOW_QUALITY_GATE" and quality["scorecard"] == score["scorecard"]
    ui = readiness(settings, "a" * 40)
    assert ui["quality_state"] == quality["state"] and ui["scorecard"]["content"] == quality["passed"]
    assert ui["quality_identity"]["content_sha256"] == quality["content_sha256"]
    assert not ui["release_authorized"]
    ledger.snapshot.assert_called_once()
    with knowledge_layer.knowledge_read_scope():
        assert knowledge_layer.request_knowledge_diagnostic()["state"] == "NOT_REQUESTED"
        knowledge_layer.load_typed_claims()
    assert ledger.snapshot.call_count == 2


def test_selfqa_discards_results_when_dispatch_changes(probe, monkeypatch):
    import json
    import knowledge_layer
    from test_knowledge_publication_regressions import reviewed_claim

    ledger = probe[1].return_value
    ledger.snapshot.return_value = (json.dumps(reviewed_claim()),)
    monkeypatch.setattr(knowledge_layer, "configured_postgres", lambda: ledger)
    with patch("qa.frozen_answer_scope.dispatch_snapshot", side_effect=[{}, {"changed": {}}]):
        result = p.inspect_stopped(".", selfqa=True)
    assert result["state"] == "HOLD" and result["stage"] == "selfqa" and "selfqa" not in result


def test_diagnostic_cli_succeeds_with_quality_failures(probe, capsys, monkeypatch):
    import json
    import sys

    monkeypatch.setattr(sys, "argv", ["qa.reviewed_qa_preflight", "--selfqa"])
    score = {"content": {"passed": 92, "evaluated": 300,
                         "gate_failures": ["QUESTION_GATE", "unesco-948:EVIDENCE_GAP"]}}
    with patch.object(p, "score_stopped_qa", return_value=score):
        assert p.main() == 0
    report = json.loads(capsys.readouterr().out)
    assert report["state"] == "QA_DIAGNOSTIC_ONLY"
    assert report["selfqa"]["content"] == score["content"]
    assert report["web_acceptance"] == "PENDING"


def test_stopped_qa_selects_typed_references_without_enabling_recovery(probe, monkeypatch):
    import json
    import answer_recovery
    import knowledge_layer
    from conversation_engine import ConversationIntelligenceEngine
    from qa.frozen_answer_scope import stopped_review_scope
    from qa.release_reference_cases import CASES
    from self_qa_loop import UNESCO_INSCRIPTION_CASES
    from task_checkpoint_store import PostgresTaskCheckpoints
    from test_knowledge_publication_regressions import reviewed_claim

    ledger = probe[1].return_value
    monkeypatch.setattr(knowledge_layer, "configured_postgres", lambda: ledger)
    monkeypatch.setattr(answer_recovery, "_enabled", lambda: False)
    name, year, url, question = UNESCO_INSCRIPTION_CASES["unesco-948"]
    entity = "rec:a88e364283ff0feb5bd6"
    record = reviewed_claim(
        knowledge_id="whc:unesco-948:inscription", entity_id=entity, entity=name,
        heritage_subject=name, topic_id="topic:16/inscription", domain="HERITAGE_INSCRIPTION",
        question=question, value=f"{name} được UNESCO ghi danh năm {year}.",
        publication_authorized=True, publication_status="APPROVED_FOR_PUBLICATION",
        sources=[url], provenance=[dict(source="Fixture", url=url, locator="Date of Inscription")])
    case = CASES["coastal-community-evidence"]
    coastal = reviewed_claim(
        knowledge_id="qa:coastal", entity_id="dst:da-nang", entity="Đà Nẵng",
        topic_id="topic:17", domain="PEOPLE", question=case.question,
        publication_authorized=True, publication_status="APPROVED_FOR_PUBLICATION")
    engine = ConversationIntelligenceEngine()
    with patch.object(PostgresTaskCheckpoints, "current_many", return_value={}):
        for change in ({}, {"entity_id": "dst:hue"}, {"entity": "Huế"}, {"topic_id": "topic:27"},
                       {"status": "REVOKED"}, {"status": "EXPIRED"}, {"sources": []}):
            ledger.snapshot.return_value = tuple(map(json.dumps, [record | change, coastal]))
            with stopped_review_scope(ledger, PostgresTaskCheckpoints(ledger)):
                observed = engine.answer(question, allow_inline_research=False)
                if change:
                    assert not observed["knowledge_evidence"], change
                else:
                    assert observed["data_status"] == "VERIFIED"
                    assert observed["knowledge_evidence"][0]["claim_ids"] == [record["knowledge_id"]]
                    assert engine.answer(case.question, allow_inline_research=False)["data_status"] == "VERIFIED"
                    for invalid in (question.replace(name, "Hội An"),
                                    question.replace(name, name + " ở Huế"),
                                    question.replace("được UNESCO", "chưa được UNESCO"),
                                    f"{name} được xây dựng năm nào?"):
                        assert not engine.answer(invalid, allow_inline_research=False)["knowledge_evidence"]
    assert os.environ["HDVIA_AUTOMATION_STOP"] == "1"


@pytest.mark.parametrize("configured", ["", "malformed"])
def test_no_versioned_revocation_baseline_holds_before_connection(probe, configured):
    os.environ["HDVIA_QA_EXPECTED_REVOKED_INVENTORY_SHA256"] = configured
    assert "HDVIA_QA_EXPECTED_REVOKED_INVENTORY_SHA256" in p.inspect_stopped(".")["unmet"]
    probe[1].assert_not_called()


@pytest.mark.parametrize("variation,reason", [
    ("I01", None),
    ("I02", None),
    ("I03", "COUNT_HOLD"),
    ("I04", "COUNT_HOLD"),
    ("I14", "COUNT_HOLD"),
    ("I19", "REVOKED_INVENTORY_MISMATCH"),
    ("I20", "REVOKED_INVENTORY_MISMATCH"),
    ("revision", "REVOKED_INVENTORY_MISMATCH"),
    ("status", "REVOKED_INVENTORY_MISMATCH"),
    ("sources", "REVOKED_INVENTORY_MISMATCH"),
    ("new-revocation", "REVOKED_INVENTORY_MISMATCH"),
    ("generation", "REVOKED_INVENTORY_MISMATCH"),
])
def test_preserves_revocations_after_issue64(probe, tmp_path, monkeypatch, variation, reason):
    from qa import preview_unified_preflight as preview
    from qa.checkpoint_transition import LEGACY_SHA, TRANSITION_KEY
    from qa.unified_learning_handoff import _digest
    from qa.unified_review_feedback import HANDOFF_KEY
    from knowledge_integrity import content_digest, record_bytes
    from test_knowledge_publication_regressions import reviewed_claim

    def claim(suffix, **fields):
        return reviewed_claim(knowledge_id=f"qa:inventory:{suffix}", **fields)

    baseline = [claim("A"), claim("B")]
    revoked = claim("R", revision=2, status="REVOKED")
    pending = claim("P", status="PENDING_REVIEW")
    generation = 43 if variation == "generation" else 42
    current = {
        "I02": [revoked, *reversed(baseline)],
        "I03": [*baseline, revoked, claim("X")],
        "I04": [*baseline, revoked, *(claim(i) for i in "XYWZ")],
        "I14": [*baseline, revoked, revoked],
        "I19": baseline,
        "I20": [*baseline, pending],
        "revision": [*baseline, {**revoked, "revision": 3}],
        "status": [*baseline, {**revoked, "status": "PENDING_REVIEW"}],
        "sources": [*baseline, {**revoked, "sources": ["https://example.invalid/replacement"]}],
        "new-revocation": [*baseline, revoked, claim("S", status="REVOKED")],
    }.get(variation, [*baseline, revoked])
    sha = os.environ["HDVIA_UNIFIED_PREVIEW_SHA"]
    expected = content_digest(record_bytes({
        "schema": "hdvia-qa-revoked-inventory-v1",
        "candidate_sha": sha,
        "epoch": str(EPOCH),
        "generation": 42,
        "records": [{"knowledge_id": revoked["knowledge_id"], "revision": 2,
                     "status": "REVOKED", "content_sha256": content_digest(record_bytes(revoked))}],
    }))
    os.environ["HDVIA_QA_EXPECTED_REVOKED_INVENTORY_SHA256"] = expected

    warehouse = tmp_path / "data" / "warehouse"
    warehouse.mkdir(parents=True)
    (warehouse / "typed_knowledge_seed_v3.json").write_text('{"records":[]}', encoding="utf-8")
    historical_ledger = record_bytes(baseline[1]) + b"\n"
    historical_payloads = {
        "typed_knowledge_seed_v3.json": record_bytes({"records": [baseline[0]]}),
        "validated_knowledge.jsonl": historical_ledger,
        "validated_knowledge.jsonl.sha256": content_digest(historical_ledger).encode("ascii"),
    }

    def git_show(args, **options):
        assert args[:2] == ["git", "show"]
        path = f"{LEGACY_SHA}:data/warehouse/"
        assert args[2].startswith(path)
        return historical_payloads[args[2].removeprefix(path)]

    monkeypatch.setattr(p.subprocess, "check_output", git_show)
    handoff = {"target_sha": sha, "handoff_revision": 2}
    store = Mock()
    checkpoints = {
        HANDOFF_KEY: {"revision": 2, "payload": handoff},
        TRANSITION_KEY: {
            "revision": 1,
            "payload": {"old_sha": LEGACY_SHA, "old_review_revision": 1,
                        "handoff_revision": 2, "target_sha": sha, "handoff_digest": _digest(handoff),
                        "inventory_digest": "f" * 64, "publication_authorized": False},
        },
    }
    store.current.side_effect = lambda key, **_: checkpoints.get(key)
    monkeypatch.setattr(p, "PostgresTaskCheckpoints", lambda _: store)
    monkeypatch.setattr(preview, "assess", lambda *_, **__: {
        "schema_present": True, "missing_relations": [], "missing_functions": [],
    })
    probe[3].side_effect = preview.inspect_worker
    ledger = probe[1].return_value
    ledger._connect.return_value = MagicMock()
    ledger.scoped_version.return_value = (EPOCH, generation)
    ledger.snapshot.return_value = tuple(json.dumps(r) for r in current)
    with patch.object(p, "score_stopped_qa", return_value={"content": {"passed": 77}}) as score:
        report = p.inspect_stopped(tmp_path, selfqa=True)
    ledger.snapshot.assert_called_once()
    store.append.assert_not_called()
    if reason is None:
        assert report["state"] == "QA_DIAGNOSTIC_ONLY"
        score.assert_called_once()
    else:
        assert report["state"] == "HOLD"
        if reason != "COUNT_HOLD":
            assert report["reason"] == reason
        score.assert_not_called()
    assert expected not in str(report)


@pytest.mark.parametrize("key,other", [
    ("HDVIA_QA_EXPECTED_HOST", "qa-b.example.invalid"),
    ("HDVIA_QA_EXPECTED_DATABASE", "another_db"),
    ("HDVIA_QA_EXPECTED_WORKER_ROLE", "other_reader"),
    ("HDVIA_QA_EXPECTED_REVOKED_INVENTORY_SHA256", "f"*64),
])
def test_stopped_result_binds_approved_target_without_publishing_identifiers(probe, key, other):
    env = dict(os.environ)
    code = p.target_fingerprint(env, (EPOCH, 42))
    assert code != p.target_fingerprint(dict(env, **{key: other}), (EPOCH, 42))
    assert code != p.target_fingerprint(env, (UUID(int=1), 42))
    assert code != p.target_fingerprint(env, (EPOCH, 43))
    with patch.object(p, "score_stopped_qa", return_value={"content": {"passed": 0}}):
        report = p.inspect_stopped(".", selfqa=True)
    assert report["target_sha256"] == code
    assert all(name not in json.dumps(report) for name in (str(EPOCH), env[key], "sensitive-placeholder"))


@pytest.mark.parametrize("key,other", [
    ("HDVIA_PRODUCTION_LEDGER_READ", "1"),
    ("HDVIA_QA_EXPECTED_REVOKED_INVENTORY_SHA256", "f"*64),
    ("HDVIA_UNIFIED_PREVIEW_SHA", "e"*40),
    ("HDVIA_QA_EXPECTED_HOST", "another.example.invalid"),
])
def test_scope_changed_during_scoring_discarded(probe, key, other):
    def drift(*args):
        os.environ[key] = other
        return {"content": {"passed": 300}}
    with patch.object(p, "score_stopped_qa", side_effect=drift):
        result = p.inspect_stopped(".", selfqa=True)
    assert result["state"] == "HOLD" and "selfqa" not in result and "target_sha256" not in result


@pytest.mark.parametrize("key,other", [
    ("HDVIA_KNOWLEDGE_LEDGER_BACKEND", "file"), ("HDVIA_TASK_CHECKPOINT_BACKEND", "file"),
    ("VERCEL_ENV", "production"), ("HDVIA_QA_KNOWLEDGE_DATABASE_URL", "another-connection"),
    ("DATABASE_URL", "unrelated-connection"), ("GITHUB_SHA", "b"*40),
])
def test_qa_context_must_survive_inventory_and_scoring(probe, key, other):
    def drift(*args):
        os.environ[key] = other
        return {"content": {"passed": 210}}
    os.environ.update(GITHUB_ACTIONS="true", GITHUB_SHA="a"*40)
    with patch.object(p, "score_stopped_qa", side_effect=drift):
        result = p.inspect_stopped(".", selfqa=True)
    assert result["state"] == "HOLD" and "selfqa" not in result
    assert "connection" not in json.dumps(result)


def test_scope_drift_before_snapshot_prevents_scoring(probe):
    checked = probe[3].return_value
    def drift(*args, **kwargs):
        os.environ["HDVIA_QA_EXPECTED_DATABASE"] = "changed"
        return checked
    probe[3].side_effect = drift
    with patch.object(p, "score_stopped_qa") as score:
        assert p.inspect_stopped(".", selfqa=True)["state"] == "HOLD"
    score.assert_not_called()


@pytest.fixture
def successor(probe, tmp_path, monkeypatch):
    from qa import preview_unified_preflight as pre
    from qa.checkpoint_transition import LEGACY_SHA, TRANSITION_KEY, HANDOFF_KEY, REVIEW_KEY
    from qa.unified_learning_handoff import _digest

    os.environ.update(HDVIA_QA_DIAGNOSTIC_SHA="c"*40, HDVIA_QA_CARRYOVER_INVENTORY_SHA256="d"*64)
    anchor = os.environ["HDVIA_UNIFIED_PREVIEW_SHA"]
    wh = tmp_path / "data" / "warehouse"
    wh.mkdir(parents=True)
    (wh / "typed_knowledge_seed_v3.json").write_text('{"records":[]}')
    catalog = {"target_sha": anchor, "handoff_revision": 2}
    held = {
        HANDOFF_KEY: {"revision": 2, "payload": catalog},
        REVIEW_KEY: {"revision": 1, "payload": {"target_sha": LEGACY_SHA}},
        TRANSITION_KEY: {"revision": 1, "payload": dict(target_sha=anchor, old_sha=LEGACY_SHA,
            old_review_revision=1, handoff_revision=2, handoff_digest=_digest(catalog),
            inventory_digest="d"*64, publication_authorized=False)},
    }
    store = Mock()
    store.current.side_effect = lambda key, **_: held.get(key)
    monkeypatch.setattr(p, "PostgresTaskCheckpoints", lambda ledger: store)
    monkeypatch.setattr(p, "_descendant", Mock(return_value=True))
    monkeypatch.setattr(pre, "_inspect_history", Mock(return_value=probe[3].return_value))
    monkeypatch.setattr(p, "score_stopped_qa", Mock(return_value={"content": {"passed": 0}}))
    return held, store, tmp_path


def test_separate_read_only_sha_never_retargets_worker(successor, probe):
    from qa import preview_unified_preflight as pre
    held, store, root = successor
    original = json.dumps(held)
    os.environ.update(GITHUB_ACTIONS="true", GITHUB_SHA="c"*40)
    result = p.inspect_stopped(root, selfqa=True)
    assert result["state"] == "QA_DIAGNOSTIC_ONLY"
    assert result["candidate_sha"] == "c"*40 and result["carryover_sha"] == "a"*40
    assert not any(result[k] for k in ("execution_authorized", "publication_authorized", "deployment_authorized"))
    assert "d"*64 not in json.dumps(result)
    pre._inspect_history.assert_called_once_with(root, probe[1].return_value, revocation_scope=("c"*40, (EPOCH, 42)))
    p.score_stopped_qa.assert_called_once_with(probe[1].return_value, store, "c"*40, "c"*40)
    with pytest.raises(pre.CarryoverRequired):
        pre.inspect_worker(root, probe[1].return_value, store, "c"*40)
    assert original == json.dumps(held)
    store.append.assert_not_called()


def test_successor_rejects_a_revocation_receipt_for_another_sha(successor, probe):
    root = successor[2]
    probe[3].return_value["alignment"]["outside_baseline_revoked_sha256"] = "e"*64
    result = p.inspect_stopped(root, selfqa=True)
    assert result["state"] == "HOLD" and result["reason"] == "REVOKED_INVENTORY_MISMATCH"
    p.score_stopped_qa.assert_not_called()


@pytest.mark.parametrize("key,value", [
    (p.DIAGNOSTIC_SHA, None), (p.CARRYOVER_DIGEST, None), (p.CARRYOVER_DIGEST, ""),
    (p.DIAGNOSTIC_SHA, "a"*40), (p.DIAGNOSTIC_SHA, "origin/new"), ("GITHUB_SHA", "a"*40),
    ("HDVIA_UNIFIED_PREVIEW_SHA", "bad"), ("HDVIA_AUTOMATION_STOP", "0")
])
def test_missing_or_malformed_successor_pins_hold_before_reader(successor, probe, key, value):
    env = {**os.environ, "GITHUB_ACTIONS": "true", "GITHUB_SHA": "c"*40}
    if value is None:
        env.pop(key)
    else:
        env[key] = value
    with patch.object(p, "os", SimpleNamespace(environ=env)):
        result = p.inspect_stopped(successor[2], selfqa=True)
    assert result["state"] == "HOLD"
    probe[1].assert_not_called()
    p.score_stopped_qa.assert_not_called()


@pytest.mark.parametrize("fault", ["branch", "digest", "catalog", "review", "marker", "restored", "publication"])
def test_descendant_requires_an_intact_frozen_anchor(successor, probe, fault):
    from qa.checkpoint_transition import HANDOFF_KEY, TRANSITION_KEY, REVIEW_KEY
    from qa import preview_unified_preflight as pre
    held, store, root = successor
    if fault == "branch":
        p._descendant.return_value = False
    if fault == "digest":
        os.environ[p.CARRYOVER_DIGEST] = "e"*64
    if fault == "catalog":
        held[HANDOFF_KEY]["revision"] = 3
    if fault == "review":
        held[REVIEW_KEY]["revision"] = 2
    if fault == "marker":
        held.pop(TRANSITION_KEY)
    if fault == "restored":
        (root / "data/warehouse/validated_knowledge.jsonl").touch()
    if fault == "publication":
        held[TRANSITION_KEY]["payload"]["publication_authorized"] = True
    assert p.inspect_stopped(root, selfqa=True)["state"] == "HOLD"
    if fault == "branch":
        probe[1].assert_not_called()
    pre._inspect_history.assert_not_called()
    p.score_stopped_qa.assert_not_called()
    store.append.assert_not_called()


@pytest.mark.parametrize("key", [p.DIAGNOSTIC_SHA, p.CARRYOVER_DIGEST, "HDVIA_UNIFIED_PREVIEW_SHA", "marker"])
def test_descendant_drift_discards_score(successor, key):
    from qa.checkpoint_transition import TRANSITION_KEY
    held, store, root = successor

    def change(*args):
        if key == "marker":
            held[TRANSITION_KEY]["payload"]["inventory_digest"] = "e"*64
        else:
            old = p.target_fingerprint(os.environ, (EPOCH, 42))
            os.environ[key] = "f"*len(os.environ[key])
            assert p.target_fingerprint(os.environ, (EPOCH, 42)) != old
        return {"content": {"passed": 300}}

    p.score_stopped_qa.side_effect = change
    result = p.inspect_stopped(root, selfqa=True)
    assert result["state"] == "HOLD" and "selfqa" not in result and "target_sha256" not in result
    p.score_stopped_qa.assert_called_once()
    store.append.assert_not_called()


def test_successor_ancestry_requires_a_strict_descendant(tmp_path):
    import subprocess
    def git(*args):
        return subprocess.check_output(["git", "-c", "user.name=QA", "-c", "user.email=qa@example.invalid",
                                        *args], cwd=tmp_path, text=True).strip()
    git("init", "-q")
    git("commit", "--allow-empty", "-m", "base")
    anchor = git("rev-parse", "HEAD")
    git("commit", "--allow-empty", "-m", "next")
    candidate = git("rev-parse", "HEAD")
    assert p._descendant(tmp_path, anchor, candidate)
    assert not p._descendant(tmp_path, candidate, anchor)
    assert not p._descendant(tmp_path, anchor, anchor)
    assert not p._descendant(tmp_path, "f"*40, candidate)
