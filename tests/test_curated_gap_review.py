"""Internal routing uses a completed diagnostic, never the other way around."""
import json
from copy import deepcopy
from unittest.mock import patch

import pytest

from qa import curated_gap_review as gaps, curated_knowledge as notes, reviewed_qa_preflight as preflight
from qa.score_policy import summary
from selfqa_catalog import reference_catalog
from test_curated_knowledge import note, sample  # noqa: F401
from test_reviewed_qa_preflight import probe  # noqa: F401
from test_selfqa_quality_gate import SHA, TREE, bind, report  # noqa: F401


def scored(report):
    score = report["selfqa"]
    score["scorecard"] = summary(300, 210, 15)
    return score


def test_internal_queue_reads_twice_without_leaking_material_or_scoring(sample, report):
    store = sample()
    score = scored(report)
    original = deepcopy(score)
    result = gaps.review_queue(store, score, SHA, TREE)
    assert result["items"] == [{"review_id": "test", "action": "REVIEW_ORIGINAL_SCOPE"}]
    assert result["review_only"] and result["eligible"] == 1 and store.calls == 4
    assert not any(result[k] for k in ("execution_authorized", "publication_authorized", "release_authorized"))
    assert score == original and not any(s in json.dumps(result, ensure_ascii=False)
                                         for s in ("mẫu", "Ví dụ", ".invalid", "test-slot", "2025", "Hội An"))


@pytest.mark.parametrize("drift", ["question", "tree", "receipt", "count", "lock", "execution"])
def test_wrong_diagnostic_cannot_request_notes(report, sample, drift):
    store = sample()
    score = scored(report)
    if drift == "question":
        score["cases"][0]["question_sha256"] = "0" * 64
    if drift == "receipt":
        score["content_receipt"]["cases"][0]["accepted"] = False
    if drift == "count":
        score["scorecard"]["content"] = 300
    if drift == "lock":
        score["formal_acceptance"] = "PASS"
    if drift == "execution":
        score["execution"]["errors"] = ["UNAVAILABLE"]
    with pytest.raises(ValueError):
        gaps.review_queue(store, score, SHA, TREE if drift != "tree" else "c" * 40)
    assert not store.calls


def test_never_borrow_context_and_never_match_passing_cases(report, note):
    score = scored(report)
    without, with_context = [next(r for r in reference_catalog() if bool(r[2]) == flag) for flag in (False, True)]
    for row in score["references"]:
        if row["case_id"] in (without[0], with_context[0]):
            row["content_diagnostic"] = "INSUFFICIENT_DATA"
    score["scorecard"] = summary(300, 210, 13)
    bind(report)
    exact, missing = gaps._checked_gaps(score, SHA, TREE)
    assert missing == set(range(211, 301))
    assert exact.get(gaps.fingerprint(without[1])) == [("reference", without[0])]
    assert gaps.fingerprint(with_context[1]) not in exact
    assert gaps.fingerprint(gaps.catalog()[0]) not in exact
    card = note(review_id="a", domain="TOURISM", question=without[1])
    assert list(gaps._routes([card], exact, {})) == [
        dict(review_id="a", action="REVIEW_EXACT_QUESTION", reference=without[0])]
    duplicate = dict(card, review_id="b", claim_slot="sample:two")
    assert all(x["action"] == "REVIEW_ORIGINAL_SCOPE" for x in gaps._routes([card, duplicate], exact, {}))


def test_group_is_only_a_lead_and_never_crosses_subject_or_year(note):
    card = note(review_id="a", domain="TOURISM", question="Hội An có gì?", answer="Hội An có ví dụ.")
    groups = {(card["entity_id"], "TOURISM"): [3]}
    assert next(gaps._routes([card], {}, groups))["action"] == "REVIEW_RELATED_DOMAIN"
    for other in [note(review_id="b", domain="TOURISM"), dict(card, domain="FOOD"),
                  dict(card, topic_id="topic:19", event_year=2025)]:
        assert next(gaps._routes([other], {}, groups))["action"] == "REVIEW_ORIGINAL_SCOPE"


def test_revision_changed_between_reads_rejects_whole_queue(sample, report, monkeypatch):
    store = sample()
    original = store.current_many

    def change(keys):
        if store.calls == 2:
            store.items["qa-curation:" + notes.BATCH_SHA256]["revision"] += 1
        return original(keys)
    monkeypatch.setattr(store, "current_many", change)
    with pytest.raises(notes.ReviewUnavailable):
        gaps.review_queue(store, scored(report), SHA, TREE)


@pytest.mark.parametrize("changed", [False, True])
def test_one_score_before_review_no_result_on_drift(probe, changed):
    order = []
    score = {"content": {"passed": 2}}
    queue = {"items": [{"review_id": "test"}]}

    def run(*args):
        order.append("score")
        return score

    def review(store, result, sha, tree):
        assert result is score
        order.append("review")
        if changed:
            probe[1].return_value.scoped_version.return_value = None
        return queue

    with patch.object(preflight, "score_stopped_qa", side_effect=run), patch.object(gaps, "review_queue", review):
        out = preflight.inspect_stopped(".", review_notes=True)
    assert order == ["score", "review"]
    if changed:
        assert out["state"] == "HOLD" and "curated_review" not in out and "selfqa" not in out
    else:
        assert out["curated_review"] == queue and out["selfqa"] == score


def test_default_cli_counts_only_and_private_switch_blocked_in_ci(monkeypatch, capsys):
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setattr("sys.argv", ["test", "--review-notes"])
    output = dict(state="QA_DIAGNOSTIC_ONLY", curated_review={"eligible": 1, "items": [{"review_id": "hidden"}]})
    with patch.object(preflight, "inspect_stopped", return_value=output) as inspect:
        assert preflight.main() == 0
        assert json.loads(capsys.readouterr().out)["curated_review"] == {"eligible": 1}
        monkeypatch.setattr("sys.argv", ["test", "--private-queue"])
        with pytest.raises(SystemExit):
            preflight.main()
        assert inspect.call_count == 1


@pytest.mark.parametrize("code,expected", [("test", 1), ("tes", 0), ("unknown", 0)])
def test_private_note_selection_is_exact_and_never_printed_in_ci(sample, monkeypatch, capsys, code, expected):
    store = sample()
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    monkeypatch.delenv("CI", raising=False)
    monkeypatch.setattr("sys.argv", ["test", "--review-id", code])
    with patch.object(preflight, "inspect_stopped", return_value={"state": "INVENTORY_MATCH_ONLY"}), \
            patch("task_checkpoint_store.configured_task_checkpoints", return_value=store):
        assert notes.main() == 0
        out = json.loads(capsys.readouterr().out)
        assert len(out["references"]) == expected and not out["publication_authorized"]
        monkeypatch.setenv("CI", "true")
        with pytest.raises(SystemExit):
            notes.main()
        assert not capsys.readouterr().out
