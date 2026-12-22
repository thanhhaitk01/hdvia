"""Exercises the real signed conversation, source scope and unrelated requests."""
from urllib.parse import urlsplit
import pytest

from guide_study import STUDIES, HEADINGS, BY_NAME, study_reference, physical_study
from tests.test_conversation_issue59 import chat


@pytest.mark.parametrize("row", STUDIES, ids=lambda item:item["name"])
def test_study_source_scope(row):
    assert len(BY_NAME) == len(STUDIES) == 14
    assert len({url for url,_ in row["sources"]}) >= 2
    for url, keys in row["sources"]:
        assert url.startswith("https://") and urlsplit(url).path not in ("","/")
        assert set(keys.split()) <= set(HEADINGS)
    reading = study_reference("Nghiên cứu chuyên sâu về " + row["name"])
    assert reading["reference_scope"]["study_fields"] == list(HEADINGS)
    for field, title in HEADINGS.items():
        assert row[field] in reading["answer"]
        refs = {url for url, fields in row["sources"] if field in fields.split()}
        assert refs
        answer = study_reference(title + " của " + row["name"])
        assert answer and row[field] in answer["answer"]
        assert set(answer["guide_sources"]) == refs


@pytest.mark.parametrize("q", [
    "Giá vé tham quan Thánh địa Mỹ Sơn?", "Địa lý Hội An và Huế có giống nhau không?",
    "Địa chỉ chợ nổi Cái Răng", "Tràng An có mở cửa hôm nay?", "Sông Bạch Đằng đang có bão?",
    "Coi lịch sử đặt phòng Hội An", "Ai là chủ tịch nước Việt Nam hiện nay?",
    "Mỹ Sơn có bao nhiêu tháp gạch?", "Hội An có bao nhiêu nhà cổ?",
    "Vì sao có tên gọi Hội An?", "Vì sao Kinh thành Huế có tên gọi đó?",
    "Tại sao tháp gạch Mỹ Sơn đứng được đến ngày nay?", "Mỹ Sơn thuộc tỉnh nào?",
    "Lịch sử vé tham quan Tràng An", "So sánh lịch sử Hội An và Óc Eo",
    "Giải thích thủy triều trong trận Bạch Đằng năm 1288", "Vì sao Việt Nam có tên là Việt Nam?",
    "Tình hình thời tiết ở Hoàng thành Thăng Long", "Địa lý Mỹ Sơn thuộc tỉnh nào?",
    "Đường đến Mũi Cà Mau có ngập không?", None,123,
])
def test_study_must_not_displace_uncovered_queries(q):
    assert not study_reference(q)


@pytest.mark.parametrize("q,expected", [
    ("Vì sao bến cảng này có tên là Bến Nhà Rồng vậy?", ("Đôi rồng","nóc")),
    ("Vì sao Tràng An là di sản hỗn hợp?", ("con người","2014")),
    ("Kinh thành Huế xây năm nào?", ("1805","1832")),
    ("Thánh địa Mỹ Sơn thờ vị thần chính nào?", ("Shiva",)),
    ("Vì sao người dân trồng được ngô trên cao nguyên đá Đồng Văn?", ("gùi đất","đá")),
    ("Vì sao ở Chợ nổi Cái Răng người ta dùng cây bẹo?", ("từ xa","sào")),
    ("Địa lý Thánh địa Mỹ Sơn", ("Thu Bồn","Hội An")),
    ("Tại sao nhà buôn ở Hội An có hai mặt?", ("Tấn Ký","thuyền")),
    ("Nghiên cứu sâu lịch sử, địa lý, văn hoá Việt Nam", ("1010","đồi núi","Quan họ")),
    ("Nước ta có bao nhiêu dân tộc?", ("54",)),
    ("Kể chuyện lịch sử sông Bạch Đằng", ("938","981","1288")),
    ("Văn hóa sông Bạch Đằng", ("Tương truyền",)),
    ("Phân biệt năm 1975 và 1976 ở Việt Nam", ("2/7/1976","Quốc hội")),
])
def test_exact_detail(q, expected):
    result = study_reference(q)
    assert result and all(t in result["answer"] for t in expected)


def test_local_context_and_administrative_boundary(chat):
    _, create = chat
    _, ask = create("reader")
    _, other = create("another")
    first = ask("Lịch sử Thánh địa Mỹ Sơn")
    assert "thế kỷ IV" in first["answer"]
    token = first["context_token"]
    q = "Về địa lý thì nơi này thuộc lưu vực sông nào?"
    reply = ask(q, token)
    assert "Thu Bồn" in reply["answer"] and not reply["replace_workspace"]
    assert reply["result"]["data_status"] == "REFERENCE"
    assert "Thu Bồn" not in other(q,token)["answer"]
    assert "Thu Bồn" not in ask(q,token+"bad")["answer"]
    assert "Đà Nẵng" in ask("Mỹ Sơn thuộc tỉnh nào?",token)["answer"]
    assert not physical_study("Mỹ Sơn thuộc đơn vị hành chính nào?")
    assert "chi tiết nào" in ask("Vì sao vậy?",token)["answer"]
    assert "Meru" not in ask("Vì sao vậy?",token)["answer"]
