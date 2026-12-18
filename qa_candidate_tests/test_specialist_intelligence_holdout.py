"""Independent, synthetic requests and sources for specialist intelligence.

Exercise the regular recognizer, file read, planner and answer boundary. The
fixture owns only entity aliases and evidence; it supplies no expected prose.
"""
from collections import defaultdict
from hashlib import sha256
import json

import pytest

from chat_context import contextualize, issue_context, read_context
from conversation_engine import ConversationIntelligenceEngine
import knowledge_layer
import knowledge_recognition


SITE = {"entity_id":"qa:holdout:weaving", "name":"Nhà Dệt Hổ Phách", "entity_type":"HISTORIC_SITE",
        "recognition_status":"NAME_REFERENCE", "is_geographic":True}
OTHER = {**SITE, "entity_id":"qa:holdout:kiln", "name":"Lò Vòm Phấn"}
FOOD = {"entity_id":"qa:holdout:food", "name":"Canh Lá Tằm", "entity_type":"FOOD",
        "recognition_status":"NAME_REFERENCE", "is_geographic":False}
HISTORY_TEXT = "Hồ sơ ghi rằng thợ dệt chuyển khung gỗ đến căn nhà bên suối vào năm 1917."
SECOND_TEXT = "Sổ xưởng ghi rằng thợ lò đặt cửa thông gió ở vách cao để dẫn khói ra ngoài."


def evidence(subject, topic, suffix, value, **fields):
    origin = f"https://example.invalid/holdout/{suffix}"
    return {"knowledge_id":f"qa:holdout:{suffix}", "entity_id":subject["entity_id"],
            "entity":subject["name"], "topic_id":topic, "claim_slot":suffix, "revision":1,
            "status":"VERIFIED", "publication_status":"APPROVED_FOR_PUBLICATION",
            "value":value, "sources":[origin], "provenance":[{"url":origin,"source":"QA","locator":"Mục 4"}],
            **fields}


@pytest.fixture
def specialist(tmp_path, monkeypatch):
    index, starts = {False:defaultdict(dict), True:defaultdict(dict)}, {False:{}, True:{}}
    for alias, rows in ((SITE["name"],[SITE]), (OTHER["name"],[OTHER]), (FOOD["name"],[FOOD]),
                        ("Nhà Dệt",[SITE,OTHER])):
        for folded in index:
            key = knowledge_recognition.normalize(alias,fold=folded)
            index[folded][key].update((row["entity_id"],row) for row in rows)
    for folded in index:
        for alias in index[folded]:
            parts=tuple(alias.split())
            starts[folded].setdefault(parts[0],[]).append(parts)
        for options in starts[folded].values():
            options.sort(key=len,reverse=True)
    monkeypatch.setattr(knowledge_recognition,"build_index",lambda: (index,starts))
    monkeypatch.setattr("conversation_engine._published_cognition_enabled",lambda:True)
    for name in ("HDVIA_KNOWLEDGE_LEDGER_BACKEND", "HDVIA_TASK_CHECKPOINT_BACKEND"):
        monkeypatch.setenv(name,"file")
    monkeypatch.setenv("VERCEL_ENV","qa")
    monkeypatch.setenv("HDVIA_PRODUCTION_LEDGER_READ","0")
    monkeypatch.setenv("HDVIA_AUTOMATION_STOP","1")
    claims = [
        evidence(SITE,"topic:09","history",HISTORY_TEXT,event_year=1917),
        evidence(SITE,"topic:24","folklore","Lời kể dân gian nói rằng chiếc thoi màu tím luôn tìm được đường về khung dệt."),
        evidence(SITE,"topic:27","candidate","Có 91 cửa đá.",status="CANDIDATE",publication_status="REVIEW_REQUIRED"),
        evidence(SITE,"topic:09","withdrawn","Người thợ mang 71 hòm bạc."),
        evidence(OTHER,"topic:09","other",SECOND_TEXT),
        evidence(FOOD,"topic:26/food_preparation","preparation","Dùng nước ấm làm mềm lá trước khi trộn."),
        evidence(FOOD,"topic:26/origin","origin","Hồ sơ làng ghi món canh xuất hiện lần đầu tại bếp đầu dốc."),
        evidence(FOOD,"topic:26","ordinary","Tư liệu tổng quan về món ăn không chứa các bước chế biến."),
    ]
    seed = tmp_path / "seed.json"
    seed.write_text(json.dumps({"records":claims},ensure_ascii=False),encoding="utf-8")
    ledger = tmp_path / "reviews.jsonl"
    withdrawals = json.dumps({"knowledge_id":"qa:holdout:withdrawn","status":"REVOKED","revision":2}).encode() + b"\n"
    ledger.write_bytes(withdrawals)
    ledger.with_suffix(".jsonl.sha256").write_text(sha256(withdrawals).hexdigest(),encoding="ascii")
    for name, path in (("TYPED_SEED_FILE",seed),("VERIFIED_KNOWLEDGE_FILE",ledger),("PACKAGED_LEDGER",ledger)):
        monkeypatch.setattr(knowledge_layer,name,str(path))
    return ConversationIntelligenceEngine()


def ask(engine, query):
    return engine.answer(query,allow_inline_research=False)


def test_natural_spoken_request_keeps_history_and_folklore_separate(specialist):
    response = ask(specialist,"Mình cần lời dẫn tại điểm về sự hình thành và giai thoại của Nhà Dệt Hổ Phách cho học sinh")
    assert response["intent"] == "GUIDE_SCRIPT"
    assert response["cognition"]["guide_quality"]["mode"] == "ON_SITE"
    assert response["cognition"]["guide_quality"]["audience"] == "STUDENTS"
    assert set(response["cognition"]["topics"]) == {"topic:09","topic:24"}
    assert {v["entity_id"] for v in response["knowledge_evidence"]} == {SITE["entity_id"]}
    assert "1917" in response["answer"]
    assert "truyền thuyết" in response["answer"].casefold()
    assert "91 cửa đá" not in response["answer"] and "71 hòm bạc" not in response["answer"]
    assert all(v["source_urls"] for v in response["knowledge_evidence"])


def test_two_stops_yield_new_prose_without_new_topology_or_causation(specialist):
    response = ask(specialist,"Soạn lời dẫn lịch sử dọc tuyến Nhà Dệt Hổ Phách rồi Lò Vòm Phấn cho gia đình")
    assert response["intent"] == "GUIDE_SCRIPT"
    guide = response["cognition"]["guide_quality"]
    assert guide["mode"] == "ON_ROUTE" and guide["route_verified"] is False
    assert guide["synthesized_claim_count"] == 2 and guide["accepted"] is False
    spoken = [response["answer"].splitlines()[item["answer_line_index"]] for item in guide["rendered_claims"]]
    assert len(spoken) == 2
    assert HISTORY_TEXT not in " ".join(spoken) and SECOND_TEXT not in " ".join(spoken)
    assert "1917" in spoken[0] and "khung gỗ" in spoken[0]
    assert "cửa thông gió" in spoken[1] and "khói" in spoken[1]
    assert [row["entity_id"] for row in guide["rendered_claims"]] == [SITE["entity_id"],OTHER["entity_id"]]
    assert SITE["name"] in response["answer"] and OTHER["name"] in response["answer"]
    assert "chưa xác minh thứ tự tuyến" in response["answer"].casefold()


@pytest.mark.parametrize(("query","expected"),[
    ("Cách làm Canh Lá Tằm cho khách muốn xem đầu bếp làm", {"topic:26/food_preparation"}),
    ("Cho biết nguồn gốc và cách làm Canh Lá Tằm", {"topic:26/origin","topic:26/food_preparation"}),
])
def test_food_purpose_matches_registered_facets(specialist,query,expected):
    response = ask(specialist,query)
    assert set(response["cognition"]["topics"]) == expected
    assert response["subjects"][0]["entity_id"] == FOOD["entity_id"]
    assert not response["places"]
    assert {item["claim_key"] for item in response["knowledge_evidence"]} == expected
    assert all(item["entity_id"] == FOOD["entity_id"] and item["source_urls"] for item in response["knowledge_evidence"])


@pytest.mark.parametrize("query",["Vậy còn kiến trúc và tín ngưỡng thì sao?",
                                  "The con ve le hoi thi sao?", "Cho hỏi thêm về truyền thuyết?"])
def test_short_natural_followup_inherits_only_unambiguous_signed_scope(query):
    def scope(rows):
        token=issue_context("fixture",7,2,{"subjects":rows,"intent":"HISTORY"})
        return read_context("fixture",token,7,2)

    effective, saved_journey, gap = contextualize(query,scope([SITE]))
    assert effective.endswith(SITE["name"]) and not saved_journey and not gap
    assert contextualize(query,scope([SITE,OTHER]))[2]
    assert contextualize(query,scope([SITE]),explicit_subject=True) == (query,False,"")
    assert contextualize(query,{}) == (query,False,"")


def test_ambiguous_named_subject_is_not_a_guess(specialist):
    response = ask(specialist,"Ở Nhà Dệt có chuyện nghề gì kể cho đoàn được không?")
    assert response["data_status"] == "UNKNOWN" and not response["knowledge_evidence"]
    assert SITE["name"] in response["answer"] and OTHER["name"] in response["answer"]


def test_negative_intro_and_hypothetical_weather_keep_separate_intents(specialist):
    negative="Đừng soạn lời dẫn tại điểm; tôi cần giờ mở cửa Nhà Dệt Hổ Phách."
    assert ask(specialist,negative)["intent"] == "OPENING_HOURS"
    weather="Nếu có mưa lớn ở Nhà Dệt Hổ Phách thì đổi lịch thế nào cho đoàn?"
    response=ask(specialist,weather)
    assert response["intent"] == "PLAN_B" and response["data_status"] == "UNKNOWN"
    assert not response["knowledge_evidence"]
