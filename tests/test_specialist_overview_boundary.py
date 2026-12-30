"""Exact subject and requested aspect stay separate from destination overviews."""
import pytest

from selfqa_feedback_loop import offline
from test_reviewed_answer_scopes import answer_frozen, claim


CASES = (
    ("Đà Nẵng", "dst:da-nang", "topic:17", "PEOPLE",
     "Người làm nước mắm Nam Ô ở Đà Nẵng thường dùng loại cá nào?",
     "Người dân làng biển Nam Ô ở Đà Nẵng làm nghề đánh bắt hải sản và chế biến nước mắm. Loại cá thường được chọn để làm mắm ở đây là cá Liệt Mẫu."),
    ("Huế", "dst:hue", "topic:18", "CULTURE",
     "Tranh làng Sình ở Huế chỉ dùng để thờ cúng hay còn dùng để trang trí?",
     "Ở Huế, tranh làng Sình có cả loại dùng để thờ cúng và loại dùng để trang trí."),
    ("Phú Thọ", "rec:073521106b76957a5fd3", "topic:22", "CULTURE",
     "Một cuộc hát Xoan ở Phú Thọ thường có những chặng nào?",
     "Một cuộc hát Xoan truyền thống ở Phú Thọ có ba chặng. Mở đầu là Mở Mẫu. Tiếp đến là Giữa Mẫu. Cuối cùng là Kết Mẫu."),
    ("Thành nhà Hồ", "rec:13a136a0b4f20e3604ed", "topic:27", "ARCHITECTURE",
     "Khu di sản Thành nhà Hồ có những bộ phận nào?",
     "Phạm vi di sản Thành nhà Hồ gồm Cổng Mẫu và Thành Mẫu."),
    ("Thành nhà Hồ", "rec:13a136a0b4f20e3604ed", "topic:01", "GEOGRAPHY",
     "Thành nhà Hồ nằm giữa hai dòng sông nào?",
     "Thành nhà Hồ nằm giữa hai dòng sông là sông Lam Mẫu và sông Mây Mẫu."),
    ("Vịnh Hạ Long", "rec:6b47a29bc2d37589f2b7", "topic:17", "PEOPLE",
     "Một số ngư dân Cửa Vạn trên vịnh Hạ Long có sinh kế gì gắn với du lịch?",
     "Một số gia đình ngư dân Cửa Vạn làm nghề chèo đò đưa khách tham quan làng chài trên vịnh Hạ Long."),
    ("Quảng Ngãi", "rec:447e8be38c9a259a1644", "topic:17", "PEOPLE",
     "Quảng Ngãi có những cộng đồng cư dân nào?",
     "Cộng đồng Bến Đèn Mẫu là một cộng đồng tại Quảng Ngãi."),
    ("Thành phố Hồ Chí Minh", "adm:79", "topic:15", "HISTORY",
     "Thành phố Hồ Chí Minh có những nhân vật lịch sử nào?",
     "Nhân vật Bút Mẫu có ghi chép về thời gian sinh sống ở Thành phố Hồ Chí Minh."),
)


def witnesses(case):
    name, entity, topic, domain, question, fact = case
    overview = claim("qa:overview", entity, name, "overview", "DESTINATION",
                     f"{name} có phòng trưng bày cảnh quan Mẫu.",
                     "https://example.invalid/overview")
    exact = claim("qa:detail", entity, name, topic, domain, fact,
                  "https://example.invalid/detail") | {"question": question}
    # Specialist routes now require the actual reviewed source contract,
    # not a synthetic legacy topic label or an unbound provenance URL.
    if case in CASES[:6]:
        exact.update(scope="Synthetic QA only", origin_candidate_ids=[1],
                     curator_approved_for_publication=True,
                     identity_resolution_status="SAME_ENTITY_CONFIRMED",
                     rights_status="ORIGINAL_FACT_SUMMARY_WITH_ATTRIBUTION")
        exact["provenance"][0].update(status="VERIFIED", entity_id=entity, topic_id=topic,
                                      revision=2, review_method="PUBLISHER_PAGE_TEXT",
                                      accessed_at="2025-01-01")
    elif topic == "topic:17":
        exact.update(claim_slot="community:ben-den-mau", claim_subject="Cộng đồng Bến Đèn Mẫu")
    elif topic == "topic:15":
        exact.update(claim_slot="person:but-mau", claim_subject="Nhân vật Bút Mẫu")
    return question, overview, exact


@pytest.mark.parametrize("case", CASES, ids=("ingredients", "craft-use", "performance", "components",
                                          "rivers", "livelihoods", "people-community", "people-person"))
def test_specialist_can_only_verify_its_own_evidence(answer_frozen, case):
    question, overview, exact = witnesses(case)
    wrong_subject = exact | {"entity_id": "qa:different-place"}
    wrong_request = exact | {"question": "Giới thiệu tổng quan", "claim_slot": "overview"}
    with offline():
        for claims in ([], [overview], [overview | {"status": "REVOKED"}],
                       [overview, exact | {"status": "PENDING_REVIEW"}],
                       [overview, exact | {"status": "REVOKED"}],
                       [overview, wrong_subject], [overview, wrong_request]):
            result = answer_frozen(question, claims)
            assert result["data_status"] in {"UNKNOWN", "REFERENCE"}, result
            assert overview["value"] not in result["answer"]
            assert not result["knowledge_evidence"]
        if case in CASES[:6]:
            for field in ("identity_resolution_status", "curator_approved_for_publication", "rights_status", "scope"):
                legacy = {key: val for key, val in exact.items() if key != field}
                result = answer_frozen(question, [overview, legacy])
                assert result["data_status"] in {"UNKNOWN", "REFERENCE"}
                assert not result["knowledge_evidence"]
        for claims in ([exact], [overview, exact], [exact, overview]):
            result = answer_frozen(question, claims)
            assert result["data_status"] == "VERIFIED", result
            assert exact["value"] in result["answer"]
            evidence, = result["knowledge_evidence"]
            assert evidence["claim_key"] == exact["topic_id"]
            assert evidence["entity_id"] == exact["entity_id"]
            assert evidence["source_urls"] == exact["sources"]
            assert evidence["claim_revisions"] == [{"knowledge_id": exact["knowledge_id"], "revision": 2}]
        introduction = answer_frozen("Giới thiệu về " + overview["entity"], [overview])
        assert introduction["data_status"] in {"PARTIAL", "REFERENCE", "VERIFIED"}
        assert overview["value"] in introduction["answer"]


def test_craft_scope_keeps_the_supported_use_while_holding_the_other(answer_frozen):
    question, overview, exact = witnesses(CASES[1])
    exact = exact | {"value": "Ở Huế, tranh làng Sình có loại dùng để thờ cúng."}
    with offline():
        answer = answer_frozen(question, [overview, exact])
    assert answer["data_status"] == "PARTIAL"
    assert exact["value"] in answer["answer"]
    assert "trang trí" in " ".join(answer["answer_scope_gaps"])
    assert {url for item in answer["knowledge_evidence"] for url in item["source_urls"]} == set(exact["sources"])


@pytest.mark.parametrize("question,name,entity", [
    ("Các nhóm cư dân nào đang sinh sống ở Lý Sơn?", "Lý Sơn", "rec:c0e1b859c5d405fc997b"),
    ("Khu di tích Mỹ Sơn gồm những hạng mục nào?", "Mỹ Sơn", "dst:my-son"),
])
def test_fresh_specialist_questions_do_not_take_the_overview(answer_frozen, question, name, entity):
    overview = claim("qa:overview", entity, name, "overview", "DESTINATION",
                     "Có phòng trưng bày cảnh quan Mẫu.", "https://example.invalid/overview")
    with offline():
        result = answer_frozen(question, [overview])
    assert result["data_status"] in {"UNKNOWN", "REFERENCE"}
    assert overview["value"] not in result["answer"]


def test_city_bay_and_province_island_do_not_share_claims(answer_frozen):
    from knowledge_recognition import recognize

    bay_question, _, bay = witnesses(CASES[5])
    city = claim("qa:city", "dst:ha-long", "Hạ Long", bay["topic_id"], "PEOPLE",
                 "Cư dân Mẫu trong thành phố làm nghề lưới.") | {"question": bay_question}
    province_question = "Tỉnh Quảng Ngãi có những cộng đồng cư dân nào?"
    county = recognize("Tỉnh Quảng Ngãi")["entities"][0]
    island = recognize("Lý Sơn")["entities"][0]
    _, _, community = witnesses(CASES[6])
    province = community | {"entity_id": county["entity_id"], "entity": county["name"]}
    island_claim = community | {"knowledge_id": "qa:island", "entity_id": island["entity_id"], "entity": island["name"]}
    with offline():
        for question, wrong, exact in ((bay_question, city, bay), (province_question, island_claim, province)):
            first = answer_frozen(question, [wrong])
            assert first["data_status"] in {"UNKNOWN", "REFERENCE"}
            assert not first["knowledge_evidence"]
            result = answer_frozen(question, [wrong, exact])
            evidence, = result["knowledge_evidence"]
            assert evidence["entity_id"] == exact["entity_id"]



def test_specialist_missing_span_id_declines_without_crashing():
    from knowledge_recognition import recognize
    from local_detail_scope import detail_job
    from site_event_detail import site_detail_plan

    for question in (CASES[1][4], "Ngư dân Huế kính gọi loài vật nào là ông Mẫu?"):
        recognition = recognize(question)
        assert len(recognition["mention_spans"]) == 1
        for malformed in ({key: value for key, value in recognition["mention_spans"][0].items()
                            if key != "entity_id"},
                           {**recognition["mention_spans"][0], "entity_id": "qa:wrong"}):
            incomplete = {**recognition, "mention_spans": [malformed]}
            assert site_detail_plan(question, incomplete) is None
            assert detail_job(question, incomplete) is None


def test_partial_craft_exact_scope_is_not_a_full_answer(answer_frozen):
    question, overview, exact = witnesses(CASES[1])
    one_role = exact | {"value": "Ở Huế, tranh làng Sình có loại dùng để trang trí."}
    with offline():
        result = answer_frozen(question, [overview, one_role])
        assert result["data_status"] == "PARTIAL"
        assert one_role["value"] in result["answer"]
        assert "thờ cúng" in " ".join(result["answer_scope_gaps"])
        for held in (one_role | {"curator_approved_for_publication": False},
                     one_role | {"value": "Ở Huế, tranh làng khác có loại dùng để trang trí."},
                     one_role | {"value": "Ở Huế, tranh làng Sình có thể dùng để trang trí."},
                     one_role | {"status": "REVOKED"}):
            invalid = answer_frozen(question, [overview, held])
            assert invalid["data_status"] in {"UNKNOWN", "REFERENCE"}
            assert not invalid["knowledge_evidence"]
        disputed = answer_frozen(question, [overview, one_role, exact | {"knowledge_id": "qa:second-detail"}])
        assert disputed["data_status"] in {"UNKNOWN", "REFERENCE"}
        assert not disputed["knowledge_evidence"]
