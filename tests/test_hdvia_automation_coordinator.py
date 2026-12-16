import copy
import pathlib
import unittest
from hdvia_automation_coordinator import CAPABILITIES, inventory, build_review_queue

def fixture():
    rows = []
    for i in range(638):
        rows.append({"cell_id": f"adm:{i//40+1:02}:topic:{i%40+1:02}",
                     "province": f"Test {i//40+1}", "topic": f"Topic {i%40+1}",
                     "status": "LEADS_FOUND", "verified": False,
                     "publication_authorized": False, "leads": [
                         {"url": "https://vi.wikipedia.org/wiki/Test", "verified": False,
                          "publication_authorized": False},
                         {"url": "https://vi.wikipedia.org/wiki/Test", "verified": False,
                          "publication_authorized": False}]})
    return {"planned": 638, "verified_facts": 0, "publication_authorized": False, "rows": rows}

class AutomationCoordinatorTests(unittest.TestCase):
    def test_inventory(self):
        rows = inventory(pathlib.Path(__file__).resolve().parent.parent)
        self.assertEqual(len(rows), 28)
        self.assertEqual(len({r["id"] for r in rows}), 28)
        self.assertEqual([r["id"] for r in rows[-2:]],["27","28"])
        self.assertTrue(all(r["route"]=="PLAN_ONLY" for r in rows[-2:]))
        self.assertEqual(sum(r["group"]=="control" for r in rows),6)
        self.assertTrue(all(r["acceptance"] == "NOT_VERIFIED" for r in rows))
    def test_candidate_queue_and_dedup(self):
        result = build_review_queue(fixture())
        self.assertEqual(result["queued"], 638)
        self.assertEqual(len({t["task_id"] for t in result["tasks"]}), 638)
        self.assertEqual(result["published_facts"], 0)
        self.assertTrue(all(len(t["leads"]) == 1 and t["publication_authorized"] is False for t in result["tasks"]))
        for task in result["tasks"]:
            eid,number=task["cell_id"].rsplit(":topic:",1)
            self.assertEqual((task["entity_id"],task["topic_id"]),(eid,"topic:"+number))
            self.assertTrue(task["review_only"])
            self.assertFalse(task["execution_authorized"])
            self.assertFalse(task["source_read_authorized"])
    def test_bounded_queue(self):
        result = build_review_queue(fixture(), limit=20)
        self.assertEqual((result["queued"], result["remaining"]), (20,618))
        for limit in (0,639,True):
            with self.assertRaises(ValueError): build_review_queue(fixture(), limit=limit)
    def test_reject_invalid_evidence(self):
        for mutation in ("host","promotion","duplicate","missing","failure"):
            report = fixture()
            row = report["rows"][0]
            if mutation == "host": row["leads"][0]["url"] = "https://vi.wikipedia.org.example/wiki/Test"
            elif mutation == "promotion": row["leads"][0]["verified"] = True
            elif mutation == "duplicate": report["rows"][1]["cell_id"] = row["cell_id"]
            elif mutation == "missing": report["rows"].pop()
            elif mutation == "failure": row["status"] = "PROVIDER_ERROR"
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                build_review_queue(report)

if __name__ == "__main__":
    unittest.main()
