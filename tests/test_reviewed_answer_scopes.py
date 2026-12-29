import json

import pytest

from answer_recovery import select_heritage_inscription
from chat_context import contextualize, operational_followup
from conversation_engine import ConversationIntelligenceEngine
from journey_engine.engine import JourneyIntelligenceEngine
from journey_operations import supplied_tour
from knowledge_recognition import recognize


def claim(ident, entity_id, locality, topic, domain, text, url="https://example.invalid/source"):
    return {
        "knowledge_id": ident, "entity_id": entity_id, "entity": locality,
        "topic_id": topic, "domain": domain, "value": text, "revision": 2,
        "status": "VERIFIED", "publication_authorized": True,
        "publication_status": "APPROVED_FOR_PUBLICATION", "sources": [url],
        "provenance": [{"source": "QA", "locator": "Section 1", "url": url}],
    }


def heritage(code, entity_id, locality, title, year):
    row = claim(f"whc:unesco-{code}:inscription", entity_id, locality,
                "topic:16/inscription", "HERITAGE_INSCRIPTION",
                f"{title} được UNESCO ghi danh Di sản thế giới năm {year}.",
                f"https://whc.unesco.org/en/list/{code}")
    return {**row, "heritage_subject": title}


@pytest.fixture
def answer_frozen(monkeypatch):
    from qa.frozen_answer_scope import stopped_review_scope
    import knowledge_layer

    class Ledger:
        def snapshot(self):
            return tuple(json.dumps(row).encode() for row in rows)

    class Dispatches:
        def current_many(self, _keys):
            return {}

    rows = []
    ledger = Ledger()
    monkeypatch.setenv("VERCEL_ENV", "qa")
    monkeypatch.setenv("HDVIA_AUTOMATION_STOP", "1")
    monkeypatch.setenv("HDVIA_PUBLISHED_COGNITION", "1")
    monkeypatch.setenv("HDVIA_PRODUCTION_LEDGER_READ", "0")
    monkeypatch.setattr(knowledge_layer, "configured_postgres", lambda: ledger)
    monkeypatch.setattr(knowledge_layer, "postgres_enabled", lambda: True)

    def answer(q, claims):
        rows[:] = claims
        with stopped_review_scope(ledger, Dispatches()):
            return ConversationIntelligenceEngine().answer(q, allow_inline_research=False)

    return answer


@pytest.mark.parametrize(("code", "entity_id", "locality", "title", "year"), [
    ("678", "dst:hue", "Huế", "Quần thể di tích Cố đô Huế", 1993),
    ("949", "dst:my-son", "Mỹ Sơn", "Thánh địa Mỹ Sơn", 1999),
    ("948", "rec:a88e364283ff0feb5bd6", "Phố cổ Hội An", "Phố cổ Hội An", 1999),
])
def test_inscription_matches_property_bound_to_locality(answer_frozen, code, entity_id, locality, title, year):
    row = heritage(code, entity_id, locality, title, year)
    question = f"UNESCO đưa {title} vào danh sách Di sản thế giới từ năm bao nhiêu?"
    recognition = recognize(question)
    result = select_heritage_inscription(question, recognition, [row])
    assert result and result["knowledge_evidence"][0]["subject"] == title
    assert answer_frozen(question, [row])["answer"] == row["value"]
    for invalid in ({"entity_id": "dst:other"}, {"entity": "Địa phương khác"}, {"heritage_subject": "Tên khác"},
                    {"status": "PENDING_REVIEW"}, {"status": "REVOKED"}, {"revision": 0},
                    {"sources": []}, {"knowledge_id": "whc:unesco-9876:inscription"}):
        assert select_heritage_inscription(question, recognition, [{**row, **invalid}]) is None
    assert select_heritage_inscription(question, recognition, [row, row]) is None


def test_inscription_confirmation_and_non_inscription_questions(answer_frozen):
    title = "Thánh địa Mỹ Sơn"
    row = heritage("949", "dst:my-son", "Mỹ Sơn", title, 1999)
    for question in (f"{title} được UNESCO công nhận năm 1994, đúng không?",
                     f"UNESCO xếp {title} vào danh sách Di sản thế giới có phải vào năm 1994 không?"):
        actual = answer_frozen(question, [row])
        assert actual["data_status"] == "VERIFIED"
        assert actual["answer"].startswith("Không") and row["value"] in actual["answer"]
    for question in (f"UNESCO chưa ghi danh {title} năm nào?",
                     f"{title} được xây dựng vào năm nào?"):
        actual = answer_frozen(question, [row])
        assert actual["data_status"] == "UNKNOWN" and not actual["knowledge_evidence"]


@pytest.mark.parametrize("question", [
    "Lễ hội vừa qua tại Huế đã có hoạt động nào?",
    "Lễ hội ở Huế thực tế đã có hoạt động nào?",
])
def test_announced_festival_is_not_an_outcome(answer_frozen, question):
    plan = claim("local:plan", "dst:hue", "Huế", "topic:19", "FESTIVAL",
                 "Chương trình dự kiến có biểu diễn buổi tối.")
    result = answer_frozen(question, [plan])
    assert result["intent"] == "CURRENT_EVENTS" and result["data_status"] == "UNKNOWN"
    assert "sắp tới" not in result["answer"].casefold() and not result["knowledge_evidence"]


@pytest.mark.parametrize("question", [
    "Hát Xoan Phú Thọ có nghi lễ và không gian diễn xướng ra sao?",
    "Hát Xoan tại Phú Thọ gắn với nghi lễ nào và thường diễn xướng tại đâu?",
])
def test_performance_context_reads_reviewed_frozen_claim(answer_frozen, question):
    entity = recognize("Phú Thọ")["entities"][0]
    value = "Hát Xoan gắn với nghi lễ mẫu. Không gian diễn xướng Hát Xoan tại đình mẫu."
    valid = claim("local:art", entity["entity_id"], entity["name"], "topic:18", "CULTURE", value)
    result = answer_frozen(question, [valid])
    assert result["intent"] == "CULTURE" and result["data_status"] == "VERIFIED"
    assert result["answer"] == value
    for wrong in ({**valid, "entity_id": "dst:hue"}, {**valid, "status": "REVOKED"}):
        assert answer_frozen(question, [wrong])["data_status"] == "UNKNOWN"
    ritual = value.split(".")[0]
    partial = answer_frozen(question, [{**valid, "value": ritual}])
    assert partial["data_status"] == "PARTIAL"
    assert partial["answer_scope_gaps"] == ["không gian diễn xướng"]
    assert partial["knowledge_evidence"][0]["fact"] == ritual


def test_group_islands_and_comparison_keep_two_scopes(answer_frozen):
    single = recognize("Cụm đảo Cát Bà nằm ở địa phương nào?")
    assert not single["entities"] and single["unresolved_geographic_mentions"]
    island = ("rec:3b195ea5a9463d762f97", "ISLAND")
    archipelago = ("poi:cat-ba-archipelago", "ARCHIPELAGO")
    for question, ordered in (
        ("Đảo Cát Bà và quần đảo Cát Bà khác nhau ra sao?", [island, archipelago]),
        ("Quần đảo Cát Bà khác với đảo Cát Bà như thế nào?", [archipelago, island]),
    ):
        result = recognize(question)
        assert result["purpose"] == "COMPARE"
        assert result["status"] == "RECOGNIZED" and not result.get("unresolved_geographic_mentions")
        assert [(e["entity_id"], e["entity_type"]) for e in result["entities"]] == ordered
        answer = answer_frozen(question, [])
        assert [(s["entity_id"], s["entity_type"]) for s in answer["subjects"]] == ordered
        assert answer["data_status"] == "UNKNOWN" and not answer["knowledge_evidence"]
    for question in ("Đảo Cát Bà và cụm đảo Cát Bà khác nhau ra sao?",
                     "Cụm đảo Cát Bà khác với đảo Cát Bà như thế nào?"):
        result = recognize(question)
        assert result["purpose"] == "COMPARE" and result["status"] == "UNRESOLVED_SPECIFIC"
        assert [e["entity_id"] for e in result["entities"]] == [island[0]]
        assert result["unresolved_geographic_mentions"] == ["cụm đảo cát bà"]


def test_spoken_tour_uses_supplied_order():
    text = "Đoàn đã chốt ngày đầu ở Hà Nội, ngày kế tại Huế và ngày cuối tại Hội An."
    assert supplied_tour(text)
    days = JourneyIntelligenceEngine().parse_days(text)
    assert [d["day"] for d in days] == [1, 2, 3]
    assert "Huế" in days[1]["text"] and "Hội An" not in days[1]["text"]
    assert not supplied_tour("Lễ hội bắt đầu ngày đầu ở Huế và ngày tiếp theo ở Hội An?")
    effective, scoped, clarification = contextualize(
        "Nhắc lại điểm dừng ngày thứ hai theo lịch vừa gửi nhé.", {"journey_id": "fixture"})
    assert scoped and not clarification
    result = operational_followup(effective, {"operations": {"kind": "SUPPLIED_TOUR", "days": [
        {"day": 1, "source_text": "Hà Nội"}, {"day": 2, "source_text": "Huế"},
        {"day": 3, "source_text": "Hội An"}]}})
    assert "Huế" in result["answer"] and "Hội An" not in result["answer"]


def test_local_people_requires_an_identified_subject_and_reviewed_local_scope(answer_frozen):
    question = "Cho một ví dụ về cộng đồng cụ thể tại Huế và nêu một nét sinh hoạt của họ."
    overview = claim("local:overview", "dst:hue", "Huế", "overview", "DESTINATION",
                     "Huế có nhiều công trình. Người dân thường đi bộ gần thành.")
    unrelated_person = claim("local:person", "dst:hue", "Huế", "topic:15", "HISTORY",
                             "Người Mẫu từng làm việc tại Huế.") | {
                                 "claim_slot": "person:nguoi-mau", "claim_subject": "Người Mẫu",
                             }
    community = claim("local:community", "dst:hue", "Huế", "topic:17", "PEOPLE",
                      "Cộng đồng xóm Mẫu ở Huế duy trì nghề đan.") | {
                          "claim_slot": "community:xom-mau", "claim_subject": "Cộng đồng xóm Mẫu",
                      }
    assert answer_frozen(question, [overview, unrelated_person])["data_status"] == "UNKNOWN"
    result = answer_frozen(question, [overview, community])
    assert result["data_status"] == "VERIFIED" and result["answer"] == community["value"]
    for invalid in ({"status": "REVOKED"}, {"entity_id": "dst:other"},
                    {"claim_subject": "Cư dân"}, {"value": "Người dân có nhiều sinh hoạt."}):
        assert answer_frozen(question, [community | invalid])["data_status"] == "UNKNOWN"


def test_ritual_question_does_not_quote_only_the_announced_programme(answer_frozen):
    question = "Lễ hội ở Huế thường có nghi lễ truyền thống nào?"
    plan = claim("local:plan", "dst:hue", "Huế", "topic:19", "FESTIVAL",
                 "Lịch dự kiến ghi nghi lễ mẫu vào buổi sáng.")
    ritual = claim("local:ritual", "dst:hue", "Huế", "topic:19", "FESTIVAL",
                   "Nghi lễ truyền thống của lễ hội mẫu là đi rước vào ngày lệ.")
    assert answer_frozen(question, [plan])["data_status"] == "UNKNOWN"
    result = answer_frozen(question, [plan, ritual])
    assert result["data_status"] == "VERIFIED" and result["answer"] == ritual["value"]
    assert answer_frozen(question, [ritual | {"publication_authorized": False}])["data_status"] == "UNKNOWN"


def test_architecture_atomic_scope_keeps_revision_and_conflicts_in_either_order():
    from knowledge_synthesis import collect_facet

    def row(ident, slot, value, revision):
        return claim(ident, "dst:hue", "Huế", "topic:27", "ARCHITECTURE", value,
                     f"https://example.invalid/{ident}") | {"claim_slot": slot, "revision": revision}

    wall = row("first", "kinh-thanh:layout", "Kinh thành có ba vòng.", 3)
    twin = row("second", "kinh-thanh:layout", "Kinh thành có ba vòng.", 1)
    gate = row("third", "cong-mau:material", "Cổng mẫu xây bằng gạch.", 1)
    date = row("fourth", "cong-mau:designation", "Cổng mẫu được xếp hạng năm 2001.", 1)
    group = [wall, twin, gate, date]
    collect = lambda rows: collect_facet(rows, lambda item: item["value"], "topic:27")
    result, conflicts = collect(group)
    assert not conflicts and len(result) == 3
    assert collect(list(reversed(group))) == (result, conflicts)
    layout = next(fact for fact in result if fact["slot"] == "kinh-thanh:layout")
    assert layout["claim_revisions"] == [
        {"knowledge_id": "first", "revision": 3}, {"knowledge_id": "second", "revision": 1}]
    contradiction = row("fifth", "kinh-thanh:layout", "Kinh thành có hai vòng.", 4)
    partial, conflicts = collect(group + [contradiction])
    assert len(partial) == 2 and conflicts == ["kinh-thanh:layout"]
    assert collect(list(reversed(group + [contradiction]))) == (partial, conflicts)
    assert collect(group + [wall | {"claim_slot": None, "value": "Một đoạn tổng quan chưa tách."}])[1]


def test_missing_intro_retains_only_the_named_landmark_for_a_new_lookup():
    from chat_context import issue_context, read_context

    result = {"data_status": "UNKNOWN", "intent": "GENERAL_QA", "places": []}
    token = issue_context("fixture", 1, 1, result, message="Viết đoạn mở đầu ngắn về cầu ngói Thanh Toàn.")
    context = read_context("fixture", token, 1, 1)
    query, scoped, clarification = contextualize("Kiến trúc của cây cầu ấy thế nào?", context)
    assert "Cầu ngói Thanh Toàn" in query and not scoped and not clarification
    assert not result["places"] and "subjects" not in result
    for text in ("Viết đoạn mở đầu về cây cầu ấy.",
                 "Viết đoạn mở đầu về cầu ngói Thanh Toàn và Thánh địa Mỹ Sơn."):
        token = issue_context("fixture", 1, 1, result, message=text)
        context = read_context("fixture", token, 1, 1)
        assert not context["subjects"]


@pytest.mark.parametrize(("question", "status", "gaps"), [
    ("Hò Mẫu tại Hà Nội thường được biểu diễn ở không gian nào, gắn với nghi thức nào?", "VERIFIED", []),
    ("Tại Hà Nội, người dân hò Mẫu ở đâu và trong dịp lễ nào?", "PARTIAL", ["dịp tổ chức"]),
    ("Ở Hà Nội, loại hình hò Mẫu có ý nghĩa gì với cộng đồng?", "UNKNOWN", ["ý nghĩa cộng đồng"]),
    ("Hò Mẫu ở Huế gắn với không gian diễn xướng nào?", "UNKNOWN", ["không gian diễn xướng"]),
    ("Không gian diễn xướng hò Mẫu Hà Nội gắn với nghi lễ nào?", "VERIFIED", []),
])
def test_performance_answer_keeps_only_supported_local_facets(answer_frozen, question, status, gaps):
    entity = recognize("Hà Nội")["entities"][0]
    row = claim("local:chant", entity["entity_id"], entity["name"], "topic:18", "CULTURE",
                "Hò Mẫu gắn với nghi thức mẫu. Không gian diễn xướng Hò Mẫu tại đình mẫu.")
    result = answer_frozen(question, [row])
    assert (result["intent"], result["data_status"], result.get("answer_scope_gaps", [])) == ("CULTURE", status, gaps)
    assert bool(result["knowledge_evidence"]) == (status != "UNKNOWN")
    assert ("đình mẫu" in result["answer"]) == (status != "UNKNOWN")
    if status == "PARTIAL":
        assert "nghi thức mẫu" not in result["answer"]
    for gap in gaps:
        assert gap in result["answer"]


@pytest.mark.parametrize("review", [True, False])
def test_inscription_disabled_never_loads_typed_claims(answer_frozen, monkeypatch, review):
    import knowledge_layer
    from unittest.mock import Mock

    row = heritage("949", "dst:my-son", "Mỹ Sơn", "Thánh địa Mỹ Sơn", 1999)
    question = "Thánh địa Mỹ Sơn được UNESCO ghi danh Di sản thế giới năm nào?"
    monkeypatch.setenv("HDVIA_PUBLISHED_COGNITION", "0")
    load = Mock(return_value=(row,))
    monkeypatch.setattr(knowledge_layer, "load_typed_claims", load)
    result = (answer_frozen(question, [row]) if review else
              ConversationIntelligenceEngine().answer(question, allow_inline_research=False))
    assert load.call_count == 0
    assert result["data_status"] == "UNKNOWN" and not result["knowledge_evidence"]


@pytest.mark.parametrize("variant", ["question", "negation", "correction", "alternate"])
def test_inscription_withholds_nonaffirmative_or_conflicting_year(answer_frozen, variant):
    row = heritage("949", "dst:my-son", "Mỹ Sơn", "Thánh địa Mỹ Sơn", 1999)
    rows = [row]
    if variant == "question":
        rows = [{**row, "value": row["value"].rstrip(".") + "?"}]
    elif variant == "negation":
        rows = [{**row, "value": row["value"] + " Thánh địa Mỹ Sơn không được UNESCO ghi danh năm 1999."}]
    elif variant == "correction":
        rows = [{**row, "value": row["value"] + " Đính chính: Năm UNESCO ghi danh Thánh địa Mỹ Sơn là 2001."}]
    elif variant == "alternate":
        rows.append({**row, "knowledge_id": "local:alternate-inscription", "revision": 3,
                     "value": row["value"].replace("1999", "2001")})
    result = answer_frozen("Thánh địa Mỹ Sơn được UNESCO ghi danh năm nào?", rows)
    assert result["data_status"] == "UNKNOWN" and result["knowledge_evidence"] == []


def test_inscription_cites_only_the_inscription_sentence(answer_frozen):
    title = "Thành nhà Hồ"
    row = heritage("1358", "rec:13a136a0b4f20e3604ed", title, title, 2011)
    source = {**row, "value": f"{title} được xây dựng năm 1397. " + row["value"]}
    result = answer_frozen(f"{title} ở Thanh Hóa được UNESCO ghi danh năm nào?", [source])
    assert result["data_status"] == "VERIFIED" and result["answer"] == row["value"]
    assert result["knowledge_evidence"][0]["fact"] == row["value"]
    overview = claim("local:province-overview", "rec:2fa6d438d79eb4403b39", "Thanh Hóa",
                     "overview", "DESTINATION", "Thanh Hóa có di tích thành cổ.")
    missing = answer_frozen(f"{title} ở Thanh Hóa được UNESCO ghi danh năm nào?", [overview])
    assert missing["data_status"] == "UNKNOWN" and not missing["knowledge_evidence"]


@pytest.mark.parametrize("question", [
    "Lễ Khao lề thế lính Hoàng Sa ở tỉnh Quảng Ngãi có ý nghĩa và những nghi thức gì?",
    "Ý nghĩa và các nghi lễ của lễ Khao lề thế lính Hoàng Sa tại Lý Sơn là gì?",
    "Le Khao le the linh Hoang Sa o tinh Quang Ngai co y nghia va nhung nghi thuc gi?",
])
def test_named_ritual_profile_is_not_sovereignty(answer_frozen, question):
    result = answer_frozen(question, [])
    assert result["intent"] == "FESTIVAL"
    assert result["data_status"] == "UNKNOWN"
    assert set(result["answer_scope_gaps"]) == {"ý nghĩa", "nghi thức"}
    assert not result["knowledge_evidence"]


@pytest.mark.parametrize("question", [
    "Hoàng Sa thuộc nước nào?",
    "Hoàng Sa và Trường Sa thuộc chủ quyền nước nào?",
    "Lễ Khao lề thế lính Hoàng Sa ở tỉnh Quảng Ngãi có ý nghĩa và những nghi thức gì? Hoàng Sa thuộc nước nào?",
])
def test_named_ritual_profile_does_not_override_sovereignty(answer_frozen, question):
    from festival_outcomes import ritual_profile_request
    assert not ritual_profile_request(question)
    assert answer_frozen(question, [])["intent"] == "SOVEREIGNTY"


def test_named_ritual_profile_keeps_locality_and_partial_evidence(answer_frozen):
    island = "Lễ Khao lề thế lính Hoàng Sa tại Lý Sơn có ý nghĩa và các nghi thức gì?"
    province = "Lễ Khao lề thế lính Hoàng Sa ở tỉnh Quảng Ngãi có ý nghĩa và những nghi thức gì?"
    entity = recognize(island)["entities"][0]
    row = claim("local:ceremony", entity["entity_id"], "Lý Sơn", "topic:19", "FESTIVAL",
                "Lễ Khao lề thế lính Hoàng Sa tại Lý Sơn nhằm tưởng nhớ các hùng binh Hoàng Sa. "
                "Một nghi thức tiêu biểu là đọc văn tế.") | {"festival_evidence_kind": "CULTURAL_PROFILE"}
    result = answer_frozen(island, [row])
    assert result["intent"] == "FESTIVAL"
    assert result["data_status"] == "PARTIAL"
    assert result["knowledge_evidence"]
    assert "danh mục đầy đủ các nghi thức" in result["answer_scope_gaps"]
    assert answer_frozen(province, [row])["data_status"] == "UNKNOWN"
    assert answer_frozen(island, [row | {"publication_authorized": False}])["data_status"] == "UNKNOWN"


@pytest.mark.parametrize(("question", "fields"), [
    ("Lễ Khao lề thế lính Hoàng Sa ở Quảng Ngãi có ý nghĩa và những nghi thức gì?", {"ý nghĩa", "nghi thức"}),
    ("Ý nghĩa và nghi thức của Lễ Khao lề thế lính Hoàng Sa là gì?", {"ý nghĩa", "nghi thức"}),
    ("Lễ Khao lề thế lính Hoàng Sa ở Lý Sơn có ý nghĩa gì?", {"ý nghĩa"}),
    ("Nghi thức của lễ Khao lề thế lính Hoàng Sa ở Lý Sơn gồm những gì?", {"nghi thức"}),
    ("Ý nghĩa của lễ Khao lề thế lính Hoàng Sa tại Lý Sơn là gì?", {"ý nghĩa"}),
    ("Lễ hội Khao lề thế lính Hoàng Sa tại Lý Sơn có các nghi lễ nào?", {"nghi thức"}),
    ("Nghi lễ và ý nghĩa của lễ Khao lề thế lính Hoàng Sa tại đảo Lý Sơn là gì?", {"ý nghĩa", "nghi thức"}),
    ("Nghi thuc cua le Khao le the linh Hoang Sa o Ly Son gom nhung gi?", {"nghi thức"}),
])
def test_named_ritual_profile_respects_requested_facets(answer_frozen, question, fields):
    result = answer_frozen(question, [])
    assert result["intent"] == "FESTIVAL"
    assert result["data_status"] == "UNKNOWN"
    assert set(result["answer_scope_gaps"]) == fields
    assert not result["knowledge_evidence"]
    if not result["subjects"]:
        assert "địa phương nào" in result["answer"]


@pytest.mark.parametrize("question", [
    "Lễ Khao lề thế lính Hoàng Sa ở Lý Sơn có ý nghĩa gì? Hoàng Sa thuộc nước nào?",
    "Nghi thức của lễ Khao lề thế lính Hoàng Sa ở Lý Sơn gồm những gì, và Trường Sa thuộc nước nào?",
    "Lễ Khao lề thế lính Hoàng Sa ở Lý Sơn năm 2025 có nghi thức gì?",
    "Lễ Khao lề thế lính Hoàng Sa ở Lý Sơn có chủ quyền của nước nào?",
    "Lễ Khao lề thế lính Hoàng Sa ở địa điểm khác có ý nghĩa gì?",
])
def test_named_ritual_profile_does_not_swallow_other_requests(question):
    from festival_outcomes import ritual_profile_request
    assert not ritual_profile_request(question)


def test_named_ritual_profile_never_infers_missing_location(answer_frozen):
    entity = recognize("Lễ Khao lề thế lính Hoàng Sa tại Lý Sơn có ý nghĩa gì?")["entities"][0]
    row = claim("local:ceremony", entity["entity_id"], "Lý Sơn", "topic:19", "FESTIVAL",
                "Lễ Khao lề thế lính Hoàng Sa tại Lý Sơn nhằm tưởng nhớ các hùng binh Hoàng Sa. "
                "Một nghi thức tiêu biểu là đọc văn tế.") | {"festival_evidence_kind": "CULTURAL_PROFILE"}
    for question in (
        "Ý nghĩa và nghi thức của Lễ Khao lề thế lính Hoàng Sa là gì?",
        "Lễ Khao lề thế lính Hoàng Sa ở Quảng Ngãi có ý nghĩa và những nghi thức gì?",
    ):
        result = answer_frozen(question,[row])
        assert result["data_status"] == "UNKNOWN"
        assert not result["knowledge_evidence"]
    result = answer_frozen("Nghi thức của lễ Khao lề thế lính Hoàng Sa ở Lý Sơn gồm những gì?",[row])
    assert result["data_status"] == "PARTIAL" and result["knowledge_evidence"]
