import json
import unittest
from qa.selfqa_operational_handoff import operational_cases, plan, LANE
from selfqa_research_queue import digest
from research_brain import ResearchBrain
from selfqa_feedback_loop import offline

class OperationalHandoffTests(unittest.TestCase):
    def setUp(self):
        self.row={"entity_name":"Đà Nẵng","expected_domain":"SERVICE",
                  "query":"Dịch vụ nào tại Đà Nẵng còn hoạt động?",
                  "evidence_layer":"DYNAMIC_OR_OPERATIONAL","ok":False,
                  "failures":["knowledge_gap_declared"]}
        self.raw=json.dumps({"target_sha":"head","questions_evaluated":300,
                  "passed":299,"failed":1,"failures":[self.row]}).encode()
        cid=digest(json.dumps([self.row["entity_name"],self.row["expected_domain"],
                               self.row["query"]],ensure_ascii=False).encode())
        self.case={"case_id":cid,"subject":"Đà Nẵng","domain":"SERVICE",
                   "layer":"DYNAMIC_OR_OPERATIONAL","lane":LANE,"failures":self.row["failures"]}
        self.handoff={"report_sha256":digest(self.raw),"target_sha":"head",
                      "checkout_sha":"head","evaluated":300,"passed":299,"failed":1,
                      "lanes":{LANE:1},"cases":[self.case]}

    def test_join_and_fail_closed(self):
        joined=operational_cases(self.handoff,self.raw,"head")
        self.assertEqual(joined[0]["question"],self.row["query"])
        with self.assertRaises(ValueError):
            operational_cases(self.handoff,self.raw,"wrong")
        with self.assertRaises(ValueError):
            operational_cases({**self.handoff,"cases":[]},self.raw,"head")

    def test_real_planner_service_leads_and_no_authority(self):
        joined=operational_cases(self.handoff,self.raw,"head")
        def recognize(q):
            return {"entities":[{"name":"Đà Nẵng","entity_id":"dst:da-nang",
                                 "is_geographic":True}]}
        with offline():
            row,=plan(joined,recognize,ResearchBrain())
        self.assertEqual(row["status"],"WAIT_APPROVED_EXECUTOR")
        self.assertTrue(row["task"]["service_reference_leads"])
        for item in (row,row["task"]):
            self.assertFalse(item["execution_authorized"])
            self.assertFalse(item["source_read_authorized"])
        self.assertFalse(row["publication_authorized"])
        self.assertFalse(row["quality_gap_closed"])

    def test_route_requires_two_distinct_entities_and_direction_review(self):
        case={**self.case,"domain":"ROUTE","question":"Đà Nẵng đến Hội An"}
        a={"name":"Đà Nẵng","entity_id":"dst:da-nang","is_geographic":True}
        b={"name":"Hội An","entity_id":"dst:hoi-an","is_geographic":True}
        with offline():
            for entities in ([a],[a,a]):
                row,=plan([case],lambda q:{"entities":entities},ResearchBrain())
                self.assertEqual(row["status"],"HOLD_IDENTITY_REVIEW")
                self.assertIsNone(row["task"])
            row,=plan([case],lambda q:{"entities":[a,b]},ResearchBrain())
            self.assertTrue(row["task"]["route_direction_review_required"])
            self.assertFalse(row["execution_authorized"])

if __name__=="__main__":
    unittest.main()
