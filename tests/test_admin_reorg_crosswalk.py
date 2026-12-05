from admin_reorg_crosswalk import parse_official_markdown, validate_crosswalk_payload

def test_parser_preserves_whole_and_partial_predecessor_wording():
    md = """### Danh sách xã của tỉnh mẫu
Tại Nghị quyết số 1654/NQ-UBTVQH15, Ủy ban Thường vụ Quốc hội quyết nghị.
1\\. Sắp xếp toàn bộ diện tích tự nhiên của xã B và xã C thành xã mới có tên gọi là **xã A**.
2\\. Sắp xếp toàn bộ diện tích tự nhiên của xã D, một phần diện tích tự nhiên của xã E và phần còn lại của xã F thành xã mới có tên gọi là **xã G**.
"""
    rows = parse_official_markdown(md, "https://example.gov.vn/source")["records"]
    assert len(rows) == 2
    assert rows[0]["target_name"] == "xã A"
    assert rows[0]["resolution_number"] == "1654/NQ-UBTVQH15"
    assert rows[0]["relation_scope"].startswith("WHOLE")
    assert rows[1]["target_name"] == "xã G"
    assert rows[1]["relation_scope"].startswith("PARTIAL")
    assert "phần còn lại của xã F" in rows[1]["legal_provision"]

def test_parser_accepts_missing_spaces_and_normalizes_decomposed_vietnamese():
    md = """1.Sắp xếp toàn bộ diện tích của xã B thành xã mới có tên gọi làxã A.
2\\. Sắp xếp toàn bộ diện tích của xã C thành xã mới có tên gọi là **xã D**.
"""
    rows = parse_official_markdown(md, "https://example.gov.vn/source")["records"]
    assert [x["target_name"] for x in rows] == ["xã A", "xã D"]

def test_partial_area_is_never_marked_as_full_mapping():
    md = "1\\. Sắp xếp một phần diện tích tự nhiên của xã B thành xã mới có tên gọi là xã A."
    row = parse_official_markdown(md, "https://example.gov.vn/source")["records"][0]
    assert row["relation_scope"] == "PARTIAL_OR_REMAINDER_REQUIRES_LEGAL_REVIEW"
    assert row["publication_status"] == "CANDIDATE_NOT_PUBLISHED"

def test_validation_rejects_duplicate_ids_and_published_candidates():
    payload = {"records": [
        {"record_id":"x","target_name":"xã A","legal_provision":"text","source_url":"u","publication_status":"CANDIDATE_NOT_PUBLISHED"},
        {"record_id":"x","target_name":"xã B","legal_provision":"text","source_url":"u","publication_status":"PUBLISHED"},
    ]}
    errors = validate_crosswalk_payload(payload)
    assert any("record_id trùng" in x for x in errors)
    assert any("trạng thái xuất bản" in x for x in errors)
