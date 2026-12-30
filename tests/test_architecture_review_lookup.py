"""Replay a public architecture fact only under its independently resolved name."""
from datetime import datetime, timezone

import pytest

from qa import frozen_answer_scope as frozen
from selfqa_feedback_loop import offline
from test_reviewed_answer_scopes import claim

BODY = "Trong ví dụ giả lập, công trình có hai sân liên tiếp."
URL = "https://architecture.example.invalid/courtyard"


def review(monkeypatch, row, **overrides):
    evidence = dict(entity_id=row["entity_id"], claim_key=row["topic_id"], subject=row.get("entity"),
                    claim_revisions=[dict(knowledge_id=row["knowledge_id"], revision=row["revision"])],
                    source_urls=[URL], fact=BODY)
    evidence.update(overrides)
    monkeypatch.setattr(frozen, "review_claims", lambda: {row["knowledge_id"]: row})
    with offline():
        return frozen.matches_review_evidence(evidence, instant=datetime.now(timezone.utc))


def sample():
    return claim("fixture:arch:legacy", "dst:da-nang", "Đà Nẵng", "topic:27", "ARCHITECTURE", BODY, URL)


@pytest.mark.parametrize("legacy", [True, False])
@pytest.mark.parametrize(("eid","label"), [
    ("dst:da-nang", "Đà Nẵng"), ("dst:hoi-an", "Hội An"),
    ("dst:hue", "Huế"), ("dst:ha-noi", "Hà Nội"), ("adm:79", "Thành phố Hồ Chí Minh")])
def test_review_retains_exact_location(monkeypatch, eid, label, legacy):
    row = dict(sample(), entity_id=eid, entity=label)
    if legacy:
        del row["domain"]
    assert review(monkeypatch, row)


@pytest.mark.parametrize("change", [
    {"entity": "Huế"}, {"entity": "Đà Nẵng và Huế"}, {"entity": "Đà Nẵng ngoài khơi"},
    {"entity_id": "dst:hoi-an"}, {"entity": None}, {"entity": ""}, {"domain": "FOOD"},
    {"status": "REVOKED"}, {"publication_authorized": False}, {"review_only": True},
    {"related_entity_id": "dst:hue"}, {"sources":[]}, {"provenance":[]},
])
def test_identical_wrong_labels_are_not_evidence(monkeypatch, change):
    assert not review(monkeypatch, dict(sample(), **change))


@pytest.mark.parametrize("overrides", [
    {"fact": BODY+" Khác."}, {"subject":"Hội An"}, {"source_urls":[URL+"-different"]},
    {"claim_revisions":[dict(knowledge_id="fixture:arch:legacy", revision=1)]},
])
def test_retains_display_and_source_guards(monkeypatch, overrides):
    assert not review(monkeypatch, sample(), **overrides)
