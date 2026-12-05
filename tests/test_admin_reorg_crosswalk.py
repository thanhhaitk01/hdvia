from admin_reorg_crosswalk import parse_official_markdown, validate_crosswalk_payload, find_admin_history

def test_parser_preserves_partial_scope_and_bold_target():
    md = """### Danh sách xã của tỉnh mẫu
Tại Nghị quyết số 1654/NQ-UBTVQH15.
1\\. Sắp xếp một phần diện tích của xã B thành xã mới có tên gọi là **xã A**.
"""
    row = parse_official_markdown(md, "https://example.gov.vn")["records"][0]
    assert row["target_name"] == "xã A"
    assert row["relation_scope"].startswith("PARTIAL")
    assert row["predecessor_text"].endswith("xã B")

def test_historical_lookup_is_candidate_only():
    rows = [{"record_id":"r","target_name":"xã A","predecessor_text":"các xã B và C",
             "relation_scope":"PARTIAL_OR_REMAINDER_REQUIRES_LEGAL_REVIEW",
             "legal_provision":"text","source_url":"https://example.gov.vn",
             "publication_status":"CANDIDATE_NOT_PUBLISHED"}]
    result = find_admin_history("xã B", rows)
    assert result["matches"][0]["target_name"] == "xã A"
    assert result["matches"][0]["boundary_review_required"] is True

def test_validator_rejects_published_candidate():
    errors = validate_crosswalk_payload({"records":[{"record_id":"x","target_name":"xã A","legal_provision":"text","source_url":"u","publication_status":"PUBLISHED"}]})
    assert any("trạng thái xuất bản" in x for x in errors)
