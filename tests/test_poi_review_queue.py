import json
from poi_review_queue import plan, persist

class Ledger:
    def is_completed(self, task): return False

def test_rotation_and_hold(tmp_path):
    p=tmp_path/"data/warehouse/poi_name_candidates_v1.json"
    p.parent.mkdir(parents=True)
    rows=[{"candidate_id":c,"canonical_name_candidate":c,"publication_status":"NOT_PUBLISHED"} for c in ("a","b","c")]
    rows.append({"candidate_id":"z","canonical_name_candidate":"z","candidate_status":"HOLD_NAME_IDENTITY_MISMATCH"})
    p.write_text(json.dumps({"candidates":rows}))
    entities=[{"candidate_id":c,"entity_id":c,"name":c,"identity_resolution_status":"UNRESOLVED"} for c in ("a","b","c")]
    tasks, catalog, prior=plan(tmp_path,entities,Ledger(),2)
    assert [t["candidate_id"] for t in tasks]==["a","b"]
    assert all(t["domain"]=="GEOGRAPHY" for t in tasks)
    execution={"collected":[{"task_id":t["task_id"],"internet_pipeline":{"evidence":{"status":"VERIFIED","selected":{"value":"x"}},"promotion":{"reason":"HELD_FOR_IDENTITY_AND_CURATOR_REVIEW"}}} for t in tasks]}
    report=persist(tmp_path,catalog,prior,tasks,execution)
    assert report["total_candidates"]==4
    assert report["counts"]=={"VERIFIED_EVIDENCE_AWAITING_IDENTITY_REVIEW":2,"WAITING_RESEARCH":1,"HOLD_IDENTITY_REVIEW":1}
    tasks, _, state=plan(tmp_path,entities,Ledger(),2)
    assert [t["candidate_id"] for t in tasks]==["c","a"]
    assert state["entries"]["a"]["publication_status"]=="NOT_PUBLISHED"

def test_unexecuted_tasks_do_not_advance_cursor(tmp_path):
    tasks, rows, prior=plan(tmp_path,[{"candidate_id":"a","entity_id":"a","name":"a"}],Ledger(),1)
    assert persist(tmp_path,rows,prior,tasks,{"collected":[]})["cursor"] is None
