from unittest.mock import patch

import pytest

from knowledge_cognition import plan_query, synthesize, visit_preference
from knowledge_recognition import recognize
from reviewed_subject_profiles import profile_plan


@pytest.fixture
def profile(monkeypatch):
    monkeypatch.setenv("HDVIA_AUTOMATION_STOP", "0")
    monkeypatch.setenv("HDVIA_ANSWER_RECOVERY", "1")
    rec = recognize("Tiểu sử Nguyễn Trãi")
    subject, = rec["entities"]
    identity = dict(entity_id=subject["entity_id"], topic_id="topic:15/biography",
                    status="VERIFIED", revision=2)
    url = "https://example.org/fiction"
    row = dict(**identity, entity=subject["name"], knowledge_id="qa:fiction",
               value="Đoạn minh họa về nhân vật trong hồ sơ thử nghiệm.", sources=[url],
               domain="PEOPLE", publication_authorized=True,
               publication_status="APPROVED_FOR_PUBLICATION",
               provenance=[dict(**identity, url=url, source="QA", locator="Example 1")])
    return rec, row


def test_single_revision_exposes_exact_text_and_sources(profile):
    rec, row = profile
    eid, key = row["entity_id"], row["topic_id"]
    index = {(eid, key): (row,)}
    with patch("knowledge_cognition._typed_index", return_value=({eid}, index)), \
            patch("knowledge_cognition.shared_knowledge_authority", return_value=True), \
            patch("knowledge_sync_engine.confirm_cognition_selection", return_value=True) as confirm:
        p = plan_query("Tiểu sử Nguyễn Trãi", rec, "PEOPLE")
        answer = synthesize(p)
        assert answer["answer"] == row["entity"] + ": " + row["value"]
        assert answer["knowledge_evidence"][0]["source_urls"] == row["sources"]
        assert answer["knowledge_evidence"][0]["claim_revisions"] == [
            {"knowledge_id": "qa:fiction", "revision": 2}]
        confirm.return_value = False
        assert not synthesize(p)["knowledge_evidence"]


@pytest.mark.parametrize("delta", [
    {"answer_scope": "REVIEWED_QUESTION_ONLY"}, {"entity_id": "other"},
    {"entity": "Không trùng tên"}, {"topic_id": "topic:15"}, {"related_entity_id": "other"},
    {"publication_authorized": False}, {"status": "REVOKED"}, {"provenance": []},
    {"revision": 5}, {"domain": "GEOGRAPHY"}, {"synthetic": True}
])
def test_reject_changed_scope_or_authority(profile, delta):
    rec, row = profile
    key = row["entity_id"], row["topic_id"]
    assert profile_plan("tiểu sử zzsubjectboundaryzz", rec, lambda: {key: [{**row, **delta}]}) is None


def test_ambiguity_shutdown_and_mixed_requests(profile, monkeypatch):
    rec, row = profile
    key = row["entity_id"], row["topic_id"]
    lookup = lambda: {key: [row]}
    assert profile_plan("tiểu sử zzsubjectboundaryzz", rec, lambda: {key: [row, row]}) is None
    for text in ("tiểu sử zzsubjectboundaryzz và ai là cha", "zzsubjectboundaryzz sinh năm nào",
                 "tiểu sử zzsubjectboundaryzz năm 1400", "tiểu sử @", "tiểu sử zzsubjectboundaryzz giá vé"):
        assert profile_plan(text, rec, lookup) is None
    for changes in ({"purpose": "COMPARE"}, {"ambiguities": ["x"]}, {"entities": rec["entities"]*2}):
        assert profile_plan("tiểu sử zzsubjectboundaryzz", {**rec, **changes}, lookup) is None
    monkeypatch.setenv("HDVIA_AUTOMATION_STOP", "1")
    assert profile_plan("tiểu sử zzsubjectboundaryzz", rec, lookup) is None


@pytest.mark.parametrize("text", ["Đến Hội An nên ghé nơi nào?", "Tham quan Huế nên chọn điểm nào?",
                                  "Nên ghé nơi nào tại Hà Nội?", "Ở Đà Nẵng nên ghé điểm nào?"])
def test_natural_visitor_requests_preserve_constraints(text):
    assert visit_preference(text, recognize(text)) == {"interest": None, "exclude": False}
    for suffix in (" và giá vé?", " vào hôm nay?", " và Đà Lạt?", " nếu chưa mở cửa?"):
        compound = text.rstrip("?") + suffix
        assert visit_preference(compound, recognize(compound)) is None
