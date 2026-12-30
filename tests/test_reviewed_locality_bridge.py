"""Synthetic cases for evidence-bound locality recovery without inventing a POI."""
from copy import deepcopy
import pytest
from selfqa_feedback_loop import offline
from test_reviewed_answer_scopes import answer_frozen
from test_site_event_detail import example_row

CASES = [
    ("Người trồng rau Làng Mẫu tận dụng nguồn phân bón nào từ sông?",
     "Người trồng rau Làng Mẫu sử dụng nguồn phân bón nào từ sông?",
     "Người trồng rau ở Làng Mẫu, Hội An dùng rong lấy từ sông để bón cho rau.",
     "AGRICULTURAL_RESOURCE"),
    ("Ở Làng Mẫu, người Mẫu gìn giữ nghề thủ công nào?",
     "Ở Làng Mẫu, người Mẫu duy trì nghề thủ công nào?",
     "Ở Làng Mẫu thuộc vùng Bản Mẫu, Hội An, người Mẫu duy trì nghề dệt thổ cẩm.",
     "TRADITIONAL_CRAFT"),
]

def fixture(case):
    return example_row((case[0],case[2],"topic:25","PEOPLE","dst:hoi-an","Hội An"))

@pytest.mark.parametrize("case",CASES)
def test_explicit_locality_resolves_unregistered_site(case,answer_frozen):
    row=fixture(case)
    with offline():
        for question in case[:2]:
            result=answer_frozen(question,[row])
            assert result["data_status"]=="VERIFIED"
            assert result["adaptive_route"]["strategy"]=="REVIEWED_LOCALITY_BRIDGE"
            assert result["locality_relation"]["predicate"]==case[3]
            assert result["locality_relation"]["new_identity_created"] is False
            ev,=result["knowledge_evidence"]
            assert ev["entity_id"]==row["entity_id"]
            assert ev["claim_revisions"]==[{"knowledge_id":row["knowledge_id"],"revision":1}]
            assert ev["source_urls"]==row["sources"]

@pytest.mark.parametrize("case",CASES)
def test_no_unproved_parent_no_conflict_no_review_bypass(case,answer_frozen):
    row=fixture(case)
    conflict=deepcopy(row); conflict["knowledge_id"]="mock:conflict"
    conflict["value"]=row["value"].replace("rong","bùn").replace("dệt thổ cẩm","đan lát")
    alternate=deepcopy(conflict);alternate["question"]="Thông tin khác về Làng Mẫu"
    disputed=deepcopy(row);disputed["provenance"][0]["conflicts"]=["pending"]
    wrong_parent=deepcopy(row);wrong_parent["value"]=row["value"].replace("Hội An","Huế")
    variants=[[row,conflict],[conflict,row],[row,alternate],[disputed],[wrong_parent],
              [dict(row,publication_authorized=False)],[dict(row,rights_status="PENDING_REVIEW")],
              [dict(row,value=row["value"].replace("Làng Mẫu","Làng Khác"))]]
    with offline():
        for rows in variants:
            result=answer_frozen(case[0],rows)
            assert result["data_status"]!="VERIFIED"
            assert not result.get("locality_relation")
        for q in (case[0].replace("Làng Mẫu","Làng Khác"),case[0]+" Giá vé hôm nay?"):
            assert not answer_frozen(q,[row]).get("locality_relation")

def test_bridge_requires_complete_bounded_inventory_and_current_revision():
    from reviewed_locality_bridge import frame,recover
    from knowledge_recognition import recognize
    row=fixture(CASES[0])
    f=frame(CASES[0][0])
    index={(row["entity_id"],row["topic_id"]):[row]}
    assert recover(f,index,recognize,lambda *_:False) is None
    assert recover(f,{(row["entity_id"],row["topic_id"]):[row]*2001},
                   recognize,lambda *_:True) is None
    assert recover(f,{(str(i),"topic:26"):[] for i in range(2001)},
                   recognize,lambda *_:True) is None
