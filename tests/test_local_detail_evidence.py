"""Fictional, scope-bound examples used only inside the frozen reader."""
from copy import deepcopy
import pytest

from conversation_engine import ConversationIntelligenceEngine
from qa.evidence_assessment import _bound_text
from selfqa_feedback_loop import offline
from test_reviewed_answer_scopes import answer_frozen, claim


CRAFT = ("Ở làng nghề Bình Mẫu, Vĩnh Long, người dân dùng nguyên liệu gì tại chỗ để làm gạch ngói? "
         "Giải thích cho khách mối liên hệ với phù sa và dẫn nguồn cụ thể.")
FACT = ("Ở làng nghề Bình Mẫu, Vĩnh Long, người thợ dùng đất sét tại chỗ để làm gạch ngói. "
        "Phù sa mịn lắng đọng lâu ngày góp phần hình thành các mỏ đất sét.")
CASES = [
    (CRAFT, "topic:25", "CULTURE", FACT),
    ("Món nào ở Hội An được gọi là “đóa hoa tím”?", "topic:26", "FOOD",
     "Ở Hội An, bánh thử còn được gọi là bánh đóa hoa tím."),
    ("Ngư dân Cần Giờ kính gọi loài vật nào là cá Mẫu?", "topic:20", "RELIGION",
     "Cá Mẫu là tên ngư dân Cần Giờ kính gọi cá biển mẫu."),
    ("Trong hát Mẫu Phú Thọ, hát mời là gì?", "topic:18/customs", "CULTURE",
     "Trong hát Mẫu Phú Thọ, hát mời là hình thức giao lưu giữa hai nhóm."),
    ("Đồ chua kẹp trong bánh mì Huế thường là gì?", "topic:26", "FOOD",
     "Đồ chua kẹp trong bánh mì Huế thường có rau củ ngâm chua."),
]


def record(question, topic, domain, value):
    engine = ConversationIntelligenceEngine()
    rec = engine.recognition(question)
    place, = rec["entities"]
    r = claim("mock:local", place["entity_id"], place["name"], topic, domain, value)
    r.update(question=question, scope="Ví dụ kiểm thử", curator_approved_for_publication=True,
             identity_resolution_status="SAME_ENTITY_CONFIRMED",
             rights_status="ORIGINAL_FACT_SUMMARY_WITH_ATTRIBUTION", origin_candidate_ids=[21])
    for link in r["provenance"]:
        link.update(topic_id=topic, entity_id=r["entity_id"], revision=2,
                    review_method="PUBLISHER_PAGE_TEXT", status="VERIFIED")
    return r


@pytest.mark.parametrize("case", CASES)
def test_exact_approved_question_retains_all_pins(case, answer_frozen):
    question, topic, domain, fact = case
    with offline():
        row = record(*case)
        original = deepcopy(row)
        result = answer_frozen(question, [row])
    evidence, = result["knowledge_evidence"]
    assert result["intent"] == domain and result["intents"][0] == domain
    assert _bound_text(result["answer"], [evidence])
    assert row == original and evidence["claim_key"] == topic
    assert evidence["entity_id"] == row["entity_id"] and fact in evidence["fact"]
    assert row["scope"] in evidence["fact"]
    assert evidence["claim_revisions"] == [{"knowledge_id": "mock:local", "revision": 2}]
    assert evidence["source_urls"] == row["sources"]


@pytest.mark.parametrize("case", CASES)
def test_mismatched_value_or_unapproved_source_is_unusable(case, answer_frozen):
    with offline():
        row = record(*case)
        for bad in [
            dict(row, value="Tại đây còn có một điều thú vị."),
            dict(row, value="Chưa xác nhận. " + row["value"]),
            dict(row, question="Câu hỏi khác?"), dict(row, entity="Nơi khác"),
            dict(row, domain="OTHER"), dict(row, related_entity_id="other"),
            dict(row, rights_status="PENDING"), dict(row, curator_approved_for_publication=False),
            dict(row, identity_resolution_status="PENDING"), dict(row, conflict_count=1),
            dict(row, publication_authorized=False), dict(row, valid_from="2999-01-01"),
            dict(row, provenance=[dict(row["provenance"][0], revision=1)]),
            dict(row, provenance=[dict(row["provenance"][0], valid_from="2999-01-01")]),
            dict(row, provenance=[dict(row["provenance"][0], review_method="INDEXED_PUBLISHER_EXCERPT")]),
        ]:
            assert not answer_frozen(case[0], [bad])["knowledge_evidence"]
        other = dict(row, knowledge_id="mock:conflict", value="Tài liệu khác, chưa thống nhất.")
        for rows in ([row, other], [other, row]):
            assert not answer_frozen(case[0], rows)["knowledge_evidence"]


def test_material_is_not_a_recipe_or_a_historical_relationship(answer_frozen):
    with offline():
        result = answer_frozen(CRAFT, [])
        assert not result["knowledge_evidence"] and result["data_status"] == "UNKNOWN"
        assert "gạch ngói" in result["answer"] and "phù sa" in result["answer"]
        assert "nhân vật" not in result["answer"]
        assert result["cognition"]["topics"] == ["topic:25"]
        row = record(*CASES[0])
        for value in [FACT.split(".")[0] + ".", FACT.replace("gạch ngói", "gốm"),
                      FACT.replace("Bình Mẫu", "Bình Tây"), FACT.replace("đất sét.", "bãi cát."),
                      FACT.replace("người thợ dùng", "người thợ không dùng")]:
            assert not answer_frozen(CRAFT, [dict(row, value=value)])["knowledge_evidence"]
        for q in [CRAFT.replace("Bình Mẫu", "Bình Tây"), CRAFT.replace("gạch ngói", "gốm"),
                  CRAFT + " Giá hôm nay bao nhiêu?", CRAFT.replace("phù sa", "trấu")]:
            assert not answer_frozen(q, [row])["knowledge_evidence"]


@pytest.mark.parametrize("change", [
    {"origin_candidate_ids": [False]}, {"origin_candidate_ids": [0]},
    {"origin_candidate_ids": [1, 1]}, {"origin_candidate_ids": "fake"},
    {"event_date": "2999-01-01"}, {"scope": "  "}, {"scope": "Chưa được thẩm định"},
])
def test_invalid_record_does_not_gain_a_lineage(change, answer_frozen):
    with offline():
        example = record(*CASES[1])
        assert not answer_frozen(CASES[1][0], [dict(example, **change)])["knowledge_evidence"]


@pytest.mark.parametrize("change", [
    {"source": " "}, {"locator": "  "}, {"rights_status": "PENDING"},
    {"publication_status": "PENDING"}, {"curator_approved_for_publication": False},
    {"identity_resolution_status": "PENDING"}, {"valid_from": "2999-01-01"},
    {"publication_authorized": False}, {"conflicts": ["test"]},
])
def test_provenance_is_current_and_traceable(change, answer_frozen):
    with offline():
        row = record(*CASES[1])
        row["provenance"][0].update(change)
        assert not answer_frozen(CASES[1][0], [row])["knowledge_evidence"]


@pytest.mark.parametrize("i,value", [
    (1, "Ở Hội An, Đà Nẵng được gọi là bánh đóa hoa tím."),
    (1, "Ở Hội An, món gì đó còn được gọi là bánh đóa hoa tím."),
    (1, "Ở Hội An, bánh đóa hoa tím được gọi là bánh đóa hoa tím."),
    (2, "Cá Mẫu là tên ngư dân Cần Giờ kính gọi cá Mẫu."),
    (2, "Cá Mẫu là tên ngư dân Cần Giờ kính gọi loài nào đó."),
    (3, "Trong hát Mẫu Phú Thọ, hát mời là hình thức gì đó."),
    (4, "Đồ chua kẹp trong bánh mì Huế thường có thứ gì đó ngâm chua."),
])
def test_placeholder_is_not_an_answer(i, value, answer_frozen):
    with offline():
        assert not answer_frozen(CASES[i][0], [dict(record(*CASES[i]), value=value)])["knowledge_evidence"]


def test_typography_cannot_mask_conflicting_sources(answer_frozen):
    q = CASES[1][0]
    with offline():
        row = record(*CASES[1])
        for variant in (q.rstrip("?"), q.replace("?", "？"), q.replace("“", '"').replace("”", '"')):
            other = dict(row, knowledge_id="mock:two", question=variant, value="Chưa thống nhất.")
            assert not answer_frozen(q, [other, row])["knowledge_evidence"]
        broken = q.replace("”", '"')
        assert not answer_frozen(broken, [dict(row, question=broken)])["knowledge_evidence"]


@pytest.mark.parametrize("name", ["loài Đà Nẵng", "con vật", "loài động vật", "cá Mẫu"])
def test_incomplete_or_unrelated_animal_is_not_a_name(name, answer_frozen):
    with offline():
        row = record(*CASES[2])
        row["value"] = row["value"].replace("cá biển mẫu", name)
        assert not answer_frozen(CASES[2][0], [row])["knowledge_evidence"]


@pytest.mark.parametrize("query", ["Món ăn nào ở Hội An được gọi là bánh khác?", "Ẩm thực Hội An có gì?"])
def test_broad_requests_cannot_publish_pending_rights(query, answer_frozen):
    with offline():
        row = record(*CASES[1])
        assert not answer_frozen(query, [dict(row, rights_status="PENDING")])["knowledge_evidence"]


def test_different_food_names_can_share_a_word(answer_frozen):
    with offline():
        row = record(*CASES[1])
        row["value"] = row["value"].replace("bánh thử", "bánh hoa")
        assert answer_frozen(CASES[1][0], [row])["knowledge_evidence"]


def test_two_cups_explanation_keeps_the_publisher_and_limits(answer_frozen):
    q = "Vì sao có nơi ở Hạ Long dọn sữa chua hạt sen trong hai cốc?"
    fact = ("Báo Mẫu ghi nhận một cách phục vụ sữa chua hạt sen ở Hạ Long. "
            "Sữa chua lạnh được để riêng để khách có thể dùng cùng hạt sen ấm ở cốc thứ hai.")
    with offline():
        row = record(q, "topic:26", "FOOD", fact)
        row["scope"] = "Cách phục vụ từng được ghi nhận ở một quán, không khái quát thành thông lệ toàn vùng"
        row["provenance"][0]["source"] = "Báo Mẫu"
        result = answer_frozen(q, [row])
        assert result["intent"] == "FOOD" and fact in result["answer"] and row["scope"] in result["answer"]
        for value in (fact.split(".")[0] + ".", fact.replace("Báo Mẫu", "Báo Khác"),
                      fact.replace("để riêng", "trộn lại"), fact.replace("hạt sen ấm", "đậu đỏ ấm"),
                      fact.replace("cốc thứ hai", "đĩa thứ hai"), fact.replace("một cách", "mọi cách")):
            assert not answer_frozen(q, [dict(row, value=value)])["knowledge_evidence"]


@pytest.mark.parametrize("rights", [
    "PENDING", "REVIEW_REQUIRED", "DENIED", "REVOKED", "pending", "?", "", None, False, [],
])
@pytest.mark.parametrize("query", [
    "Món ăn nào ở Hội An được gọi là bánh khác?", "Ẩm thực Hội An có gì?", CASES[1][0],
])
def test_held_rights_never_surface_as_public_evidence(rights, query, answer_frozen):
    from knowledge_claims import citation_url, claim_citations, has_public_evidence
    with offline():
        row = record(*CASES[1])
        held = dict(row["provenance"][0], rights_status=rights)
        for candidate in (dict(row, rights_status=rights), dict(row, provenance=[held])):
            response = answer_frozen(query, [candidate])
            assert not response["knowledge_evidence"] and row["value"] not in response["answer"]
            assert not has_public_evidence(candidate)
            assert not claim_citations(candidate)
        assert not citation_url(held)


@pytest.mark.parametrize("reverse", [True, False])
@pytest.mark.parametrize("same", [True, False])
def test_another_source_cannot_clear_a_rights_hold(same, reverse, answer_frozen):
    from knowledge_claims import claim_citations, has_public_evidence
    with offline():
        row = record(*CASES[1])
        held = dict(row["provenance"][0], rights_status="DENIED")
        if not same:
            held["url"] = "https://example.invalid/other"
            row["sources"].append(held["url"])
        row["provenance"].append(held)
        if reverse:
            row["provenance"].reverse()
        assert not has_public_evidence(row)
        assert not claim_citations(row)
        result = answer_frozen("Ẩm thực Hội An có gì?", [row])
        assert not result["knowledge_evidence"]


def test_approved_attribution_and_legacy_source_without_status(answer_frozen):
    with offline():
        row = record(*CASES[1])
        for source in (row["provenance"][0], dict(row["provenance"][0], rights_status=row["rights_status"])):
            assert answer_frozen(CASES[1][0], [dict(row, provenance=[source])])["knowledge_evidence"]


@pytest.mark.parametrize("tail", [
    "bất kỳ", "bất kì", "này", "đó", "kia", "ấy", "thứ nhất hay thứ hai", "A và B", "A hoặc B",
    "chưa rõ", "đang chờ", "khác", "ở đây", "vân vân", "chưa xác định", "tương tự", "đại loại",
])
@pytest.mark.parametrize("i,original,base", [(1, "bánh thử", "bánh"), (2, "cá biển mẫu", "cá")])
def test_names_must_not_be_placeholders_or_choices(i, original, base, tail, answer_frozen):
    with offline():
        row = record(*CASES[i])
        row["value"] = row["value"].replace(original, f"{base} {tail}")
        assert not answer_frozen(CASES[i][0], [row])["knowledge_evidence"]


@pytest.mark.parametrize("item,valid", [
    ("bánh tròn và bánh dẹt", True),
    ("bánh tròn và bánh tròn", False),
    ("bánh tròn và bánh bất kỳ", False),
    ("bánh tròn và món khác", False),
])
def test_pair_must_name_two_different_dishes(item, valid, answer_frozen):
    with offline():
        row = record(*CASES[1])
        row["value"] = row["value"].replace("bánh thử", item)
        assert bool(answer_frozen(CASES[1][0], [row])["knowledge_evidence"]) == valid


@pytest.mark.parametrize("i,broad,original,base", [
    (1, "Ẩm thực Hội An có gì?", "bánh thử", "bánh"),
    (2, "Tín ngưỡng Cần Giờ có gì?", "cá biển mẫu", "cá"),
])
@pytest.mark.parametrize("tail", ["này", "ấy", "vô danh", "chưa rõ tên", "không rõ tên", "bất kỳ", "nọ", "gì đó"])
def test_placeholder_answer_is_not_a_general_fact(i, broad, original, base, tail, answer_frozen):
    with offline():
        row = record(*CASES[i])
        assert answer_frozen(broad, [row])["knowledge_evidence"]
        row["value"] = row["value"].replace(original, f"{base} {tail}")
        for q in [broad, CASES[i][0]]:
            reply = answer_frozen(q, [row])
            assert not reply["knowledge_evidence"] and row["value"] not in reply["answer"]
