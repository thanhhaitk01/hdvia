import json
import pytest
from recognition_gap_queue import plan,persist
class Ledger:
    def is_completed(self,task): return False
def report():
    return {"gaps":[{"name":"Điểm A","province":"Tỉnh A","kind":"destination","missing_catalog_fields":["history","culture"],"has_source_claims":False},
                    {"name":"Điểm A","province":"Tỉnh B","kind":"destination","missing_catalog_fields":["history"],"has_source_claims":False}]}
def test_scoped_and_bounded(tmp_path):
    tasks,rows,state=plan(tmp_path,report(),Ledger(),3)
    assert len(tasks)==3 and len(rows)==3
    assert len({t["entity_id"] for t in tasks})==2
    assert all(t["candidate_id"] and t["curator_approved_for_publication"] is False for t in tasks)
    assert all(t["province"] in t["question"] for t in tasks)
    assert len(plan(tmp_path,report(),Ledger(),1)[0])==1
    assert plan(tmp_path,report(),Ledger(),0)[0]==[]
def test_review_and_rotation(tmp_path):
    tasks,rows,state=plan(tmp_path,report(),Ledger(),1)
    execution={"collected":[{"task_id":tasks[0]["task_id"],"internet_pipeline":{"evidence":{"selected":{"value":"candidate"}},"promotion":{"promoted":False}}}]}
    summary=persist(tmp_path,rows,state,tasks,execution)
    assert summary["counts"]["EVIDENCE_REVIEW_REQUIRED"]==1
    later,_,_=plan(tmp_path,report(),Ledger(),3)
    assert tasks[0]["task_id"] not in {t["task_id"] for t in later}
def test_cannot_accept_published_candidate(tmp_path):
    tasks,rows,state=plan(tmp_path,report(),Ledger(),1)
    with pytest.raises(RuntimeError):
        persist(tmp_path,rows,state,tasks,{"collected":[{"task_id":tasks[0]["task_id"],"internet_pipeline":{"promotion":{"promoted":True}}}]})
