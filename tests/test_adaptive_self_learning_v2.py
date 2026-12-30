"""Bounded learning integration; only fixture records and temporary storage."""
import json
import os
import tempfile
import unittest
from copy import deepcopy
from unittest.mock import patch

from adaptive_learning_review import HOLD, cycle_review, quality_curriculum
from autonomous_learning_memory import AutonomousLearningMemory
from continuous_learning_worker import _task_key, _carry_review_fields, _verified_current_for_task, run_once
from research_completion_ledger import ResearchCompletionLedger
from selfqa_feedback_loop import validate_retained_plan, offline
from research_brain import ResearchBrain


def task(eid="dst:hue",topic="topic:09",year=1802,kind="KNOWLEDGE_GAP"):
    return {"entity":"Huế","entity_id":eid,"question":"Lịch sử của Huế có những giai đoạn nào?",
            "question_id":"fixture:learn","task_id":"r:fixture","domain":"HISTORY","task_type":kind,
            "required_claim_scopes":[{"entity_id":eid,"topic_id":topic}],"event_year":year,
            "publication_policy":"REVIEW_REQUIRED","curator_approved_for_publication":False,**HOLD}


def comparison(before,after):
    return {"before":{"ok":not before,"failures":before},
            "after":{"ok":not after,"failures":after},"scope":"APPROVED_SANDBOX_ONLY",
            "counts_toward_selfqa":False}


class AdaptiveSelfLearningV2(unittest.TestCase):
    def test_memory_distinguishes_scope_year_and_replay(self):
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ,{"HDVIA_TASK_CHECKPOINT_BACKEND":"file"}):
            m=AutonomousLearningMemory(d)
            e={"decision":"DONE"}
            a,b,c=task(),task(topic="topic:12"),task(year=1945)
            receipts=[m.remember(t,e,{"status":"CANDIDATE_REVIEW"}) for t in (a,b,c)]
            self.assertEqual(len({r["memory_id"] for r in receipts}),3)
            self.assertEqual(receipts[1]["required_claim_scopes"],b["required_claim_scopes"])
            self.assertTrue(m.remember(a,e,{})["idempotent"])
            self.assertEqual(len(m.path.read_text().splitlines()),3)
            # Canonically equivalent scope order is idempotent.
            a["required_claim_scopes"]+=b["required_claim_scopes"]
            rev=deepcopy(a);rev["required_claim_scopes"].reverse()
            self.assertEqual(m._memory_id(a,e),m._memory_id(rev,e))

    def test_worker_keys_distinguish_qualifiers_and_national_scope(self):
        for kind in ("KNOWLEDGE_GAP","KNOWLEDGE_REFRESH"):
            for national in (False,True):
                a=task(kind=kind); b=task(year=1945,kind=kind); c=task(topic="topic:12",kind=kind)
                for t in (a,b,c):
                    if national:t["national_scope_id"]="national:fixture"
                    if kind=="KNOWLEDGE_REFRESH":t["knowledge_key"]="fixture"
                self.assertEqual(len({_task_key(t) for t in (a,b,c)}),3)
        retained={}
        _carry_review_fields(retained,task())
        self.assertEqual(retained["event_year"],1802)
        self.assertFalse(retained["execution_authorized"])

    def test_qualified_verified_lookup_cannot_suppress_different_year(self):
        a=task();a.pop("required_claim_scopes");a.pop("publication_policy")
        from continuous_learning_worker import _verified_lookup_key
        b=deepcopy(a);b["event_year"]=1945
        lookup={_verified_lookup_key(a):[b]}
        self.assertFalse(_verified_current_for_task(a,lookup=lookup))
        lookup={_verified_lookup_key(a):[a]}
        self.assertTrue(_verified_current_for_task(a,lookup=lookup))

    def test_checkpoint_rejects_changed_year(self):
        with self.assertRaisesRegex(ValueError,"Retained research scope changed"):
            validate_retained_plan(task(),task(year=1945))

    def test_review_cohort_replay_transitions_and_source_counts(self):
        entries=[]
        for i,(before,after) in enumerate([(["a"],[]),(["a","b"],["a"]),(["a"],["a"]),
                                           (["a"],["a","b"]),([],["a"])]):
            t=task();t["task_id"]=str(i)
            entries.append({"task":t,"retest":comparison(before,after),
                            "evidence":{"source_outcomes":[{"source":"fixture","status":"FETCHED"}]*2}})
        out=cycle_review(entries,[str(i) for i in range(6)])
        self.assertEqual(out["states"],{"NOT_ADMITTED":1,"REPLAY_IMPROVED":1,
            "REPLAY_PARTIALLY_IMPROVED":1,"REPLAY_UNCHANGED":1,"REPLAY_WORSENED":1,"REPLAY_REGRESSED":1})
        self.assertEqual(out["source_access_observations"],{"fixture":{"FETCHED":5}})
        self.assertFalse(out["quality_gap_closed"])
        self.assertFalse(out["source_quality_inferred"])
        self.assertTrue(all(r["publication_authorized"] is False for r in out["rows"]))
        with self.assertRaises(ValueError):cycle_review(entries+[entries[0]],[str(i) for i in range(6)])

    def test_curriculum_diversity_and_hold(self):
        rows=[{"completion_id":str(i),"record_id":"rec:"+str(i),"entity_id":eid,
               "next_action":action,**HOLD} for i,(eid,action) in enumerate(
              [("a","RETEST_EXACT_PUBLISHED_ANSWER"),("a","RETEST_EXACT_PUBLISHED_ANSWER"),
               ("b","RETEST_EXACT_PUBLISHED_ANSWER"),("c","REVIEW_EXACT_CANDIDATE")])]
        p=quality_curriculum(rows,limit=2)
        self.assertEqual([r["entity_id"] for r in p["review_tasks"]],["a","b"])
        self.assertEqual(p["remaining"],2)
        with self.assertRaises(ValueError):quality_curriculum([dict(rows[0],execution_authorized=True)])

    def test_real_worker_queue_and_quality_review_replay(self):
        # Test-only STOP override is inside an offline temporary sandbox.
        # Neither the configured web nor its database is contacted.
        a=task();b=task(year=1945);b["question_id"]="fixture:learn2";b["task_id"]="r:fixture2"
        records=[{**t,"place":"Huế","coverage":0.0,"sources":["QA_PROVENANCE_NOT_CAPTURED"]} for t in (a,b)]
        with tempfile.TemporaryDirectory() as d,offline(),patch.dict(os.environ,{"HDVIA_AUTOMATION_STOP":"0","HDVIA_TASK_CHECKPOINT_BACKEND":"file"}):
            first=run_once(records,sandbox_root=d,task_cap=10)
            self.assertEqual(first["task_count"],2)
            self.assertEqual(len({t["task_key"] for t in first["tasks"]}),2)
            ledger=ResearchCompletionLedger(d)
            for t in first["tasks"]:
                ledger.mark(t,{"decision":"DONE","quality_state":"WAITING_CURATOR"},{"status":"CANDIDATE_REVIEW"})
            second=run_once(records,sandbox_root=d,task_cap=10)
            self.assertEqual(second["quality_review"]["count"],2)
            self.assertEqual(second["quality_review"]["curriculum"]["planned_count"],2)
            third=run_once([],sandbox_root=d,task_cap=10)
            self.assertEqual(third["quality_review"]["count"],2)
            self.assertFalse(third["quality_review"]["curriculum"]["quality_gap_closed"])
            with patch.dict(os.environ,{"HDVIA_AUTOMATION_STOP":"1"}):
                self.assertEqual(run_once(records,sandbox_root=d)["state"],"HOLD_AUTOMATION_STOPPED")

if __name__=="__main__":
    unittest.main()
