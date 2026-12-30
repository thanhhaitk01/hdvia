"""Fictional reviewed bundles, including cross-field retrieval and holds."""
from copy import deepcopy
import pytest
from test_reviewed_answer_scopes import answer_frozen
from test_site_event_detail import example_row
from selfqa_feedback_loop import offline

BUNDLES = (
    ("Bài khắc trên bia Mẫu ở Huế có bao nhiêu chữ và viết bằng chữ gì?",
     "Vì sao người ta phải tách bia Mẫu ở Huế ra khỏi vách núi?",
     "Bài khắc trên bia Mẫu ở Huế có 125 chữ Hán. Bia Mẫu ở Huế được tách khỏi vách núi để tránh bị ngập khi hồ thủy điện Mẫu tích nước. Bản sao bia Mẫu được đặt tại nhà Mẫu.",
     "topic:16", "HERITAGE", "dst:hue", "Huế",
     "Bài khắc trên bia Mẫu ở Huế có 125 chữ Hán.",
     "Bia Mẫu ở Huế được tách khỏi vách núi để tránh bị ngập khi hồ thủy điện Mẫu tích nước."),
    ("Ở Hội An, ngư dân Mẫu gắn với những nghề nào?",
     "Người làm nước mắm Mẫu ở Hội An thường dùng loại cá nào?",
     "Người dân làng biển Mẫu ở Hội An làm nghề đánh bắt hải sản và chế biến nước mắm. Loại cá thường được chọn để làm mắm ở đây là cá mẫu.",
     "topic:17", "PEOPLE", "dst:hoi-an", "Hội An",
     "Người dân làng biển Mẫu ở Hội An làm nghề đánh bắt hải sản và chế biến nước mắm.",
     "Người dân làng biển Mẫu ở Hội An làm nghề đánh bắt hải sản và chế biến nước mắm. Loại cá thường được chọn để làm mắm ở đây là cá mẫu."),
    ("Tháp phía nam ở Mẫu A, Hội An có bốn mặt, vậy lối vào ở mặt nào?",
     "Quan sát tường tháp Mẫu A ở Hội An có thể nhận thấy gì về vật liệu và cách xếp gạch?",
     "Ở tháp phía nam của Mẫu A, Hội An, cửa chính quay về hướng đông. Ba mặt còn lại là cửa giả. Trong kiến trúc tháp Mẫu A ở Hội An, gạch nung được ghép rất sát nhau và kết hợp với đá mẫu.",
     "topic:27", "DESTINATION", "dst:hoi-an", "Hội An",
     "Ở tháp phía nam của Mẫu A, Hội An, cửa chính quay về hướng đông. Ba mặt còn lại là cửa giả.",
     "Trong kiến trúc tháp Mẫu A ở Hội An, gạch nung được ghép rất sát nhau và kết hợp với đá mẫu."),
)


def bundle_row(bundle):
    first, _, value, facet, domain, eid, name, *_ = bundle
    r = example_row((first,value,facet,domain,eid,name))
    r["origin_candidate_ids"] = [1,2]
    return r

@pytest.mark.parametrize("bundle", BUNDLES)
def test_source_sentence_projection_keeps_original_identity_and_revision(bundle, answer_frozen):
    row = bundle_row(bundle)
    original = deepcopy(row)
    with offline():
        for q, excerpt in zip(bundle[:2], bundle[-2:]):
            result = answer_frozen(q,[row])
            assert result["data_status"] == "VERIFIED"
            ev, = result["knowledge_evidence"]
            assert ev["fact"].startswith(excerpt)
            assert ev["entity_id"] == row["entity_id"] and ev["claim_key"] == row["topic_id"]
            assert ev["claim_revisions"] == [{"knowledge_id":row["knowledge_id"],"revision":row["revision"]}]
            assert ev["source_urls"] == row["sources"] and excerpt in result["answer"]
            if excerpt != row["value"]:
                assert not ev["fact"].startswith(row["value"])
        assert row == original

@pytest.mark.parametrize("bundle", BUNDLES)
def test_cross_field_holds_without_scope_provenance_or_distinct_origins(bundle, answer_frozen):
    row = bundle_row(bundle)
    q = bundle[1]
    other = deepcopy(row)
    other["knowledge_id"] = "mock:competing"
    other["question"] = q
    unparsed = deepcopy(other)
    unparsed["question"] = "Tên khác của câu hỏi đã duyệt"
    bad = [[], [dict(row, origin_candidate_ids=[1])], [dict(row, publication_authorized=False)],
           [dict(row, question="Hãy giới thiệu địa phương")], [dict(row, value=bundle[-2])],
           [dict(row, value=row["value"].replace("Mẫu", "Khác"))], [row,other], [row,unparsed]]
    with offline():
        for rows in bad:
            result = answer_frozen(q,rows)
            assert result["data_status"] == "UNKNOWN" and not result["knowledge_evidence"]


def test_no_cross_locality_or_competing_field_answer(answer_frozen):
    row = bundle_row(BUNDLES[0])
    disputed = deepcopy(row)
    disputed.update(knowledge_id="mock:disputed",question="Văn tự khắc trên bia Mẫu",
                    value=row["value"].replace("125 chữ Hán", "126 chữ Hán"))
    with offline():
        for q, records in ((BUNDLES[0][0], [row,disputed]),
                           (BUNDLES[0][1].replace("Huế", "Hội An"),[row]),
                           (BUNDLES[0][1], [dict(row, value=row["value"] +
                               " Bia Mẫu ở Huế được tách khỏi vách núi để tránh bị ngập khi hồ A tích nước.")])):
            answer = answer_frozen(q,records)
            assert not answer["knowledge_evidence"] and answer["data_status"] == "UNKNOWN"
