from knowledge_recognition import recognize
from test_reviewed_answer_scopes import answer_frozen, claim


def test_generic_current_change_can_reference_an_announcement_without_claiming_live_status(
        answer_frozen, monkeypatch):
    import reviewed_operational_changes

    def references(entity_id, domain, *, today):
        assert entity_id == "dst:da-nang" and domain == "CURRENT"
        return [{"event_date": today.isoformat(), "user_note": "Đầu mối thông báo đã công bố.",
                 "source_urls": ["https://example.invalid/announcement"]}]

    monkeypatch.setattr(reviewed_operational_changes, "research_references", references)
    for query in ("Thông tin nào về Đà Nẵng đã thay đổi gần đây và cần cập nhật?",
                  "Thông tin nào về Đà Nẵng đã thay đổi gần đây và cần xác minh lại?",
                  "Đà Nẵng có gì mới?"):
        result = answer_frozen(query, [])
        assert result["intent"] == "CURRENT_STATUS"
        assert result["data_status"] == "UNKNOWN" and not result["knowledge_evidence"]
        assert "https://example.invalid/announcement" in result["sources"]
    for query in ("Giờ mở cửa hôm nay ở Đà Nẵng có thay đổi gì?",
                  "Đà Nẵng có gì mới về lễ hội cuối tuần?"):
        assert "https://example.invalid/announcement" not in answer_frozen(query, [])["sources"]


def test_only_reviewed_seasonal_preparation_reads_a_scoped_safety_claim(answer_frozen):
    question = "Ở Huế có những rủi ro nào du khách cần lưu ý trước chuyến đi?"
    value = "Chuẩn bị áo mưa trong mùa mưa tại Huế."
    row = claim("qa:seasonal-scope", "dst:hue", "Huế", "topic:03", "RISK", value)
    row["claim_scope"] = "SEASONAL_TRAVEL_SAFETY"
    result = answer_frozen(question, [row])
    assert result["data_status"] == "REFERENCE"
    assert value in result["answer"] and "Kiểm tra lại thông báo chính thức" in result["answer"]
    evidence, = result["knowledge_evidence"]
    assert evidence["claim_revisions"] == [{"knowledge_id": row["knowledge_id"], "revision": 2}]
    for unsupported in ({**row, "claim_scope": None}, {**row, "entity_id": "dst:hanoi"},
                        {**row, "status": "REVOKED"}, {**row, "provenance": []}):
        assert value not in answer_frozen(question, [unsupported])["answer"]
    assert value not in answer_frozen(question.replace("trước chuyến đi", "hôm nay"), [row])["answer"]


def test_nearby_needs_exact_anchor_dated_relationship_and_scoped_source(answer_frozen):
    name = "Quảng Ngãi"
    other = "Núi Thiên Ấn"
    anchor, = recognize(name)["entities"]
    site, = recognize(other)["entities"]
    row = claim("qa:nearby", anchor["entity_id"], name, "topic:01", "GEOGRAPHY",
                f"Trong mô phỏng, {other} nằm gần {name}.")
    row.update(claim_scope="NEARBY_POI_RELATION", related_entity_id=site["entity_id"],
               related_entity_name=other, as_of="2025-01-01")
    row["provenance"][0]["related_entity_id"] = site["entity_id"]
    question = "Có địa danh nào lân cận Quảng Ngãi?"
    generic = dict(row, value="Hồ sơ thử ghi quan hệ lân cận giữa hai điểm.")
    held = answer_frozen(question, [generic])
    assert held["data_status"] == "UNKNOWN" and not held["knowledge_evidence"]
    result = answer_frozen(question, [row])
    assert result["data_status"] == "REFERENCE"
    assert "2025-01-01" in result["answer"] and other in result["answer"]
    assert "khoảng cách đường bộ" in result["answer"] and not result.get("route_alternatives")
    for unsupported in ({**row, "as_of": None}, {**row, "related_entity_id": "fake-id"},
                        {**row, "related_entity_name": "Đà Nẵng"}, {**row, "claim_scope": "ADMIN"},
                        {**row, "provenance": [{"url": row["sources"][0], "source": "QA", "locator":"1"}]}):
        assert row["value"] not in answer_frozen(question, [unsupported])["answer"]
    assert row["value"] not in answer_frozen("Những địa danh lân cận Quảng Ngãi vào năm 2024?", [row])["answer"]


def test_stopped_heritage_alias_reads_only_the_reviewed_property(answer_frozen):
    from test_hdvia_automation_heritage_recovery import QUESTION, ROW, URL, VALUE

    result = answer_frozen(QUESTION, [ROW])
    assert result["answer"] == VALUE and result["sources"] == [URL]
    assert result["data_status"] == "VERIFIED"
    assert result["knowledge_evidence"][0]["claim_revisions"] == [
        {"knowledge_id": ROW["knowledge_id"], "revision": 2}]


def test_stopped_heritage_does_not_adopt_uncertain_or_other_subjects(answer_frozen):
    from test_hdvia_automation_heritage_recovery import QUESTION, ROW, VALUE

    for question in ("Hội An được UNESCO ghi danh vào năm nào?",
                     "Chùa Cầu được UNESCO ghi danh vào năm nào?", QUESTION + " Giá vé hôm nay?"):
        assert VALUE not in answer_frozen(question, [ROW])["answer"]
    for rows in ([], [{**ROW, "publication_authorized": False}],
                 [{**ROW, "entity_id": "dst:hoi-an"}], [{**ROW, "provenance": []}],
                 [{**ROW, "status": "REVOKED"}]):
        assert VALUE not in answer_frozen(QUESTION, rows)["answer"]
