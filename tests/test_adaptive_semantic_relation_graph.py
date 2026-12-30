"""Synthetic semantic relations, separate identity, literal proof and rank."""
from copy import deepcopy
from datetime import datetime, timezone

import pytest
from qa.hybrid_review_search import ReviewIndex
from selfqa_feedback_loop import offline
from test_reviewed_answer_scopes import answer_frozen
from test_site_event_detail import example_row

CASES = (
    ("Vì sao Nhà thờ Mẫu ở Huế được gọi là Nhà thờ Hoa?",
     "Tại sao Nhà thờ Mẫu ở Huế lại mang tên Nhà thờ Hoa?",
     "Nhà thờ Mẫu ở Huế có tên gọi quen thuộc là Nhà thờ Hoa vì trên tháp có hình hoa.",
     "topic:27","DESTINATION","NAME_ORIGIN"),
    ("Vì sao món kẹo ở Làng Mẫu, Huế lại mang tên kẹo Hoa?",
     "Tại sao món kẹo ở Làng Mẫu, Huế được gọi là kẹo Hoa?",
     "Kẹo Hoa ở Làng Mẫu, Huế được đặt tên theo hình hoa.",
     "topic:26","FOOD","NAME_ORIGIN"),
    ("Trước khi trở thành bảo tàng, tòa Mẫu ở Huế từng dùng vào việc gì?",
     "Trước khi trở thành bảo tàng, tòa Mẫu ở Huế từng có công dụng gì?",
     "Trước khi trở thành bảo tàng, tòa Mẫu ở Huế từng là nơi hội họp.",
     "topic:12","HISTORY","PREVIOUS_USE"),
    ("Căn nhà Mẫu ở Huế còn nguyên gốc không?",
     "Căn nhà Mẫu ở Huế có còn nguyên gốc không?",
     "Căn nhà Mẫu ở Huế là công trình phục dựng. Ngôi nhà cũ chỉ còn nền móng.",
     "topic:16","HERITAGE","ORIGINALITY"),
    ("Ngôi nhà Mẫu ở Huế có kiến trúc gì?",
     "Ngôi nhà Mẫu ở Huế có kiến trúc như thế nào?",
     "Ngôi nhà Mẫu ở Huế là nhà sàn gỗ ba gian.",
     "topic:27","DESTINATION","ARCHITECTURAL_FORM"),
    ("Ông Mẫu đã gợi ý gì cho kiến trúc Bảo tàng Mẫu Huế?",
     "Ông Mẫu đề xuất gì cho kiến trúc Bảo tàng Mẫu Huế?",
     "Ông Mẫu đề xuất sử dụng hình hoa trong thiết kế Bảo tàng Mẫu ở Huế.",
     "topic:27","DESTINATION","DESIGN_SUGGESTION"),
    ("Đền Mẫu ở Huế thờ ai?",
     "Đền Mẫu ở Huế là nơi thờ ai?",
     "Đền Mẫu ở Huế là nơi thờ thần Mẫu.",
     "topic:21","RELIGION","DEDICATION"),
)

def fixture(case):
    question,_,value,topic,domain,_=case
    return example_row((question,value,topic,domain,"dst:hue","Huế"))

@pytest.mark.parametrize("case",CASES)
def test_semantic_frame_paraphrases_bind_reviewed_literal_claim(case,answer_frozen):
    record=fixture(case)
    with offline():
        result=answer_frozen(case[1],[record])
        assert result["data_status"]=="VERIFIED"
        assert result["adaptive_route"]["strategy"]=="SEMANTIC_RELATION_GRAPH"
        assert result["semantic_relation"]["predicate"]==case[5]
        assert result["semantic_relation"]["identity_invented"] is False
        ev,=result["knowledge_evidence"]
        assert ev["claim_revisions"]==[{"knowledge_id":record["knowledge_id"],"revision":record["revision"]}]
        assert ev["source_urls"]==record["sources"]


def test_semantic_relation_rejects_conflict_scope_drift_and_held_source(answer_frozen):
    row=fixture(CASES[0])
    other=dict(row,knowledge_id="mock:conflict",value=row["value"].replace("hình hoa","hình chim"))
    variants=[[row,other],[other,row],[dict(row,publication_authorized=False)],
              [dict(row,value=row["value"].replace("Nhà thờ Mẫu","Nhà thờ Khác"))],
              [dict(row,value=row["value"].replace("vì","không phải vì"))]]
    disputed=deepcopy(row)
    disputed["provenance"][0]["conflicts"]=["unresolved"]
    variants.append([disputed])
    # Different source question, same named site and alias, explicit denial.
    alternate=dict(row,knowledge_id="mock:negative",
        question="Thông tin về tên gọi Nhà thờ Mẫu ở Huế?",
        value=row["value"].replace("vì","không phải vì"))
    variants.append([row,alternate])
    with offline():
        for rows in variants:
            result=answer_frozen(CASES[0][1],rows)
            assert not result["knowledge_evidence"] and result["data_status"]!="VERIFIED"
        for q in (CASES[0][1].replace("Nhà thờ Hoa","Nhà thờ Chim"),
                  CASES[0][1].replace("Huế","Hội An"),CASES[0][1]+" Giá vé hôm nay?"):
            result=answer_frozen(q,[row])
            assert not result.get("semantic_relation")


def test_conceptual_retrieval_is_a_lead_not_proof():
    candidate=fixture(CASES[0])
    index=ReviewIndex([candidate],now=datetime(2026,12,29,tzinfo=timezone.utc))
    hits=index.search("nguồn gốc danh xưng",method="conceptual",limit=4,entity_ids={"dst:hue"})
    assert [h.knowledge_id for h in hits]==[candidate["knowledge_id"]]
    assert all(h.review_only and not h.publication_authorized for h in hits)
    assert not index.search("nguồn gốc danh xưng",method="conceptual",entity_ids={"dst:hoi-an"})
    assert not index.search("zzzzxxx",method="conceptual")


def test_verified_alias_edge_can_join_a_second_site_fact_without_creating_identity(answer_frozen):
    alias=fixture(CASES[0])
    target=example_row(("Nhà thờ Mẫu ở Huế có kiến trúc gì?",
                        "Nhà thờ Mẫu ở Huế là nhà gỗ ba gian.","topic:27","DESTINATION","dst:hue","Huế"))
    target["knowledge_id"]="mock:architecture"
    q="Nhà thờ Hoa ở Huế có kiến trúc gì?"
    with offline():
        result=answer_frozen(q,[alias,target])
        assert result["data_status"]=="VERIFIED"
        assert result["semantic_relation"]["path_length"]==2
        assert result["semantic_relation"]["identity_invented"] is False
        assert {e["claim_ids"][0] for e in result["knowledge_evidence"]}=={alias["knowledge_id"],target["knowledge_id"]}
        assert "nhà gỗ ba gian" in result["answer"]
        conflicting=deepcopy(alias);conflicting["knowledge_id"]="mock:other-site"
        conflicting["question"]=alias["question"].replace("Nhà thờ Mẫu","Nhà thờ Khác")
        conflicting["value"]=alias["value"].replace("Nhà thờ Mẫu","Nhà thờ Khác")
        for rows in ([alias],[target],[alias,target,conflicting],
                     [dict(alias,publication_authorized=False),target]):
            result=answer_frozen(q,rows)
            assert result["data_status"]!="VERIFIED"
            assert not result.get("semantic_relation",{}).get("path_length")
