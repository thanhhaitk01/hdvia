import unittest
from datetime import date
from event_reference_leads import event_leads_for_task, _load
from selfqa_feedback_loop import offline

class EventReferenceLeadsTests(unittest.TestCase):
    def test_actual_leads_scope_and_expiry(self):
        with offline():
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
            print("EVENT_REFERENCE_LEADS 8 held scoped leads; zero verified events")

if __name__ == "__main__":
    unittest.main()
