"""Four strengthened functions reuse existing owners, no real knowledge or paid calls."""
import os
from unittest.mock import patch
import pytest
from cognitive_control import attach, metacognitive_state
from hdvia_automation_control import Ledger, task_inputs, execute, validate_resource_budget
from test_hdvia_automation_control import inputs
from hdvia_evolution_control import plan, compare_technology_trial
from vercel_process_routing import routing_report

def test_metacognition_runs_on_existing_answer_path():
    result = {"answer": "Thiếu dữ liệu", "data_status": "UNKNOWN"}
    audit = attach({}, "Thông tin lịch sử", "HISTORY", [], [], result)["cognitive_control"]
    state = audit["metacognition"]
    assert state["state"] == "EVIDENCE_GAP"
    assert "history" in state["missing_dimensions"]
    assert not state["truth_verified"] and not state["execution_authorized"]
    assert result == {"answer": "Thiếu dữ liệu", "data_status": "UNKNOWN"}

def test_metacognition_never_converts_coverage_to_truth():
    base = {"status": "COVERAGE_PRESENT", "requested": ["history"], "coverage_unknown": []}
    assert metacognitive_state(base)["state"] == "COVERAGE_PRESENT_UNVERIFIED"
    assert metacognitive_state({**base, "missing_subject_count": 1})["state"] == "SCOPE_UNCERTAIN"
    assert metacognitive_state({**base, "typed_review": {"conflict_count": 1}})["state"] == "CONFLICT"

@pytest.mark.parametrize("parallel", [False, True])
def test_resource_stop_during_work_preserves_uncommitted_checkpoint(tmp_path, parallel):
    ledger = Ledger(tmp_path / "control.sqlite")
    try:
        ledger.seed(task_inputs(*inputs(2)))
        def stop_after_start(*args):
            result = execute(*args)
            os.environ["HDVIA_AUTOMATION_STOP"] = "1"
            return result
        with patch.dict(os.environ, {"HDVIA_AUTOMATION_STOP": "0"}):
            with patch("hdvia_automation_control.execute", side_effect=stop_after_start):
                report = (ledger.parallel_cycle(max_starts=1, workers=1) if parallel
                          else ledger.cycle(max_starts=1))
            assert report["starts"] == 1 and report["checkpoint_delta"] == 0
            assert ledger.claim(100) is None
        assert ledger.stats()["checkpointed"] == 0
    finally:
        ledger.close()

@pytest.mark.parametrize("seconds", [float("nan"), float("inf"), True, 0, 121])
def test_invalid_resource_budgets(seconds):
    with pytest.raises(ValueError):
        validate_resource_budget(1, seconds)

def trial():
    baseline = {"sha": "a"*40, "suite_digest": "c"*64, "cases": 20,
                "passed": 18, "critical_failures": 0, "p95_ms": 100, "cost_microusd": 50}
    return {"baseline": baseline, "candidate": {**baseline, "sha": "b"*40, "passed": 19}}

def test_technology_comparison_only_recommends_review():
    pair = trial()
    result = plan("a"*40, technology_trial=pair)["technology_adaptation"]
    assert result["state"] == "INDEPENDENT_REVIEW_REQUIRED"
    assert not result["observations_verified"] and not result["integration_authorized"]
    pair["candidate"]["critical_failures"] = 1
    assert compare_technology_trial("a"*40, pair)["state"] == "HOLD_REGRESSION"
    pair["candidate"]["suite_digest"] = "d"*64
    with pytest.raises(ValueError):
        compare_technology_trial("a"*40, pair)

def test_supervision_does_not_confuse_local_tick_with_independent_monitor():
    env = {"VERCEL_ENV": "production", "HDVIA_NATIVE_CRON_ENABLED": "1", "CRON_SECRET": "x"*32}
    result = routing_report(env, {"state": "RECEIPT_PRESENT", "latest": {"slot": 10, "status":"WEATHER_COMPLETED", "weather_count":1, "weather_failed":0}}, clock=lambda:3000)
    review = result["supervision"]
    assert len(review["held_processes"]) == 7
    assert len(review["partial_processes"]) == 5
    assert len(review["plan_only_processes"]) == 2
    assert len(review["unobserved_processes"]) == 14
    assert review["accepted_process_count"] == 0
    assert not review["independent_monitor_verified"] and not review["clearance_authorized"]


def test_ten_technology_groups_preserve_ownership_and_hold_unverified_trials():
    from pathlib import Path
    from hdvia_process_registry import validate_technology_inventory,PROCESS_IDS,BRAIN_OWNERS,SUPPORT_OWNERS
    rows=validate_technology_inventory(Path(__file__).resolve().parents[1])
    assert [g["id"] for g in rows]==[f"{i:02}" for i in range(1,11)]
    owners=BRAIN_OWNERS|SUPPORT_OWNERS
    assert all(g["owner_file"]==owners[g["responsibility"]] and set(g["process_ids"])<=set(PROCESS_IDS)
               and g["pending_technology_trials"] and g["acceptance"]=="NOT_VERIFIED" for g in rows)
    assert all(not g[k] for g in rows for k in ("execution_authorized","data_acquisition_authorized",
        "provider_activation_authorized","integration_authorized","release_authorized"))
    review=plan("a"*40)["technology_review"]
    assert review==rows
    review[0]["process_ids"].clear()
    assert plan("a"*40)["technology_review"]==rows
    with pytest.raises(ValueError,match="Missing technology component"):
        validate_technology_inventory(Path("/nonexistent-qa-technology-fixture"))


def test_ordered_speech_drafts_preserve_paragraphs_without_audio():
    from guide_structure import speech_segment_drafts
    from xml.etree.ElementTree import fromstring
    paragraphs=[" ".join(["QA"]*15),"Mẫu & A"," ".join(["B"]*15)]
    result=speech_segment_drafts(paragraphs,max_units=20)
    assert len(result["segments"])==2
    assert [p.text for s in result["segments"] for p in fromstring(s["ssml"])]==paragraphs
    assert result==speech_segment_drafts(paragraphs,max_units=20)
    assert not result["audio_generated"] and not result["playback_authorized"]
    assert not result["streaming_verified"]
    with pytest.raises(ValueError):
        speech_segment_drafts([" ".join(["QA"]*21)],max_units=20)


def test_cognitive_stage_metrics_exclude_private_content():
    audit=attach({},"Private synthetic query","HISTORY",[],[],
                 {"answer":"Synthetic output","data_status":"UNKNOWN"})["cognitive_control"]
    metrics=audit["local_stage_metrics"]
    assert set(metrics["stages"])=={"scope_review","evidence_review","decision_review","advisory_review"}
    assert all(type(x) is int and x>=0 for x in metrics["stages"].values())
    assert "Private" not in str(metrics) and not metrics["external_export"]


def test_local_interoperability_is_read_only_and_reuses_process_registry():
    from hdvia_evolution_control import local_interoperability_review
    from hdvia_process_registry import owner_for
    base={"jsonrpc":"2.0","id":1,"method":"tasks/get","params":{"id":"27"}}
    response=local_interoperability_review(base,sha="a"*40)
    assert response["result"]["owner"]==owner_for("27")
    assert response["result"]["acceptance"]=="NOT_VERIFIED"
    assert not response["result"]["execution_authorized"]
    assert local_interoperability_review({**base,"method":"tools/list","params":{}},sha="a"*40)["result"]=={"tools":[]}
    for method in ("tools/call","message/send","tasks/cancel"):
        assert local_interoperability_review({**base,"method":method},sha="a"*40)["error"]["code"]==-32601
    assert local_interoperability_review({**base,"params":{"id":"99"}},sha="a"*40)["error"]["code"]==-32602


def test_all_ten_offline_entrypoints_are_linked_to_governance():
    from pathlib import Path
    from hdvia_process_registry import validate_technology_entrypoints, technology_inventory
    assert validate_technology_entrypoints(Path(__file__).resolve().parents[1])
    rows=technology_inventory()
    review=plan("a"*40)["technology_next_review"]
    assert len(rows)==len(review["groups"])==10
    for row, task in zip(rows,review["groups"]):
        assert task["id"]==row["id"]
        assert task["entrypoint_count"]==len(row["offline_entrypoints"])>0
        assert task["pending_trials"]==row["pending_technology_trials"]
        assert task["acceptance"]=="NOT_VERIFIED"
    assert not review["data_acquisition_authorized"]
    assert not review["external_calls_authorized"]


def test_spoken_narrative_connects_to_offline_speech_preparation():
    from knowledge_cognition import build_guide_narrative
    sections=[{"entity_id":"qa:subject","subject":"Điểm mẫu","facet":"topic:09",
               "label":"Lịch sử","facts":[{"source":"HDVIA Verified Knowledge Warehouse",
                   "source_urls":["https://example.invalid/qa"],"value":"Dữ kiện giả lập.",
                   "claim_ids":["qa:claim"],"event_year":None}]}]
    lines,report=build_guide_narrative({"guide_mode":"ON_SITE"},sections)
    prep=report["speech_preparation"]
    assert prep["segment_count"]>0 and not prep["audio_generated"]
    assert not prep["playback_authorized"] and "ssml" not in prep
    _,article=build_guide_narrative({"guide_format":"ARTICLE"},sections)
    assert "speech_preparation" not in article
