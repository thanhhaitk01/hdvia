"""Deterministic offline checks for diversity scheduling and scope diagnosis."""
import unittest
from copy import deepcopy
from collections import Counter

from guide_depth_plan import coverage_review_batches
from qa.scope_flow_metrics import scope_flow_metrics


def row(e,t,lane="SOURCE_DISCOVERY_REVIEW",units=10):
    return {"entity_id":e,"topic_id":t,"lane":lane,"estimated_depth_units_max":units,
            "review_only":True,"source_read_authorized":False,
            "execution_authorized":False,"publication_authorized":False}


def probe(k,topic="topic:09",present=True,delivered=False):
    return {"scope_key":k*64,"topic":topic,"in_snapshot":present,"delivered":delivered}


def observation(*probes):
    return {"independent_audit":{"retrieval":{"availability":"OBSERVED","probes":list(probes)}}}


class GlobalReviewUpgrade(unittest.TestCase):
    def test_national_first_wave_covers_all_subjects(self):
        rows=[row(f"adm:{i:02}",f"topic:{t:02}",units=100-i)
              for i in range(34) for t in range(1,8)]
        snapshot=deepcopy(rows)
        plan=coverage_review_batches(rows,batch_size=34)
        self.assertEqual(plan["batches"][0]["entity_count"],34)
        self.assertEqual(len(plan["batches"]),7)
        flattened=[r for batch in plan["batches"] for r in batch["scopes"]]
        self.assertCountEqual([(r["entity_id"],r["topic_id"]) for r in flattened],
                              [(r["entity_id"],r["topic_id"]) for r in rows])
        self.assertEqual(rows,snapshot)
        self.assertEqual(plan,coverage_review_batches(list(reversed(rows)),batch_size=34))
        self.assertTrue(all(r["review_only"] and not r["execution_authorized"] for r in flattened))

    def test_per_subject_priority_and_topic_diversity(self):
        rows=[row("adm:a","topic:01",units=15),row("adm:a","topic:02",units=20),
              row("adm:b","topic:01",units=20),row("adm:c","topic:02",units=20),
              row("adm:a","topic:03","DEPTH_RESEARCH_REVIEW",1000)]
        batches=coverage_review_batches(rows,batch_size=3)["batches"]
        self.assertEqual(batches[0]["entity_count"],3)
        self.assertEqual(batches[0]["topic_count"],2)
        self.assertEqual(next(r["topic_id"] for r in batches[0]["scopes"] if r["entity_id"]=="adm:a"),"topic:02")
        self.assertEqual(batches[-1]["scopes"][-1]["lane"],"DEPTH_RESEARCH_REVIEW")

    def test_reject_malformed_or_granted_or_duplicate(self):
        x=row("adm:a","topic:01")
        for invalid in ([x,x],[dict(x,execution_authorized=True)],[dict(x,source_read_authorized=True)],
                        [dict(x,topic_id="bad")],[dict(x,estimated_depth_units_max=True)]):
            with self.assertRaises(ValueError):coverage_review_batches(invalid)
        for n in (0,101,True):
            with self.assertRaises(ValueError):coverage_review_batches([x],batch_size=n)

    def test_scope_flow_distinguishes_retrieval_and_inventory(self):
        checks=[observation(probe("a",present=False),probe("b"),probe("c",delivered=True)),
                observation(probe("d",delivered=True),probe("e",present=False)),
                observation(probe("d",delivered=False),probe("e",present=True))]
        r=scope_flow_metrics(checks)
        self.assertEqual(r["unique_scopes"],5)
        self.assertEqual(r["states"],{"MISSING_IN_SNAPSHOT":1,"PRESENT_NOT_DELIVERED":1,
            "TRACE_FOUND":1,"MIXED_DELIVERY":1,"CONFLICTING_OBSERVATIONS":1})
        self.assertFalse(r["score_effect"])
        self.assertFalse(r["semantic_correctness_verified"])

    def test_scope_flow_rejects_invalid_and_deduplicates(self):
        valid=probe("a")
        out=scope_flow_metrics([observation(valid,valid,probe("b",present=False,delivered=True),{}),
                                observation(valid)])
        self.assertEqual(out["unique_scopes"],1)
        self.assertEqual(out["invalid_probes"],2)
        self.assertEqual(out["states"],{"PRESENT_NOT_DELIVERED":1})

    def test_actual_summary_integration(self):
        from qa.independent_review import VERSION,READER,summary
        o=observation(probe("a",present=False))
        a=o["independent_audit"]
        a.update(version=VERSION,reader=READER,state="REVIEW",reasons=[],
                 scope="QUESTION_AND_TRACE",checked_records=[])
        a["retrieval"]["stage"]="NO_CANDIDATE"
        o["ok"]=False
        r=summary([o])
        self.assertEqual(r["scope_flow_metrics"]["states"],{"MISSING_IN_SNAPSHOT":1})
        self.assertFalse(r["scope_flow_metrics"]["publication_authorized"])

if __name__=="__main__":
    unittest.main()
