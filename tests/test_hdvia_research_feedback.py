import pytest
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from hdvia_automation_control import Ledger,task_inputs,execute
from hdvia_research_feedback import build_feedback,validate_feedback
from test_hdvia_automation_control import inputs

class FeedbackTests(unittest.TestCase):
    @pytest.mark.usefixtures("model_research_stop")
    def test_feedback_resumes_without_replay(self):
        q,t=inputs()
        with TemporaryDirectory() as directory:
            p=Path(directory)/"checkpoint.sqlite"
            l=Ledger(p)
            rows=task_inputs(q,t,feedback=True)
            l.seed(rows)
            self.assertEqual(l.cycle(max_starts=5)["starts"],5)
            l.close()
            l=Ledger(p)
            l.seed(rows)
            a=l.cycle(max_starts=12)
            self.assertEqual(a["starts"],7)
            self.assertEqual(a["after"]["feedback_plans"],4)
            results=[json.loads(r[0]) for r in l.db.execute("SELECT result FROM task WHERE stage='RESEARCH_FEEDBACK'")]
            ids=[f["task_id"] for r in results for f in r["followup_plans"]]
            self.assertEqual(len(ids),8)
            self.assertEqual(len(set(ids)),8)
            self.assertEqual(l.cycle()["starts"],0)
            l.close()
    def test_unresolved_and_scope(self):
        q,t=inputs()
        row=task_inputs(q,t,feedback=True)[2]
        data=json.loads(row[4])
        r=build_feedback(data)
        self.assertEqual(r,build_feedback(data))
        self.assertEqual(r["outcome"],"RESEARCH_AGAIN")
        self.assertEqual(r["verified_facts"],0)
        self.assertTrue(all(f["cell_id"]==data["cell_id"] for f in r["followup_plans"]))
        import copy
        for plan in r["followup_plans"]:
            self.assertEqual(plan["entity_id"],"adm:01")
            self.assertEqual(plan["topic_id"],"topic:01")
            self.assertEqual(plan["parent_task_id"],data["research_task_id"])
            self.assertFalse(plan["execution_authorized"])
            self.assertFalse(plan["source_read_authorized"])
        for key,value in (("entity_id","adm:02"),("topic_id","topic:02"),
                          ("parent_task_id","different"),("execution_authorized",True)):
            tampered=copy.deepcopy(r)
            tampered["followup_plans"][0][key]=value
            with self.assertRaises(ValueError):validate_feedback(tampered)
        r["publication_authorized"]=True
        with self.assertRaises(ValueError):validate_feedback(r)
    def test_no_feedback_before_parent(self):
        q,t=inputs()
        data=json.loads(task_inputs(q,t,feedback=True)[2][4])
        with self.assertRaises(ValueError):execute("RESEARCH_FEEDBACK",data,None)
    def test_topic_34_civil_travel_safety_only(self):
        q,t=inputs(1)
        for r in (q["tasks"][0],t["rows"][0]):r["cell_id"]="adm:01:topic:34"
        data=json.loads(task_inputs(q,t,feedback=True)[2][4])
        r=build_feedback(data)
        self.assertEqual(len(r["followup_plans"]),1)
        self.assertIn("An toàn du lịch dân sự",r["followup_plans"][0]["question"])
if __name__=="__main__":unittest.main()
