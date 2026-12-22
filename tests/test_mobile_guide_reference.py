import pytest
import unicodedata
from tests.test_conversation_issue59 import chat
from guide_reference import reference_reply


def test_iphone_sequence(chat):
    _, user = chat
    _, post = user("iphone")
    token = None
    for question, anchor in [
        ("thanh Hoá", "Pù Luông"),
        ("Vậy bạn có thể làm được gì", "Thanh Hóa"),
        ("Đà Nẵng", "cửa biển"),
        ("Tìm hiểu lịch sử của Đà Nẵng", "1858"),
        ("Tìm hiểu văn hóa của Đà Nẵng", "bả trạo"),
        ("Tìm hiểu ẩm thực của Đà Nẵng", "mì Quảng"),
    ]:
        result = post(question, token)
        assert anchor in result["answer"]
        assert result["result"]["data_status"] == "REFERENCE"
        assert question not in result["predicted_questions"]
        assert all(reference_reply(q) for q in result["predicted_questions"])
        if "làm được gì" in question:
            assert not result["reliability_notice"]
            assert token == result["context_token"]
        token = result["context_token"]


@pytest.mark.parametrize("query", ["thanh hoa", "Thanh Hoá", "Thanh Hóa", "tỉnh THANH HÓA", unicodedata.normalize("NFD","Thanh Hoá")])
def test_diacritics(query):
    assert reference_reply(query)["subjects"][0]["name"] == "Thanh Hóa"


@pytest.mark.parametrize("query", ["Thời tiết Đà Nẵng", "Đà Nẵng đến Huế", "Thanh Hóa 2 ngày",
                                    "Thanh Hoa Kỳ", "giá vé ở Đà Nẵng", "Thanh Hóa năm 2026",
                                    "Lịch sử Đà Nẵng năm 1858", "thành phố Thanh Hóa"])
def test_specialist_scope(query):
    assert reference_reply(query) is None


@pytest.mark.parametrize("query", ["Bạn làm được gì?", "HDVIA có thể giúp gì?", "Vậy bạn có thể làm được gì"])
def test_help(query):
    result = reference_reply(query)
    assert result["intent"] == "HELP"
    assert "lịch trình" in result["answer"]
