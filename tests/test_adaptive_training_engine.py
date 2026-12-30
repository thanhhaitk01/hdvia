"""Independent behavioral regressions for bounded adaptive training."""
import json
from dataclasses import replace
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from qa import adaptive_training as ate


def claim(i, entity, *, approved=True):
    url="https://example.org/fixture/"+str(i)
    return {"knowledge_id":f"fixture:{i}", "revision":1,"entity":entity,
            "entity_id":entity,"topic_id":"topic:18","domain":"CULTURE",
            "question":f"Nét văn hóa địa phương số {i} là gì?",
            "value":f"Dữ kiện kiểm thử độc lập số {i}.", "status":"VERIFIED",
            "publication_authorized":approved,"publication_status":"APPROVED_FOR_PUBLICATION",
            "sources":[url],"provenance":[{"url":url,"source":"QA fixture","locator":"fixture",
                 "status":"VERIFIED","revision":1,"entity_id":entity,"topic_id":"topic:18"}]}


class AdaptiveTrainingTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)/"training.sqlite"
        self.rows=[claim(i,f"fixture:entity:{i}") for i in range(60)]
        self.sha="a"*40
        self.manifest=ate.Manifest(self.rows, self.sha)

    def queue(self):
        q=ate.TrainingQueue(self.path,self.manifest.identity)
        self.addCleanup(q.close)
        return q

    def test_manifest_pins_revision_and_entity_isolated_holdout(self):
        cases=list(self.manifest.cases())
        self.assertGreater(len(cases),1000)
        dev={c.entity_id for c in cases if c.split=="development"}
        held={c.entity_id for c in cases if c.split=="acceptance"}
        self.assertTrue(dev and held)
        self.assertFalse(dev & held)
        self.assertEqual(len(cases),len({c.case_id for c in cases}))
        self.assertEqual(len(cases),len({c.prompt for c in cases}))
        altered=[{**x,"revision":2} if x["knowledge_id"]=="fixture:1" else x for x in self.rows]
        self.assertNotEqual(ate.Manifest(altered,self.sha).identity,self.manifest.identity)
        with self.assertRaises(ValueError): ate.Manifest([claim(1,"fixture:x",approved=False)],self.sha)

    def test_queue_dedup_and_binding(self):
        q=self.queue(); cases=list(self.manifest.cases())[:12]
        self.assertEqual(q.seed(cases),12)
        self.assertEqual(q.seed(cases),0)
        self.assertEqual(q.stats()["queued"],12)
        with self.assertRaises(ValueError):
            ate.TrainingQueue(self.path,{**self.manifest.identity,"target_sha":"b"*40})

    def test_queue_rejects_ambiguous_prompt_or_changed_id(self):
        q=self.queue()
        c=next(c for c in self.manifest.cases() if c.split=="development")
        q.seed([c])
        with self.assertRaises(ValueError):
            q.seed([replace(c,case_id="b"*64)])
        with self.assertRaises(ValueError):
            q.seed([replace(c,prompt="Altered question")])
        self.assertEqual(q.stats()["queued"],1)

    def test_real_engine_recovers_exact_claim_without_publishing(self):
        from test_request_envelopes import CLAIM, QUESTION
        m=ate.Manifest([CLAIM],self.sha)
        case=next(c for c in m.cases() if c.template=="guest" and c.spelling=="accented")
        with ate.isolated_engine(m) as engine:
            obs=ate.observe(m,engine,case,("guest",))
        self.assertEqual(obs.candidate,"PASS")
        self.assertTrue(obs.attempted)
        self.assertEqual(m.verify_case(case)["question"],QUESTION)

    def test_lease_expiry_stale_completion_and_resume(self):
        q=self.queue()
        c=next(c for c in self.manifest.cases() if c.split=="development")
        q.seed([c])
        lease=q.claim("development",10)
        self.assertIsNotNone(lease)
        # Concurrent worker cannot claim an already leased task.
        other=self.queue()
        self.assertIsNone(other.claim("development",11))
        newer=other.claim("development",10+ate.LEASE_SECONDS+1)
        self.assertEqual(newer.case.case_id,c.case_id)
        self.assertNotEqual(newer.token,lease.token)
        self.assertFalse(q.finish(lease,ate.Observation("PASS","PASS",False),132))
        self.assertTrue(other.finish(newer,ate.Observation("PASS","PASS",False),132))
        self.assertFalse(other.finish(newer,ate.Observation("PASS","PASS",False),133))
        self.assertEqual(q.stats()["done"],1)
        self.assertIsNone(q.claim("development",134))

    def test_acceptance_never_claims_before_frozen_development(self):
        q=self.queue()
        cases=list(self.manifest.cases())
        dev=next(c for c in cases if c.split=="development")
        acc=next(c for c in cases if c.split=="acceptance")
        q.seed([dev,acc])
        self.assertIsNone(q.claim("acceptance",0))
        with self.assertRaises(ValueError): q.freeze()
        lease=q.claim("development",1)
        q.finish(lease,ate.Observation("GAP","GAP",False),2)
        self.assertEqual(q.freeze(),())
        self.assertIsNotNone(q.claim("acceptance",3))
        with self.assertRaises(ValueError): q.seed([dev])

    def test_candidate_requires_independent_entities_and_no_regression(self):
        # Correctly executed observations, not counts inflated by paraphrases.
        entries=[("guest",f"e{i}",ate.Observation("GAP","PASS",True)) for i in range(12)]
        self.assertEqual(ate.select_policy(entries),("guest",))
        self.assertEqual(ate.select_policy([("guest","one",obs) for _,_,obs in entries]),())
        self.assertEqual(ate.select_policy(entries+[("guest","e13",ate.Observation("PASS","GAP",True))]),())
        self.assertEqual(ate.select_policy(entries+[("guest","e14",ate.Observation("GAP","UNMATCHED_VERIFIED",True))]),())
        self.assertEqual(ate.select_policy(entries+[("guest","e14",ate.Observation("GAP","ERROR",True))]),())

    def test_review_requires_completed_independent_holdout(self):
        manifest=ate.Manifest([claim(i,f"fixture:entity:{i}") for i in range(120)],self.sha)
        q=ate.TrainingQueue(Path(self.tmp.name)/"independent.sqlite",manifest.identity)
        self.addCleanup(q.close)
        cases=[c for c in manifest.cases() if c.template=="guest" and c.spelling=="accented"]
        q.seed(cases)
        ticks=1
        while (lease:=q.claim("development",ticks)) is not None:
            self.assertTrue(q.finish(lease,ate.Observation("GAP","PASS",True),ticks))
            ticks+=1
        self.assertEqual(q.freeze(),("guest",))
        self.assertEqual(ate.report(q)["candidate_review_ready"],())
        while (lease:=q.claim("acceptance",ticks)) is not None:
            self.assertTrue(q.finish(lease,ate.Observation("GAP","PASS",True),ticks))
            ticks+=1
        report=ate.report(q)
        self.assertEqual(report["candidate_review_ready"],("guest",))
        self.assertEqual(report["state"],"INDEPENDENT_REVIEW_REQUIRED")
        self.assertEqual(report["formal_acceptance"],"LOCKED")
        self.assertFalse(report["publication_authorized"])

    def test_candidate_transform_boundaries(self):
        text="Một vị khách đặt câu hỏi: Chùa Thiên Mụ nằm ở đâu? Và xây năm nào?"
        self.assertEqual(ate.candidate_body(text,"guest"),"Chùa Thiên Mụ nằm ở đâu? Và xây năm nào?")
        self.assertIsNone(ate.candidate_body("Một vị khách đặt câu hỏi về Huế: A?","guest"))
        self.assertIsNone(ate.candidate_body("Một vị khách đặt câu hỏi: A?\nB?","guest"))
        self.assertIsNone(ate.candidate_body(text,"source_extra"))
        self.assertIsNone(ate.candidate_body("Một vị khách đặt câu hỏi: ","guest"))

    def test_status_grade_uses_actual_evidence_and_revision(self):
        row=self.rows[1]
        result={"ok":True,"data_status":"VERIFIED","answer":row["value"],"knowledge_evidence":[{
          "status":"VERIFIED","entity_id":row["entity_id"],"claim_key":row["topic_id"],
          "source_urls":row["sources"],"claim_ids":[row["knowledge_id"]],
          "claim_revisions":[{"knowledge_id":row["knowledge_id"],"revision":1}]}]}
        self.assertEqual(ate.grade(result,row),"PASS")
        self.assertEqual(ate.grade({**result,"data_status":"PARTIAL"},row),"PARTIAL")
        self.assertEqual(ate.grade({**result,"knowledge_evidence":[]},row),"UNMATCHED_VERIFIED")
        result["knowledge_evidence"][0]["claim_revisions"][0]["revision"]=2
        self.assertEqual(ate.grade(result,row),"UNMATCHED_VERIFIED")

    def test_evaluation_level_holds_when_coverage_or_evidence_insufficient(self):
        entries=[(1,"CULTURE",f"e{i}",ate.Observation("PASS","PASS",False)) for i in range(40)]
        self.assertEqual(ate.assess_levels(entries)["highest_supported_level"],1)
        self.assertEqual(ate.assess_levels(entries[:4])["highest_supported_level"],0)
        entries.append((1,"CULTURE","e0",ate.Observation("PASS","GAP",True)))
        self.assertEqual(ate.assess_levels(entries)["highest_supported_level"],0)
        self.assertEqual(ate.assess_levels([(2,d,e,o) for _,d,e,o in entries[:-1]])["highest_supported_level"],0)

    def test_development_worklist_deduplicates_and_excludes_acceptance(self):
        q=self.queue()
        cases=list(self.manifest.cases())
        dev=[c for c in cases if c.split=="development"][:3]
        acc=next(c for c in cases if c.split=="acceptance")
        q.seed(dev+[acc])
        for i in range(3):
            lease=q.claim("development",i+1)
            self.assertTrue(q.finish(lease,ate.Observation("GAP","GAP",False),i+1))
        q.freeze()
        lease=q.claim("acceptance",5)
        q.finish(lease,ate.Observation("GAP","GAP",False),6)
        work=ate.development_worklist(q)
        self.assertEqual(work["distinct_claims_to_review"],1)
        self.assertEqual(work["bounded_rows"][0]["misses"],3)
        self.assertFalse(work["bounded_rows"][0]["source_collection_authorized"])
        self.assertNotEqual(work["bounded_rows"][0]["claim_id"],acc.claim_id)

    def test_authored_curriculum_resume_uses_existing_review(self):
        try:
            import self_qa_loop
        except ModuleNotFoundError as exc:
            if os.getenv("CI")=="true":
                raise
            self.skipTest(f"Local repository subset missing {exc.name}")
        from qa.guide_curriculum import GuideCurriculum
        from test_request_envelopes import CLAIM, QUESTION
        def row(split, prompt, required):
            return {"category":"history_culture_geography","level":"basic","split":split,
                    "family_id":split+":family","template_id":split+":template",
                    "fixture_sha256":("a" if split=="development" else "b")*64,"variant":"core",
                    "prompt":prompt,"domain":"HERITAGE","expected_intent":"KNOWLEDGE",
                    "expected_status":"VERIFIED","required_text":[required],"forbidden_text":[]}
        curriculum=GuideCurriculum("ate-fixture",[row("development",QUESTION,"1993"),
                      row("acceptance","Giới thiệu lịch sử Hội An","Hội An")])
        m=ate.Manifest([CLAIM],self.sha)
        with ate.isolated_engine(m) as engine:
            first=ate.authored_round(curriculum,engine,self.sha,max_batches=1)
            self.assertEqual(first["reviews"]["development"]["pending"],0)
            self.assertEqual(first["checkpoint"]["acceptance"],[])
            second=ate.authored_round(curriculum,engine,self.sha,prior=first["checkpoint"],max_batches=1)
        self.assertEqual(second["reviews"]["acceptance"]["pending"],0)
        self.assertNotIn("development_gaps",second["reviews"]["acceptance"])
        self.assertEqual(second["formal_acceptance"],"LOCKED")

    def test_stop_and_retries_are_bounded(self):
        q=self.queue(); c=next(c for c in self.manifest.cases() if c.split=="development")
        q.seed([c])
        with patch.dict(os.environ,HDVIA_ADAPTIVE_TRAINING_STOP="1"):
            self.assertIsNone(q.claim("development",1))
        for n in range(3):
            lease=q.claim("development",10+n)
            self.assertIsNotNone(lease)
            self.assertTrue(q.fail(lease,10+n))
        self.assertIsNone(q.claim("development",20))
        self.assertEqual(q.stats()["failed"],1)
        with self.assertRaises(ValueError): q.freeze()


if __name__=="__main__":
    unittest.main()
