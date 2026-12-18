"""Exercise actual carryover validation with an isolated in-memory store."""
from copy import deepcopy
import pytest
from qa.checkpoint_transition import rehearse_carryover
from qa.unified_learning_handoff import SCOPE,_key,_digest
from qa.unified_review_feedback import HANDOFF_KEY,REVIEW_KEY

OLD="a"*40
NEW="b"*40
def fixtures():
    parent={"task_id":"r:"+"a"*20,"entity_id":"adm:46","candidate_id":"gap:"+"b"*24,
            "domain":"CULTURE","question":"Văn hóa Huế?","entity":"Huế",
            "identity_resolution_status":"UNRESOLVED",
            "curator_approved_for_publication":False,"recognition_gap_key":"gap:fixture"}
    parent["question_id"]=parent["recognition_gap_key"]
    exact={**parent,"completion_id":"rc:"+"c"*24,"record_id":"rcr:"+"d"*24,
           "next_action":"REVIEW_MISSING_EVIDENCE","review_only":True,
           "execution_authorized":False,"source_read_authorized":False,
           "publication_authorized":False,"quality_gap_closed":False}
    child={**parent,"task_id":"r:"+"e"*20,"parent_task_id":parent["task_id"],
           "review_lane":True,"review_source_allowlist":["wikipedia"],
           "review_only":True,"execution_authorized":False,"source_read_authorized":False,
           "publication_authorized":False,"publication_policy":"REVIEW_REQUIRED"}
    childreceipt={"task_id":child["task_id"],"parent_task_id":parent["task_id"],
           "revision":1,"scope_sha256":_digest({k:child.get(k) for k in SCOPE}),
           "execution_held":True}
    row={k:exact[k] for k in ("task_id","completion_id","record_id","next_action",
         "execution_authorized","source_read_authorized","publication_authorized","quality_gap_closed")}
    row.update(state="HOLD_RESEARCH_OR_EDITORIAL_REVIEW",receipt_sha256=_digest(exact),
               actual_answer_retested=False)
    data={HANDOFF_KEY:{"state":"CYCLE_REVIEW_REQUIRED","target_sha":OLD,"handoff_revision":1,
          "cursor":"gap:fixture","published":0,"production_writes":0,"external_ai_calls":0,
          "publication_authorized":False,"quality_gaps_closed":0,
          "learning_handoff":{"target_sha":OLD,"publication_authorized":False,
          "editorial_hold_ids":[],"review_identities":[parent],"retained_child_receipts":[childreceipt]}},
          REVIEW_KEY:{"state":"INDEPENDENT_REVIEW_REQUIRED","target_sha":OLD,
          "handoff_revision":1,"publication_authorized":False,"quality_gaps_closed":0,
          "all_processes_running":False,"rows":[row]},
          _key(child["task_id"]):child}
    attemptkey="research-attempt:"+exact["completion_id"]
    data[attemptkey]={"attempt_key":attemptkey,"status":"STARTED_NOT_COMPLETED","attempt_number":2}
    class Store:
        def current(self,key):
            return {"task_key":key,"revision":2 if key==attemptkey else 1,
                    "payload":deepcopy(data[key])} if key in data else None
        def research_tasks(self):return [self.current(_key(child["task_id"]))]
    class Completion:
        def pending_quality_review(self,identity):return deepcopy(exact)
    return Store(),Completion(),data,exact,child

def test_rehearsal_keeps_attempt_markers_and_does_not_relabel_old_review():
    s,c,d,exact,child=fixtures()
    original=deepcopy(d)
    packet=rehearse_carryover(s,c,old_sha=OLD,candidate_sha=NEW)
    assert packet["retained_parent_count"]==1 and packet["retained_child_count"]==1
    assert packet["parent_receipts"][0]["attempt_markers"]==2
    assert not packet["parent_receipts"][0]["completed_retry_outcomes_verified"]
    assert packet["fresh_review_count"]==0 and packet["executed_retries"]==0
    assert not packet["migration_authorized"] and not packet["execution_authorized"]
    assert packet==rehearse_carryover(s,c,old_sha=OLD,candidate_sha=NEW)
    assert original==d

@pytest.mark.parametrize("change",["child_scope","child_grant","completion","attempt","archive"])
def test_rehearsal_holds_on_changed_data(change):
    s,c,d,exact,child=fixtures()
    if change=="child_scope":child["question"]="Changed"
    if change=="child_grant":child["source_read_authorized"]=True
    if change=="completion":exact["record_id"]="rcr:"+"f"*24
    if change=="attempt":d["research-attempt:"+exact["completion_id"]]["attempt_number"]=1
    if change=="archive":d[HANDOFF_KEY]["learning_handoff"]["editorial_hold_ids"]=["unknown"]
    with pytest.raises(ValueError):rehearse_carryover(s,c,old_sha=OLD,candidate_sha=NEW)
