"""Spelling variants preserve subjects without promoting locality assumptions."""
import pytest

from knowledge_recognition import _recognition_seed_rows, build_index, recognize
from selfqa_feedback_loop import offline
from test_conversation_issue59 import chat
from test_reviewed_answer_scopes import answer_frozen, claim


@pytest.mark.parametrize("question", (
    "Cầu ngói Thanh Toàn có phải nằm tại Hà Nội không?",
    "Cau ngoi Thanh Toan co o Da Nang khong vay?",
))
def test_proposed_locality_is_not_a_second_destination(chat, question):
    hd, user = chat
    _, post = user("site-location-check")
    direct = hd.conversation_engine.answer(question, allow_inline_research=False)
    payload = post(question)
    assert payload["workspace"]["journey_id"] is None
    for result in (direct, payload["result"]):
        assert result["data_status"] == "UNKNOWN"
        assert not result["knowledge_evidence"]
        assert "kiểm tra tên địa điểm" in result["answer"]
        assert [e["entity_id"] for e in result["places"]] == ["poi:thanh-toan-covered-bridge"]


def test_site_comparison_keeps_both_sites_without_a_synthetic_tour(chat, monkeypatch):
    hd, user = chat
    _, post = user("compare-places")
    monkeypatch.setattr(hd, "_safe_journey_analyze", lambda *a, **kw: pytest.fail("Unexpected tour"))
    for question in ("Cầu ngói Thanh Toàn khác với Chùa Cầu tại Hội An ra sao?",
                     "Cau ngoi Thanh Toan khac Chua Cau o Hoi An the nao?"):
        assert recognize(question)["purpose"] == "COMPARE"
        payload = post(question)
        assert payload["workspace"]["journey_id"] is None
        direct = hd.conversation_engine.answer(question, allow_inline_research=False)
        for result in (direct, payload["result"]):
            assert [p["name"] for p in result["places"]] == ["Cầu ngói Thanh Toàn", "Chùa Cầu"]
            assert all(p["name"] in result["answer"] for p in result["places"])
            assert all(e.get("subject") != "Hội An" for e in result["knowledge_evidence"])
    # A subsequent payment request can have its own empty itinerary. Its
    # place comes from this turn, not from the preceding comparison.
    monkeypatch.setattr(hd, "_safe_journey_analyze", lambda *a, **kw: ({"places": [], "days": []}, None))
    payment = post("Thanh toan ve o Hue bang the duoc khong?", payload["context_token"])
    assert [p["name"] for p in payment["result"]["places"]] == ["Huế"]


@pytest.mark.parametrize("question", ["O Hue mua qua o dau?", "Ho Tay o dau?", "Mua hat giong o dau?"])
def test_plain_homographs_need_a_performance_cue(question):
    from answer_recovery import performance_target

    assert performance_target(question) is None


def test_plain_performance_uses_only_the_requested_local_facets(answer_frozen):
    place, = recognize("Phú Thọ")["entities"]
    venue = claim("qa:hall", place["entity_id"], place["name"], "topic:18", "CULTURE",
                  "Hát Xoan được diễn xướng tại đình Mẫu.", "https://example.invalid/hall")
    ritual = claim("qa:rite", place["entity_id"], place["name"], "topic:18", "CULTURE",
                   "Hát Xoan gắn với nghi thức Mẫu.", "https://example.invalid/rite")
    plain = "Tai Phu Tho, hat Xoan thuong bieu dien o dau va gan voi nghi thuc nao?"
    native = "Tại Phú Thọ, hát Xoan thường biểu diễn ở đâu và gắn với nghi thức nào?"
    with offline():
        results = [answer_frozen(q, rows) for q, rows in ((plain, [ritual, venue]), (native, [venue, ritual]))]
        assert results[0]["answer"] == results[1]["answer"]
        for result in results:
            assert result["intent"] == "CULTURE" and result["data_status"] == "VERIFIED"
            assert set(result["sources"]) == set(venue["sources"] + ritual["sources"])
            assert {e["fact"] for e in result["knowledge_evidence"]} == {venue["value"], ritual["value"]}
        for wrong in (ritual | {"status": "REVOKED"}, ritual | {"value": "Hát Xoăn gắn với nghi thức Mẫu."}):
            partial = answer_frozen(plain, [venue, wrong])
            assert partial["data_status"] == "PARTIAL" and partial["answer_scope_gaps"] == ["nghi lễ"]
            assert partial["sources"] == venue["sources"]


def test_location_uses_exact_relation_even_with_plain_suffix(answer_frozen, monkeypatch):
    subject = "Quần đảo Lam Mẫu"
    seed = {"id": "qa:lam-group", "name": subject, "type": "ARCHIPELAGO", "aliases": [], "topics": []}
    entries = [*_recognition_seed_rows(), seed]
    monkeypatch.setattr("knowledge_recognition._recognition_seed_rows", lambda: entries)
    row = claim("qa:lam-province", seed["id"], subject, "topic:01", "GEOGRAPHY",
                f"{subject} thuộc Hải Phòng.", "https://example.invalid/lam")
    link = {"related_entity_id": "adm:31"}
    linked = {**row, **link, "provenance": [row["provenance"][0] | link]}
    build_index.cache_clear()
    try:
        with offline():
            for q in ("Quần đảo Lam Mẫu thuộc địa phương nào nhỉ?", "Quan dao Lam Mau thuoc tinh nao vay?"):
                result = answer_frozen(q, [linked])
                assert result["intent"] == "GEOGRAPHY" and result["data_status"] == "VERIFIED"
                assert result["sources"] == row["sources"] and result["answer"] == row["value"]
                for bad in (row, linked | {"related_entity_id": "adm:48"}, linked | {"status": "REVOKED"}):
                    missing = answer_frozen(q, [bad])
                    assert missing["data_status"] == "UNKNOWN" and not missing["knowledge_evidence"]
    finally:
        build_index.cache_clear()
