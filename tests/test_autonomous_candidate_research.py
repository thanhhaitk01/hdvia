import pytest
import json

from autonomous_learning_loop import discover_entities
from entity_capability_engine import EntityCapabilityEngine
from internet_acquisition_pipeline import run as run_pipeline
from question_brain import DOMAINS, QuestionBrain
from source_registry import DOMAIN_MAP
from source_independence_engine import SourceIndependenceEngine
from source_registry import source_keys_for
from verification_policy_engine import VerificationPolicyEngine


def test_poi_candidates_enter_research_queue_without_name_dedup(tmp_path, monkeypatch):
    import autonomous_learning_loop as loop
    monkeypatch.setattr(loop, "BASE", tmp_path)
    path = tmp_path / "data" / "warehouse" / "poi_name_candidates_v1.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({
        "candidates": [
            {"candidate_id": "poi:a", "canonical_name_candidate": "Đền An",
             "candidate_status": "PENDING_ENTITY_RESOLUTION",
             "identity_resolution_status": "UNRESOLVED",
             "primary_place_type_id": "place_type:rel:03"},
            {"candidate_id": "poi:b", "canonical_name_candidate": "Đền An",
             "candidate_status": "PENDING_ENTITY_RESOLUTION",
             "identity_resolution_status": "UNRESOLVED",
             "primary_place_type_id": None},
            {"candidate_id": "poi:hold", "canonical_name_candidate": "Địa điểm đang giữ",
             "candidate_status": "HOLD_NAME_IDENTITY_MISMATCH",
             "identity_resolution_status": "HOLD_NAME_IDENTITY_MISMATCH"}
        ]
    }), encoding="utf-8")
    rows = discover_entities()
    by_id = {row["entity_id"]: row for row in rows}
    assert "poi:a" in by_id and "poi:b" in by_id
    assert by_id["poi:a"]["entity_type"] == "RELIGIOUS_SITE"
    assert by_id["poi:a"]["research_domains"] == [
        "GEOGRAPHY", "HISTORY", "CULTURE", "FESTIVAL", "FOOD"
    ]
    assert "poi:hold" not in by_id


def test_question_brain_keeps_belief_topics_inside_culture_domain():
    entity = {
        "entity_id": "poi:temple-1",
        "candidate_id": "poi:temple-1",
        "name": "Chùa Minh An",
        "entity_type": "RELIGIOUS_SITE",
    }
    rows = QuestionBrain().generate(entity, domains=["CULTURE"])
    assert rows
    assert all(row["domain"] == "CULTURE" for row in rows)
    assert any("tín ngưỡng" in row["question"].lower() for row in rows)
    assert all(row["candidate_id"] == "poi:temple-1" for row in rows)


def test_research_contract_has_only_six_approved_domains():
    from verification_policy_engine import VerificationPolicyEngine
    policy = json.loads((__import__("pathlib").Path(__file__).resolve().parents[1] / "data" / "acquisition" / "autonomous_research_policy_v1.json").read_text(encoding="utf-8"))
    expected = {"GEOGRAPHY", "HISTORY", "CULTURE", "FESTIVAL", "FOOD"}
    assert set(policy["research_domains"]) == expected
    assert set(policy["independent_source_policy"]["domains"]) == expected
    assert set(DOMAINS).isdisjoint({"RELIGION_BELIEF"})
    assert "RELIGION_BELIEF" not in VerificationPolicyEngine.POLICIES
    assert "RELIGION_BELIEF" not in DOMAIN_MAP


def test_wikipedia_and_wikivoyage_are_not_independent_families():
    engine = SourceIndependenceEngine()
    result = engine.assess([
        {"source": "wikipedia"},
        {"source": "wikivoyage"},
        {"source": "wikidata"},
    ])
    assert result["independent_source_families"] == 1


@pytest.mark.usefixtures("model_research_stop")
def test_candidate_claim_is_held_until_identity_and_curator_approval():
    class Collector:
        def collect(self, task, limit=5):
            return {"sources": [], "observations": []}

    class Validation:
        def validate_observations(self, observations):
            return {"ok": True}

    class Evidence:
        def assess(self, observations, domain):
            return {
                "status": "VERIFIED", "confidence": .95, "selected": {"value": "claim"},
                "evidence": [{"source": "wikipedia", "value": "claim"}]
            }

    class Promoter:
        called = False
        def promote(self, task, evidence):
            self.called = True
            return {"promoted": True}

    promoter = Promoter()
    result = run_pipeline(
        {"task_id": "t1", "entity": "Chùa Minh An", "entity_id": "poi:1",
         "candidate_id": "poi:1", "identity_resolution_status": "UNRESOLVED",
         "domain": "CULTURE", "question": "Lịch sử là gì?"},
        Collector(), Validation(), Evidence(), promoter
    )
    assert result["evidence"]["status"] == "VERIFIED"
    assert result["promotion"]["reason"] == "HELD_FOR_IDENTITY_AND_CURATOR_REVIEW"
    assert promoter.called is False

def test_memory_brain_batches_task_persistence(tmp_path):
    import json
    from memory_brain import MemoryBrain
    memory = MemoryBrain(tmp_path)
    rows = memory.remember_tasks([
        {"task_id": "batch:1", "entity": "A", "question": "Q1"},
        {"task_id": "batch:2", "entity": "B", "question": "Q2"},
    ])
    assert len(rows) == 2
    saved = json.loads((tmp_path / "data" / "warehouse" / "autonomous_learning_memory.json").read_text())
    assert set(saved["tasks"]) >= {"batch:1", "batch:2"}


def test_completion_ledger_index_tracks_open_to_done(tmp_path):
    from research_completion_ledger import ResearchCompletionLedger
    ledger = ResearchCompletionLedger(tmp_path)
    task = {"entity_id": "poi:1", "entity": "Chùa A", "question": "Lịch sử?", "domain": "HISTORY"}
    ledger.mark(task, {"decision": "RESEARCH_AGAIN"}, {"status": "CANDIDATE"})
    assert ledger.is_completed(task) is False
    ledger.mark(task, {"decision": "DONE"}, {"status": "VERIFIED", "independent_sources": 2})
    assert ledger.is_completed(task) is True
    repeated = ledger.mark(task, {"decision": "DONE"}, {"status": "VERIFIED", "independent_sources": 2})
    assert repeated.get("idempotent") is True


def test_autonomous_research_memory_index_is_idempotent(tmp_path):
    import json
    from autonomous_learning_memory import AutonomousLearningMemory
    memory = AutonomousLearningMemory(tmp_path)
    task = {"entity_id": "poi:1", "candidate_id": "poi:1", "entity": "Chùa A",
            "question": "Lịch sử?", "domain": "HISTORY"}
    first = memory.remember(task, {"decision": "RESEARCH_AGAIN"}, {"status": "CANDIDATE"})
    second = memory.remember(task, {"decision": "DONE"}, {"status": "VERIFIED"})
    repeat = memory.remember(task, {"decision": "DONE"}, {"status": "VERIFIED"})
    assert first["memory_id"] != second["memory_id"]
    assert repeat.get("idempotent") is True
    rows = (tmp_path / "data" / "warehouse" / "research_memory.jsonl").read_text().splitlines()
    assert len(rows) == 2
    assert json.loads(rows[0])["candidate_id"] == "poi:1"

def test_verified_candidate_research_is_done_but_stays_curator_held():
    from research_result_evaluator import ResearchResultEvaluator
    result = ResearchResultEvaluator().evaluate(
        {"candidate_id": "poi:1"},
        {"status": "CANDIDATE_REVIEW"},
        []
    )
    assert result["decision"] == "DONE"
    assert result["reason"] == "RESEARCH_COMPLETE_HELD_FOR_CURATOR"


def test_completion_ledger_reopens_when_candidate_identity_changes(tmp_path):
    from research_completion_ledger import ResearchCompletionLedger
    ledger = ResearchCompletionLedger(tmp_path)
    task = {"entity_id": "poi:1", "candidate_id": "poi:1",
            "identity_resolution_status": "UNRESOLVED",
            "question": "Nguồn gốc?", "domain": "HISTORY"}
    ledger.mark(task, {"decision": "DONE"}, {"status": "CANDIDATE_REVIEW"})
    assert ledger.is_completed(task) is True
    resolved = {**task, "identity_resolution_status": "SAME_ENTITY_CONFIRMED"}
    assert ledger.is_completed(resolved) is False


@pytest.mark.usefixtures("model_research_stop")
def test_candidate_with_weak_evidence_is_not_marked_curator_ready():
    class Collector:
        def collect(self, task, limit=5):
            return {"sources": [], "observations": []}

    class Validation:
        def validate_observations(self, observations):
            return {"ok": True}

    class Evidence:
        def assess(self, observations, domain):
            return {"status": "CANDIDATE", "confidence": .6,
                    "selected": {"value": "one-source claim"}, "evidence": []}

    class Promoter:
        def promote(self, task, evidence):
            raise AssertionError("unverified candidate must not be promoted")

    result = run_pipeline(
        {"task_id": "t2", "entity": "Chùa Minh An", "entity_id": "poi:2",
         "candidate_id": "poi:2", "identity_resolution_status": "UNRESOLVED",
         "domain": "CULTURE", "question": "Lịch sử là gì?"},
        Collector(), Validation(), Evidence(), Promoter()
    )
    assert result["promotion"]["reason"] == "NOT_VERIFIED"
    assert result["state"] == "CANDIDATE"

def test_research_evidence_ledger_persists_compact_source_lineage(tmp_path):
    import json
    from research_evidence_ledger import ResearchEvidenceLedger
    ledger = ResearchEvidenceLedger(tmp_path)
    task = {"entity_id": "poi:1", "candidate_id": "poi:1", "entity": "Chùa A",
            "domain": "CULTURE", "question": "Nguồn gốc?"}
    observations = [{
        "source": "wikipedia", "source_url": "https://vi.wikipedia.org/w/api.php",
        "source_family": "wikimedia", "accessed_at": "2026-12-06T00:00:00Z",
        "confidence": .65, "value": {"title": "Chùa A", "extract": "Thông tin tham khảo",
                                     "large_unneeded_payload": "do-not-store"}
    }]
    first = ledger.record(task, observations, status="CANDIDATE_REVIEW")
    second = ledger.record(task, observations, status="CANDIDATE_REVIEW")
    assert first["written"] == 1
    assert second["skipped_existing"] == 1
    row = json.loads((tmp_path / "data" / "warehouse" / "research_evidence_candidates.jsonl").read_text().splitlines()[0])
    assert row["candidate_id"] == "poi:1"
    assert row["source_family"] == "wikimedia"
    assert row["publication_status"] == "NOT_PUBLISHED"
    assert "large_unneeded_payload" not in row["value_excerpt"]


def test_mediawiki_reference_compaction_preserves_review_pointers(tmp_path):
    import json
    from research_evidence_ledger import ResearchEvidenceLedger
    ledger = ResearchEvidenceLedger(tmp_path)
    task = {"entity_id": "poi:fixture", "entity": "Chùa A", "domain": "CULTURE",
            "question": "Nguồn gốc?"}
    data = {"query": {"search": [
        {"pageid": 123, "title": " Chùa A ", "snippet": "<b>Unverified</b>", "token": "private"},
        {"pageid": True, "title": "invalid"},
        {"pageid": -1, "title": "invalid"},
        {"pageid": 124, "title": " "},
        {"pageid": 125, "title": "x" * 400},
        {}, None, {"pageid": 126, "title": "Candidate"},
        {"pageid": 127, "title": "Outside bound"}
    ]}}
    obs = [{"source": "wikipedia", "source_family": "wikimedia", "value": data}]
    assert ledger.record(task, obs, status="UNVERIFIED")["written"] == 1
    assert ledger.record(task, obs, status="UNVERIFIED")["skipped_existing"] == 1
    row = json.loads(ledger.path.read_text().splitlines()[0])
    assert row["value_excerpt"] == {"query": {"search": [
        {"pageid": 123, "title": "Chùa A"}, {"pageid": 125, "title": "x"*300},
        {"pageid": 126, "title": "Candidate"}]}}
    assert row["evidence_status"] == "UNVERIFIED"
    assert row["publication_status"] == "NOT_PUBLISHED"
    assert ledger.compact_value({"query": {"search": [{"pageid": False}]}}) == {}
