from contextlib import nullcontext
import json

import pytest

from conversation_engine import ConversationIntelligenceEngine
from learning_recheck import traceable
from qa.frozen_answer_scope import stopped_review_scope
from selfqa_feedback_loop import offline
from test_reviewed_answer_scopes import claim


@pytest.fixture
def answer_with_fixture(monkeypatch):
    import knowledge_layer

    class Ledger:
        def snapshot(self):
            return tuple(json.dumps(row).encode() for row in rows)

    class Dispatches:
        def current_many(self, _keys):
            return {}

    rows = []
    ledger = Ledger()
    dispatches = Dispatches()
    monkeypatch.setenv("VERCEL_ENV", "qa")
    monkeypatch.setenv("HDVIA_AUTOMATION_STOP", "1")
    monkeypatch.setenv("HDVIA_PUBLISHED_COGNITION", "1")
    monkeypatch.setenv("HDVIA_PRODUCTION_LEDGER_READ", "0")
    monkeypatch.setattr(knowledge_layer, "configured_postgres", lambda: ledger)
    monkeypatch.setattr(knowledge_layer, "postgres_enabled", lambda: True)

    def answer(question, claims, *, stopped):
        rows[:] = claims
        with stopped_review_scope(ledger, dispatches) if stopped else nullcontext():
            return ConversationIntelligenceEngine().answer(question, allow_inline_research=False)

    return answer


@pytest.mark.parametrize("stopped", [False, True], ids=["general", "recheck"])
def test_province_culture_only_clarifies_bare_destination_scope(answer_with_fixture, stopped):
    name, destination = "Quảng Ngãi", "rec:447e8be38c9a259a1644"
    province_name, province = "Tỉnh Quảng Ngãi", "adm:51"
    question = f"Giá trị văn hóa, phong tục và nghề truyền thống tại {name} là gì?"
    explicit = question.replace(name, "tỉnh " + name)
    topics = [("topic:18", "CULTURE"), ("topic:18/customs", "CULTURE"), ("topic:25", "CRAFT")]
    regional = [claim(f"qa:regional-{i}", province, province_name, topic, domain,
                      f"Nội dung cấp tỉnh Mẫu {i}.", f"https://example.invalid/regional/{i}")
                for i, (topic, domain) in enumerate(topics)]
    exact = [claim(f"qa:exact-{i}", destination, name, topic, domain,
                   f"Nội dung tại điểm đến Mẫu {i}.", f"https://example.invalid/exact/{i}")
             for i, (topic, domain) in enumerate(topics)]
    with offline():
        bare = answer_with_fixture(question, regional, stopped=stopped)
        assert bare["data_status"] == "REFERENCE" and bare["intent"] == "CULTURE"
        assert [row["entity_id"] for row in bare["subjects"]] == [destination]
        assert {row["entity_id"] for row in bare["cognition"]["coverage"]} == {destination}
        assert {row["status"] for row in bare["cognition"]["coverage"]} == {"MISSING"}
        assert bare["scope_resolution"]["candidate_entity_ids"] == [destination, province]
        assert f"điểm đến {name} hay phạm vi {province_name}?" in bare["answer"]
        assert {row["entity_id"] for row in bare["knowledge_evidence"]} == {province}
        assert all(row["regional_context_only"] for row in bare["knowledge_evidence"])

        provincial = answer_with_fixture(explicit, regional + exact, stopped=stopped)
        assert provincial["data_status"] == "VERIFIED" and provincial["intent"] == "CULTURE"
        assert provincial.get("scope_resolution") is None
        assert [row["entity_id"] for row in provincial["subjects"]] == [province]
        assert {row["entity_id"] for row in provincial["knowledge_evidence"]} == {province}
        assert {row["claim_key"] for row in provincial["knowledge_evidence"]} == {topic for topic, _ in topics}
        assert all(not row.get("regional_context_only") for row in provincial["knowledge_evidence"])

        local = answer_with_fixture(question, regional + exact, stopped=stopped)
        assert local["data_status"] == "VERIFIED" and local.get("scope_resolution") is None
        assert {row["entity_id"] for row in local["knowledge_evidence"]} == {destination}
        partial = answer_with_fixture(question, regional + exact[:1], stopped=stopped)
        assert partial["data_status"] == "PARTIAL" and partial.get("scope_resolution") is None
        assert {row["entity_id"] for row in partial["knowledge_evidence"]} == {destination, province}
        empty = answer_with_fixture(question, [], stopped=stopped)
        assert empty["data_status"] == "UNKNOWN" and empty.get("scope_resolution") is None
        assert answer_with_fixture(explicit, exact, stopped=stopped)["data_status"] == "UNKNOWN"


@pytest.mark.parametrize(("case", "entity_id", "revision"), [
    ("unesco-948", "rec:a88e364283ff0feb5bd6", 2),
    ("unesco-678", "dst:hue", 3),
    ("unesco-949", "dst:my-son", 4),
])
def test_general_inscription_preserves_the_same_ledger_lineage_as_the_recheck(
        answer_with_fixture, case, entity_id, revision):
    from self_qa_loop import UNESCO_INSCRIPTION_CASES

    title, year, source, question = UNESCO_INSCRIPTION_CASES[case]
    row = claim(f"whc:{case}:inscription", entity_id, title, "topic:16/inscription", "HERITAGE_INSCRIPTION",
                f"{title} được UNESCO ghi danh vào Danh sách Di sản thế giới năm {year}.", source)
    row.update(heritage_subject=title, revision=revision)
    with offline():
        reviewed = answer_with_fixture(question, [row], stopped=True)
        general = answer_with_fixture(question, [row], stopped=False)
        assert reviewed["answer"] == general["answer"] == row["value"]
        assert reviewed["data_status"] == general["data_status"] == "VERIFIED"
        for result in (reviewed, general):
            assert traceable(result, row)
            evidence, = result["knowledge_evidence"]
            assert evidence["subject"] == title and evidence["source_urls"] == [source]
            assert evidence["claim_revisions"] == [{"knowledge_id": row["knowledge_id"], "revision": revision}]
        revised = {**row, "revision": revision + 1, "value": row["value"] + " Hồ sơ tổng hợp cập nhật."}
        for stopped in (True, False):
            updated = answer_with_fixture(question, [revised], stopped=stopped)
            assert updated["answer"] == row["value"]
            assert traceable(updated, {**revised, "value": row["value"]}) and not traceable(updated, row)
            for invalid in ({"status": "REVOKED"}, {"publication_authorized": False}, {"provenance": []},
                            {"entity_id": "dst:wrong"}):
                result = answer_with_fixture(question, [{**row, **invalid}], stopped=stopped)
                assert result["data_status"] == "UNKNOWN" and not result["knowledge_evidence"]


def test_curated_inscription_source_cannot_claim_ledger_revision(monkeypatch):
    import conversation_engine

    url = "https://whc.unesco.org/en/list/948"
    monkeypatch.setenv("HDVIA_AUTOMATION_STOP", "1")
    monkeypatch.setenv("HDVIA_PUBLISHED_COGNITION", "0")
    entry = {"source_type": "curated_official_reference", "status": "VERIFIED", "source": "QA",
             "heritage_subject": "Phố cổ Hội An", "domain": "HERITAGE_INSCRIPTION",
             "summary": "Phố cổ Hội An được UNESCO ghi danh vào Danh sách Di sản thế giới năm 1999.",
             "source_urls": [url],
             "provenance": [{"source": "QA", "url": url, "locator": "Mẫu"}],
             "entity_id": "rec:a88e364283ff0feb5bd6", "topic_id": "topic:16/inscription",
             "id": "qa:curated-inscription", "claim_ids": ["qa:curated-inscription"], "revision": 3}
    monkeypatch.setattr(conversation_engine, "exact_place_claims", lambda *args, **kwargs: [entry])
    question = "Phố cổ Hội An được UNESCO ghi danh Di sản thế giới năm nào?"
    with offline():
        result = ConversationIntelligenceEngine().answer(question, allow_inline_research=False)
    assert result["data_status"] == "UNKNOWN"
    assert result["answer"] != entry["summary"] and not result["knowledge_evidence"] and not result["sources"]
