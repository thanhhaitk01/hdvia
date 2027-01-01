"""Synthetic answer/ledger only. No provider, logging, publication or score credit."""
import json
from unittest.mock import patch

import pytest

from knowledge_layer import load_typed_claims, request_knowledge_diagnostic
from knowledge_recognition import recognize
from online_catalog_review import cases, valid_page
import online_gap_review as gaps
from qa.live_selfqa_worker import run
from test_online_catalog_review import SHA, batch, claim, scoped


def gap(label, topic=None, *, layer="STABLE_KNOWLEDGE", routes=None):
    scopes = [{"entity_id": "example", "topic_id": topic}] if topic else []
    return ("subject", label, "CULTURE", {
        "evidence_layer": layer, "ok": False,
        "quality_feedback": {"missing_scopes": scopes, "repair_routes":
                             ["EVIDENCE_AND_SCOPE_REVIEW"] if routes is None else routes}})


def test_real_scorer_to_retained_review_on_one_snapshot():
    domains = dict(cases())
    entity = recognize(cases()[2][0])["entities"][0]["entity_id"]
    answers = []

    def answer(q):
        load_typed_claims()
        answers.append(q)
        return {"answer": "Thông tin chưa đầy đủ. SENTINEL", "ok": True, "intent": domains[q],
                "answer_scope_gaps": True, "knowledge_input_diagnostics": request_knowledge_diagnostic()}

    def remote(body):
        return batch(answer, offset=body["offset"], snapshot=body["snapshot"])

    with patch("socket.socket.connect", side_effect=AssertionError("network")), \
            scoped([claim(1, entity)]) as reader, patch("builtins.print") as logs:
        result = run(SHA, remote, check=lambda *a, **kw: True)
        logs.assert_not_called()
    reader.assert_called_once()
    assert answers == [q for q, _ in cases()]
    assert result["evaluated"] == 300 and result["passed"] == 0
    stats = result["gap_review"]
    assert 0 < stats["reviewed"] <= 15 * gaps.CAP
    assert stats["scope_pointer"] > 0 and stats["no_pointer"] > 0 and stats["deferred"] > 0
    assert not any(result[k] for k in ("publication_authorized", "training_credit", "release_authorized"))
    assert not any(s in json.dumps(result) for s in ("SENTINEL", "fixture:", "example.org", entity))


def test_recurrence_exact_scope_holds_and_no_grants():
    rows = [gap("broad"), gap("one", "topic:12"), gap("two", "topic:26"),
            gap("priority", "topic:18"), gap("same", "topic:18"),
            gap("media", layer="MEDIA_REVIEW"), gap("dynamic", layer="DYNAMIC_OR_OPERATIONAL"),
            gap("answer", routes=["ANSWER_EXECUTION_REPAIR", "EVIDENCE_AND_SCOPE_REVIEW"]),
            gap("wrong", "malformed"), gap("unclear", "topic:09")]
    rows[-1][-1]["quality_feedback"]["missing_scopes"].append(
        {"entity_id": "different", "topic_id": "topic:12"})
    with patch.object(gaps, "retained_review", side_effect=[
            ("REVIEW_RETAINED_SCOPE", [{"claim_id": "outside", "topic_id": "topic:18"}]),
            ("HOLD_IDENTITY_REVIEW", []), ("MISSING_SCOPED_SOURCE", [])]) as lookup:
        stats = gaps.review_priorities(rows, {}, admitted=lambda: True)
    assert stats == dict(gaps.empty(), other_stable=3, eligible=5, merged=1, deferred=1,
                         reviewed=3, no_pointer=2, identity_hold=1)
    tasks = [call.args[0] for call in lookup.call_args_list]
    assert [t["question"] for t in tasks] == ["priority", "one", "two"]
    for task in tasks:
        assert task["review_only"] is True
        for flag in ("execution_authorized", "source_read_authorized", "publication_authorized"):
            assert task[flag] is False


def test_stop_checked_before_each_lookup():
    rows = [gap("a", "topic:18"), gap("b", "topic:12")]
    with patch.object(gaps, "retained_review", return_value=("MISSING_SCOPED_SOURCE", [])) as lookup:
        assert gaps.review_priorities(rows, {}, admitted=iter([True, False]).__next__) is None
    lookup.assert_called_once()


def test_schema_closed_and_cannot_mix_legacy_pages():
    with scoped([claim(1, "fixture")]):
        page = batch(lambda q: {"answer": "", "ok": False})
    assert valid_page(page, SHA, 0, None)
    for key, value in (("private", "hidden"), ("eligible", True), ("reviewed", 4),
                       ("other_stable", 0), ("no_pointer", -1)):
        forged = {**page, "gap_review": {**page["gap_review"], key: value}}
        assert not valid_page(forged, SHA, 0, None)
    legacy = {**page, "offset": 20}
    del legacy["gap_review"]
    with pytest.raises(ValueError, match="Mixed"):
        run(SHA, lambda req: legacy if req["offset"] else page, check=lambda *a, **kw: True)


def test_retained_pointer_must_match_frozen_subject_topic_and_source():
    row = claim(1, "example")
    pointer = dict(claim_id=row["knowledge_id"], topic_id="topic:18", source_urls=row["sources"])
    task = {"required_claim_scopes": [{"entity_id": "example", "topic_id": "topic:18"}]}
    claims = {row["knowledge_id"]: row}
    assert gaps._matches_pointer(task, pointer, claims)
    for change in (dict(claim_id="absent"), dict(topic_id="topic:12"), dict(source_urls=[]),
                   dict(source_urls=["https://example.org/unrelated"])):
        assert not gaps._matches_pointer(task, {**pointer, **change}, claims)
    claims[row["knowledge_id"]] = claim(1, "other")
    assert not gaps._matches_pointer(task, pointer, claims)
