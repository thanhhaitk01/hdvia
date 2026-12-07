from destination_dossier_engine import build_destination_dossier, render_destination_dossier
from guide_narration_engine import build_narration_prompt, generate_guide_narration

def sample_card():
    return {
        "name": "Địa phương mẫu", "overview": "Tổng quan đã có trong danh mục.",
        "history": "", "culture": "Có tư liệu văn hóa.", "food": "",
        "highlights": ["Điểm A", "Điểm B"], "knowledge_status": "CURATED",
        "knowledge_blocks": [
            {"domain": "history", "title": "Lịch sử mẫu", "extract": "Tư liệu lịch sử tham khảo.", "source": "Nguồn A", "status": "REFERENCE"},
            {"domain": "economy", "title": "Kinh tế mẫu", "extract": "Tư liệu kinh tế tham khảo.", "source": "Nguồn B", "status": "CANDIDATE"},
            {"domain": "food", "title": "Món ăn", "extract": "Món ăn được nêu trong tư liệu.", "source": "Nguồn C", "status": "REFERENCE"},
        ], "related_entities": [], "web_sources": []
    }

def test_dossier_has_national_profile_sections_and_preserves_evidence_status():
    dossier = build_destination_dossier(sample_card())
    assert dossier["coverage"]["total_sections"] == 11
    assert dossier["sections"]["history"][0]["status"] == "REFERENCE"
    assert dossier["sections"]["economy"][0]["status"] == "CANDIDATE"
    assert dossier["sections"]["attractions"]
    assert dossier["sections"]["food"]
    assert any(x["section"] == "festivals" for x in dossier["coverage"]["missing"])
    assert "Nội dung chưa đủ tư liệu xác minh" in render_destination_dossier(dossier)

def test_narration_prompt_is_bounded_and_evidence_first():
    prompt = build_narration_prompt(build_destination_dossier(sample_card()), minutes=8, audience="khách quốc tế")
    assert "Không tự tạo ngày tháng" in prompt
    assert "khách quốc tế" in prompt
    assert "REFERENCE" in prompt
    assert len(prompt) <= 11000

def test_narration_fails_closed_without_provider():
    result = generate_guide_narration(None, build_destination_dossier(sample_card()))
    assert result["ok"] is False
    assert result["status"] == "NOT_CONFIGURED"

def test_current_administrative_registry_resolves_da_nang_and_quang_nam_alias():
    da_nang = build_destination_dossier({"name": "Đà Nẵng"})
    quang_nam_alias = build_destination_dossier({"name": "Quảng Nam"})
    assert da_nang["administrative_effective_date"] == "2025-07-01"
    assert "Quảng Nam" in da_nang["administrative_formed_from"]
    assert "Thành phố Đà Nẵng" in da_nang["sections"]["administration"][0]["text"]
    assert quang_nam_alias["administrative_effective_date"] == "2025-07-01"
    assert "Thành phố Đà Nẵng" in quang_nam_alias["sections"]["administration"][0]["text"]

def test_reference_warehouse_records_join_only_to_exact_place_and_keep_provenance():
    from destination_dossier_engine import reference_blocks_for_place
    records = [
        {"knowledge_id": "k1", "place": "Đà Nẵng", "topic": "itinerary_experience",
         "title": "Lịch trình tham khảo", "content": "Khung trải nghiệm được nguồn mô tả.",
         "source": "https://example.org/itinerary", "confidence": 0.86, "status": "REFERENCE",
         "updated_at": "2026-05-25T00:00:00Z", "keywords": ["Đà Nẵng"]},
        {"knowledge_id": "k2", "place": "Làng rau Trà Quế", "topic": "community_experience",
         "title": "Trải nghiệm cộng đồng", "content": "Tư liệu về làng rau.",
         "source": "https://example.org/tra-que", "confidence": 0.84, "status": "REFERENCE"},
    ]
    da_nang = reference_blocks_for_place("Đà Nẵng", records)
    assert len(da_nang) == 1
    assert da_nang[0]["domain"] == "attractions"
    assert da_nang[0]["knowledge_id"] == "k1"
    assert da_nang[0]["status"] == "REFERENCE"
    assert reference_blocks_for_place("Hội An", records) == []
    tra_que = reference_blocks_for_place("Làng rau Trà Quế", records)
    assert tra_que[0]["domain"] == "culture"

def test_reference_blocks_are_rendered_in_dossier_with_source_status():
    from destination_dossier_engine import reference_blocks_for_place
    blocks = reference_blocks_for_place("Đà Nẵng", [
        {"knowledge_id": "k1", "place": "Đà Nẵng", "topic": "itinerary_experience",
         "title": "Lịch trình tham khảo", "content": "Tư liệu lịch trình tham khảo.",
         "source": "https://example.org", "confidence": 0.86, "status": "REFERENCE"}
    ])
    dossier = build_destination_dossier({"name": "Đà Nẵng", "knowledge_blocks": blocks})
    row = dossier["sections"]["attractions"][0]
    assert row["status"] == "REFERENCE"
    assert row["confidence"] == 0.86
    assert row["source"] == "https://example.org"
    guide_blocks = reference_blocks_for_place("Đà Nẵng", [
        {"knowledge_id": "g1", "place": "Đà Nẵng", "topic": "guide_operations",
         "title": "An toàn vận hành", "content": "Tư liệu vận hành dành cho HDV.",
         "source": "https://example.org/guide", "confidence": 0.9, "status": "REFERENCE"}
    ])
    guide_dossier = build_destination_dossier({"name": "Đà Nẵng", "knowledge_blocks": guide_blocks})
    guide_row = guide_dossier["sections"]["guide_operations"][0]
    assert guide_row["knowledge_id"] == "g1"
    assert guide_row["source"] == "https://example.org/guide"

def test_historical_predecessor_lookup_returns_candidate_not_verified():
    from admin_reorg_crosswalk import find_admin_history
    records = [{
        "record_id": "r1", "target_name": "xã Tịnh Khê", "predecessor_text": "toàn bộ diện tích của các xã Tịnh Kỳ, Tịnh Châu và Tịnh Long",
        "resolution_number": "1655/NQ-UBTVQH15", "article_item_number": 1,
        "relation_scope": "WHOLE_OR_UNSPECIFIED_REQUIRES_REVIEW",
        "legal_provision": "Sắp xếp toàn bộ diện tích của các xã Tịnh Kỳ, Tịnh Châu và Tịnh Long thành xã mới có tên gọi là xã Tịnh Khê.",
        "source_url": "https://example.gov.vn", "publication_status": "CANDIDATE_NOT_PUBLISHED"
    }]
    old = find_admin_history("Tịnh Kỳ", records)
    assert old["status"] == "CANDIDATE_MATCHES"
    assert old["matches"][0]["match_role"] == "HISTORICAL_PREDECESSOR_CANDIDATE"
    assert old["matches"][0]["target_name"] == "xã Tịnh Khê"
    assert old["matches"][0]["boundary_review_required"] is True
    current = find_admin_history("xã Tịnh Khê", records)
    assert current["matches"][0]["match_role"] == "CURRENT_UNIT_CANDIDATE"

def test_single_word_historical_query_requires_more_context():
    from admin_reorg_crosswalk import find_admin_history
    result = find_admin_history("An", [])
    assert result["status"] == "NEEDS_MORE_CONTEXT"

def test_dossier_includes_historical_crosswalk_as_reference_only():
    from destination_dossier_engine import build_destination_dossier
    dossier = build_destination_dossier({"name": "xã Tịnh Khê"})
    assert dossier["administrative_history_status"] in {"CANDIDATE_REQUIRES_BOUNDARY_REVIEW", "NOT_FOUND"}
    if dossier["administrative_history_status"] != "NOT_FOUND":
        rows = dossier["sections"]["administration"]
        assert any("dữ liệu ứng viên" in x["title"] for x in rows)
        assert any(x["verified"] is False for x in rows)


def test_province_profile_is_not_misclassified_as_commune_history():
    dossier = build_destination_dossier({"name": "Hà Nội"})
    assert dossier["administrative_history_status"] == "NOT_FOUND"

def test_administrative_effective_date_distinct_from_snapshot_date():
    from province_data import load_provinces_current, resolve_province
    registry = load_provinces_current()
    da_nang = build_destination_dossier({"name": "Đà Nẵng"})
    assert da_nang["administrative_snapshot_date"] == registry["effective_date"]
    assert da_nang["administrative_effective_date"] == "2025-07-01"
    for admin in registry["provinces"]:
        if admin.get("effective_from"):
            dossier = build_destination_dossier({"name": admin["name"]})
            assert dossier["administrative_effective_date"] == admin["effective_from"]
            assert dossier["administrative_snapshot_date"] == registry["effective_date"]
