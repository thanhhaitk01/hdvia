import json
from poi_review_queue import plan,persist,LANES

class Ledger:
    def is_completed(self,task): return False

def setup(root):
    p=root/"data/warehouse/poi_name_candidates_v1.json"
    p.parent.mkdir(parents=True)
    rows=[{"candidate_id":c,"canonical_name_candidate":c,"publication_status":"NOT_PUBLISHED"} for c in "abcdef"]
    rows.append({"candidate_id":"z","canonical_name_candidate":"z","type_assignment_status":"HOLD_NAME_IDENTITY_MISMATCH"})
    p.write_text(json.dumps({"candidates":rows}))
    return [{"candidate_id":c,"entity_id":c,"name":c,"identity_resolution_status":"UNRESOLVED"} for c in "abcdefz"]

def collected(tasks,evidence):
    return {"collected":[{"task_id":t["task_id"],"internet_pipeline":{"evidence":evidence,"promotion":{"reason":"HELD_FOR_IDENTITY_AND_CURATOR_REVIEW"}}} for t in tasks]}

def test_three_lanes_rotate_and_exclude_hold(tmp_path):
    entities=setup(tmp_path)
    tasks,rows,prior=plan(tmp_path,entities,Ledger(),3)
    assert [t["review_lane"] for t in tasks]==list(LANES)
    assert len({t["candidate_id"] for t in tasks})==3
    assert all(t["candidate_id"]!="z" for t in tasks)
    assert all(t["domain"]=="GEOGRAPHY" for t in tasks)
    assert all(t["review_source_allowlist"]==list(LANES[t["review_lane"]][1]) for t in tasks)
    report=persist(tmp_path,rows,prior,tasks,collected(tasks,{"status":"VERIFIED","source_families":2,"selected":{"value":"x"}}))
    assert report["total_candidates"]==7
    assert report["counts"]["HOLD_IDENTITY_REVIEW"]==1
    assert report["counts"]["RESEARCH_IN_PROGRESS"]==3
    new,_,state=plan(tmp_path,entities,Ledger(),3)
    assert all(a["candidate_id"]!=b["candidate_id"] for a,b in zip(tasks,new))
    assert all(x["publication_status"]=="NOT_PUBLISHED" for x in state["entries"].values())

def test_unexecuted_tasks_do_not_advance_cursor(tmp_path):
    entities=setup(tmp_path)
    tasks,rows,prior=plan(tmp_path,entities,Ledger(),3)
    assert persist(tmp_path,rows,prior,tasks,{"collected":[]})["cursors"]=={}

def test_three_verified_claims_only_review_ready_and_conflict_blocks(tmp_path):
    entities=setup(tmp_path)[:1]
    tasks,rows,prior=plan(tmp_path,entities,Ledger(),3)
    report=persist(tmp_path,rows,prior,tasks,collected(tasks,{"status":"VERIFIED","source_families":2,"conflicts":0,"selected":{"value":"x"}}))
    assert report["counts"]["THREE_LANES_REVIEW_READY"]==1
    _,_,state=plan(tmp_path,entities,Ledger(),3)
    assert state["entries"]["a"]["publication_status"]=="NOT_PUBLISHED"
    report=persist(tmp_path,rows,state,tasks[:1],collected(tasks[:1],{"status":"VERIFIED","source_families":2,"conflicts":1,"selected":{"value":"x"}}))
    assert report["counts"]["CONFLICT_REVIEW"]==1

def test_single_family_not_verified(tmp_path):
    entities=setup(tmp_path)[:1]
    tasks,rows,prior=plan(tmp_path,entities,Ledger(),3)
    report=persist(tmp_path,rows,prior,tasks,collected(tasks,{"status":"VERIFIED","source_families":1,"selected":{"value":"x"}}))
    assert report["counts"].get("THREE_LANES_REVIEW_READY",0)==0
