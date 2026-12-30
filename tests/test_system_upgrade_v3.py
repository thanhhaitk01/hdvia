"""Integration regression tests for scope, isolation and bounded review planning."""
import unittest
from copy import deepcopy
from datetime import datetime,timezone
from unittest.mock import patch

import knowledge_layer as k
from qa.scope_flow_metrics import budgeted_repair_review
from qa.hybrid_review_search import ReviewIndex
from adaptive_learning_review import quality_curriculum,HOLD
from guide_structure import guide_delivery_review
from selfqa_feedback_loop import offline
from test_phase2_narration import answer,subject,claim


def group(key,rows,lane="RESEARCH_SCOPE"):
    return {"scope_key":key*64,"topic":"topic:09","lane":lane,
            "case_rows":rows,"case_count":len(rows)}


def worklist(groups):
    return {"groups":groups,"score_effect":False,"execution_authorized":False,
            "publication_authorized":False}


class SystemUpgrade(unittest.TestCase):
    def test_cached_public_search_and_exact_results_are_isolated(self):
        row={"id":"a","title":"Huế","destination":"Huế","status":"VERIFIED",
             "source_urls":["original"],"provenance":[{"locator":"original"}]}
        with patch.object(k,"_retrieval_revisions",return_value=("x","SHARED_LEDGER_ONLY")), \
             patch.object(k,"_search_knowledge_cached",return_value=(row,)), \
             patch.object(k,"_exact_place_claims",return_value=(row,)):
            hit=k.search_knowledge("Huế",limit=1)[0]
            hit["status"]="REFERENCE";hit["source_urls"].append("wrong")
            hit["provenance"][0]["locator"]="wrong"
            self.assertEqual(k.search_knowledge("Huế",limit=1)[0],row)
            self.assertEqual(row["status"],"VERIFIED")
            self.assertEqual(row["source_urls"],["original"])
            self.assertEqual(row["provenance"],[{"locator":"original"}])
            k.exact_place_claims(["Huế"])[0]["source_urls"].clear()
            self.assertEqual(k.exact_place_claims(["Huế"])[0]["source_urls"],["original"])

    def test_review_search_exact_entity_scope_not_substring(self):
        one=subject("a","Mẫu")
        row=claim(one,"test","topic:09","Tài liệu mô tả quá trình hình thành.")
        row["publication_authorized"]=True
        index=ReviewIndex([row],now=datetime(2026,12,29,tzinfo=timezone.utc))
        for invalid in ("qa:a-extra",[""],[1],{"qa:a":True}):
            with self.assertRaises(ValueError):
                index.search("quá trình",entity_ids=invalid)
        self.assertEqual(len(index.search("quá trình",entity_ids=["qa:a"])),1)
        self.assertEqual(index.search("quá trình",entity_ids=["qa:a-extra"]),[])

    def test_marginal_repair_budget_covers_more_distinct_cases(self):
        rows=[group("a",[1,2,3,4]),group("b",[1,2,3]),group("c",[5,6])]
        plan=budgeted_repair_review(worklist(rows),limit=2)
        self.assertEqual([g["scope_key"] for g in plan["selected_groups"]],["a"*64,"c"*64])
        self.assertEqual(plan["touched_failed_rows"],6)
        self.assertEqual(plan["deferred_scope_keys"],["b"*64])
        self.assertFalse(plan["quality_gap_closed"])
        self.assertFalse(plan["execution_authorized"])
        self.assertEqual(plan,budgeted_repair_review(worklist(list(reversed(rows))),limit=2))
        for malformed in ([rows[0],rows[0]],[group("a",[True])],[group("a",[1,1])]):
            with self.assertRaises(ValueError):budgeted_repair_review(worklist(malformed))
        with self.assertRaises(ValueError):budgeted_repair_review(dict(worklist(rows),execution_authorized=True))

    def test_independent_summary_emits_repair_budget_not_score(self):
        from qa.independent_review import summary,VERSION,READER
        def case(key):
            return {"ok":False,"independent_audit":{"version":VERSION,"reader":READER,
              "state":"REVIEW","scope":"QUESTION_AND_TRACE","checked_records":0,"reasons":[],
              "retrieval":{"stage":"NO_CANDIDATE","availability":"OBSERVED",
               "probes":[{"scope_key":key*64,"topic":"topic:09","in_snapshot":False,"delivered":False}]}}}
        r=summary([case("a"),case("a"),case("b")])
        self.assertEqual(r["budgeted_repair_review"]["touched_failed_rows"],3)
        self.assertFalse(r["score_effect"])

    def test_zero_evidence_recovery_scope_bound_to_actual_answer(self):
        q="Soạn lời thuyết minh sinh động trên xe 30 phút về Bến Mẫu"
        with offline():
            r,_=answer(q,[subject("new","Bến Mẫu")],[],via_conversation=True)
        review=guide_delivery_review(q,["script"],r)
        self.assertEqual(len(review["depth_worklist"]["scopes"]),12)
        self.assertEqual(r["data_status"],"UNKNOWN")
        for modify in ("entity","count","duplicate"):
            altered=deepcopy(r);coverage=altered["cognition"]["coverage"]
            if modify=="entity":coverage[0]["entity_id"]="qa:other"
            elif modify=="count":coverage[0]["fact_count"]=1
            else:coverage[0]=deepcopy(coverage[1])
            self.assertNotIn("depth_worklist",guide_delivery_review(q,["script"],altered))

    def test_curriculum_exposes_deferred_work_without_closing_gap(self):
        rows=[{"completion_id":str(i),"record_id":str(i),"entity_id":e,
                "next_action":a,**HOLD} for i,(e,a) in enumerate([
                  ("a","RETEST_EXACT_PUBLISHED_ANSWER"),("b","REVIEW_MISSING_SCOPE"),
                  ("c","REVIEW_MISSING_SCOPE")])]
        out=quality_curriculum(rows,limit=1)
        self.assertEqual(out["planned_by_action"],{"RETEST_EXACT_PUBLISHED_ANSWER":1})
        self.assertEqual(out["deferred_by_action"],{"REVIEW_MISSING_SCOPE":2})
        self.assertEqual(out["deferred_subject_count"],2)
        self.assertFalse(out["quality_gap_closed"])

if __name__=="__main__": unittest.main()
