"""Inscription claims must identify a whole WHC property. Years here are synthetic."""
import unicodedata

import pytest

from answer_recovery import select_heritage_inscription
from knowledge_recognition import recognize
from test_reviewed_answer_scopes import answer_frozen, heritage


PROPERTIES = (
    ("1328", "Hoàng thành Thăng Long", "Khu trung tâm Hoàng thành Thăng Long – Hà Nội"),
    ("1438", "Tràng An", "Quần thể danh thắng Tràng An"),
    ("1732", "Yên Tử", "Quần thể di tích và danh thắng Yên Tử – Vĩnh Nghiêm – Côn Sơn, Kiếp Bạc"),
    ("951", "Phong Nha – Kẻ Bàng", "Vườn quốc gia Phong Nha – Kẻ Bàng"),
)


def fixture_row(code, label, property_name):
    entity, = recognize(label)["entities"]
    row = heritage(code, entity["entity_id"], label, label, 2002)
    row["value"] = f"UNESCO đã ghi danh {property_name} vào năm 2002."
    return row


@pytest.mark.parametrize("code,label,full", PROPERTIES)
def test_reads_only_the_linked_property_sentence(answer_frozen, code, label, full):
    row = fixture_row(code, label, full)
    q = f"{label.replace('–', '-')} được UNESCO ghi danh năm nào?"
    for question in (q, unicodedata.normalize("NFD", q)):
        result = answer_frozen(question, [row])
        assert result["data_status"] == "VERIFIED" and result["answer"] == row["value"]
        evidence, = result["knowledge_evidence"]
        assert evidence["subject"] == full and evidence["source_urls"] == row["sources"]
        assert evidence["claim_revisions"] == [{"knowledge_id": row["knowledge_id"], "revision": 2}]


@pytest.mark.parametrize("label", ["Phong Nha - Ke Bang", "Phong Nha Ke Bang", "Phong Nha — Kẻ Bàng"])
def test_question_spelling_does_not_rewrite_approved_fact(label):
    row = fixture_row(*PROPERTIES[-1])
    q = f"UNESCO ghi danh {label} nam nao?" if label.isascii() else f"UNESCO ghi danh {label} năm nào?"
    result = select_heritage_inscription(q, recognize(q), [row])
    assert result and result["answer"] == row["value"]


@pytest.mark.parametrize("code,label,full", PROPERTIES)
def test_alias_is_not_a_substring_or_a_different_whc_listing(code, label, full):
    row = fixture_row(code, label, full)
    q = f"UNESCO ghi danh {label} năm nào?"
    other = fixture_row("9876", label, full)
    alternate = {**row, "knowledge_id": "qa:alternate",
                 "value": f"{label} được UNESCO ghi danh vào năm 2003."}
    for change in (
        {"value": f"UNESCO ghi danh khu vực gần {label} năm 2002."},
        {"value": f"UNESCO ghi danh {full} và Hội An năm 2002."},
        {"value": f"{full} chưa được UNESCO ghi danh năm 2002."},
        {"value": row["value"] + " UNESCO ghi danh " + label + " năm 2003."},
        {"entity_id": "dst:hue"}, {"heritage_subject": "Huế"}, {"publication_authorized": False},
        {"status": "REVOKED"}, {"sources": other["sources"], "provenance": other["provenance"]},
        {"knowledge_id": other["knowledge_id"]}, other,
    ):
        assert select_heritage_inscription(q, recognize(q), [{**row, **change}]) is None
    assert select_heritage_inscription(q, recognize(q), [row, alternate]) is None
    for subject in ("Vĩnh Nghiêm", "Hà Nội", label + " và Huế"):
        question = f"UNESCO ghi danh {subject} năm nào?"
        assert select_heritage_inscription(question, recognize(question), [row]) is None
