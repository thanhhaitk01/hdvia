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
