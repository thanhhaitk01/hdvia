import json
import unittest
from datetime import date

import event_reference_leads as leads
from event_reference_leads import _load, event_leads_for_task
from selfqa_feedback_loop import offline
from tests.event_leads_fixture import synthetic_event_leads


class PackagedEventReferenceLeadsTests(unittest.TestCase):
    def test_packaged_event_reference_leads_are_empty(self):
        with offline():
            self.assertEqual(json.loads(leads.FILE.read_text(encoding="utf-8"))["records"], [])
            self.assertEqual(_load(), ())
            task = {"entity_id": "dst:da-nang", "domain": "FESTIVAL"}
            self.assertEqual(event_leads_for_task(task, today=date(2026,12,12)), [])


class EventReferenceLeadsTests(unittest.TestCase):
    def setUp(self):
        self.snapshot_path, self.snapshot = self.enterContext(synthetic_event_leads())

    def test_actual_leads_scope_and_expiry(self):
        rows = _load()
        self.assertEqual(len(rows), 8)
        for row in rows:
            task = {"entity_id": row["entity_id"], "domain": "FESTIVAL"}
            lead, = event_leads_for_task(task, today=date(2026,12,11))
            self.assertEqual(lead["status"], "HOLD_FULL_TEXT_REVIEW")
            self.assertFalse(lead["verified"])
            self.assertFalse(lead["live_confirmed"])
            self.assertFalse(lead["publication_authorized"])
            self.assertEqual(event_leads_for_task({**task, "domain":"WEATHER"}, today=date(2026,12,11)), [])
            self.assertEqual(event_leads_for_task({**task, "candidate_status":"HOLD_IDENTITY"}, today=date(2026,12,11)), [])
            self.assertEqual(event_leads_for_task(task, today=date(2027,1,4)), [])
        q = {"entity_id":"dst:da-nang","domain":"CURRENT"}
        self.assertEqual(event_leads_for_task(q,today=date(2026,12,14))[0]["status"],
                         "HOLD_RECHECK_AND_FULL_TEXT_REVIEW")
        print("EVENT_REFERENCE_LEADS 8 synthetic held scoped leads; zero verified events")

    def test_announcement_leads_do_not_answer_other_stages_or_years(self):
        task={"entity_id":"dst:da-nang","domain":"FESTIVAL"}
        today=date(2026,12,12)
        for q in ("Lễ hội năm 2025","Lễ hội năm 2028","Hoạt động nào đã diễn ra?",
                  "Hoạt động nào đang diễn ra?","Nguồn gốc lễ hội?"):
            self.assertEqual(event_leads_for_task({**task,"question":q},today=today),[])
        self.assertTrue(event_leads_for_task({**task,"question":"Lễ hội năm 2027"},today=today))

    def test_reviewed_document_remains_candidate_with_distinct_place_scope(self):
        today=date(2026,12,13)
        dn,=event_leads_for_task({"entity_id":"dst:da-nang","domain":"FESTIVAL"},today=today)
        ha,=event_leads_for_task({"entity_id":"dst:hoi-an","domain":"FESTIVAL"},today=today)
        for lead in (dn,ha):
            review=lead["document_review"]
            self.assertEqual(review["document_number"],"QA-014/KH")
            self.assertFalse(review["original_bytes_verified"])
            self.assertFalse(review["signature_verified"])
            self.assertFalse(review["latest_revision_verified"])
            self.assertFalse(lead["verified"])
            self.assertFalse(lead["publication_authorized"])
        self.assertIn("Sân khấu QA A",dn["document_review"]["summary"])
        self.assertNotIn("Vườn trưng bày QA B",dn["document_review"]["summary"])
        self.assertIn("Vườn trưng bày QA B",ha["document_review"]["summary"])
        self.assertNotIn("Sân khấu QA A",ha["document_review"]["summary"])
        self.assertEqual(ha["document_review"]["pages"],[2,7])
        ha["document_review"]["pages"].append(999)
        fresh,=event_leads_for_task({"entity_id":"dst:hoi-an","domain":"FESTIVAL"},today=today)
        self.assertEqual(fresh["document_review"]["pages"],[2,7])

    def test_conflicting_official_schedules_remain_held_and_isolated(self):
        task={"entity_id":"dst:hue","domain":"FESTIVAL"}
        old,=event_leads_for_task(task,today=date(2026,12,12))
        self.assertNotIn("schedule_conflict",old)
        lead,=event_leads_for_task(task,today=date(2026,12,13))
        conflict=lead["schedule_conflict"]
        self.assertEqual(conflict["state"],"HOLD_SCHEDULE_RECONCILIATION")
        self.assertEqual({(r["start"],r["end"]) for r in conflict["source_records"]},
                         {("2026-12-09","2026-12-25"),("2026-12-16","2026-12-21")})
        self.assertFalse(lead["verified"])
        self.assertFalse(conflict["publication_authorized"])
        conflict["source_records"][0]["start"]="2099-01-01"
        fresh,=event_leads_for_task(task,today=date(2026,12,13))
        self.assertEqual(fresh["schedule_conflict"]["source_records"][0]["start"],"2026-12-09")
        other,=event_leads_for_task({"entity_id":"dst:da-nang","domain":"FESTIVAL"},today=date(2026,12,13))
        self.assertNotIn("schedule_conflict",other)
        self.assertTrue(event_leads_for_task(task,today=date(2026,12,24)))
        self.assertEqual(event_leads_for_task(task,today=date(2026,12,26)),[])
        early,=event_leads_for_task({"entity_id":"dst:da-nang","domain":"FESTIVAL"},today=date(2026,12,12))
        self.assertNotIn("document_review",early)

    def test_publisher_page_review_does_not_confirm_event_or_extend_due(self):
        for eid in ("dst:da-nang","dst:hoi-an","dst:hue","dst:da-lat"):
            task={"entity_id":eid,"domain":"FESTIVAL"}
            older,=event_leads_for_task(task,today=date(2026,12,13))
            self.assertNotIn("publisher_page_review",older)
            lead,=event_leads_for_task(task,today=date(2026,12,14))
            review=lead["publisher_page_review"]
            self.assertEqual(review["state"],"PUBLISHER_PAGE_READ_ANNOUNCEMENT_ONLY")
            self.assertIn(review["source_url"],lead["source_urls"])
            self.assertFalse(review["latest_revision_verified"])
            self.assertFalse(review["live_confirmed"])
            self.assertFalse(review["publication_authorized"])
            self.assertFalse(lead["verified"])
            self.assertEqual(lead["status"],"HOLD_RECHECK_AND_FULL_TEXT_REVIEW")
            review["scope_summary"]="mutated"
            fresh,=event_leads_for_task(task,today=date(2026,12,14))
            self.assertNotEqual(fresh["publisher_page_review"]["scope_summary"],"mutated")
            self.assertEqual(event_leads_for_task({**task,"question":"Lễ hội đã diễn ra chưa?"},today=date(2026,12,14)),[])
        hue,=event_leads_for_task({"entity_id":"dst:hue","domain":"FESTIVAL"},today=date(2026,12,14))
        self.assertEqual(hue["schedule_conflict"]["state"],"HOLD_SCHEDULE_RECONCILIATION")

    def test_snapshot_changes_and_deletion_invalidate_cache(self):
        path = self.snapshot_path
        self.assertEqual(len(_load()), 8)
        one_record = {**self.snapshot, "records": self.snapshot["records"][:1]}
        path.write_text(json.dumps(one_record), encoding="utf-8")
        self.assertEqual(len(_load()), 1)

        replacement = path.with_name("replacement.json")
        two_records = {**self.snapshot, "records": self.snapshot["records"][:2]}
        replacement.write_text(json.dumps(two_records), encoding="utf-8")
        replacement.replace(path)
        self.assertEqual(len(_load()), 2)
        path.write_text("{invalid", encoding="utf-8")
        self.assertEqual(_load(), ())

        path.write_text(json.dumps(one_record), encoding="utf-8")
        self.assertEqual(len(_load()), 1)
        path.unlink()
        self.assertEqual(_load(), ())

if __name__ == "__main__":
    unittest.main()
