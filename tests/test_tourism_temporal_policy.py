import unittest
from datetime import datetime, timedelta, timezone
from tempfile import TemporaryDirectory
from pathlib import Path
from tourism_temporal_policy import policy_for,review_due,due_record
from research_completion_ledger import ResearchCompletionLedger
from research_brain import ResearchBrain


class TourismTemporalPolicyTests(unittest.TestCase):
    def test_operator_facts_require_exact_scope(self):
        price=policy_for("PRICE","Giá vé tháng sau")
        hours=policy_for("OPENING_HOURS","Giờ mở cửa")
        self.assertIn("ticket_type",price["required_fields"])
        self.assertIn("operator",price["required_fields"])
        self.assertIn("temporary_exceptions",hours["required_fields"])
        self.assertEqual(price["refresh_interval_hours"],24)
        self.assertEqual(hours["refresh_interval_hours"],24)

    def test_tradition_not_conflated_with_annual_programme(self):
        traditional=policy_for("FESTIVAL","Lễ hội Gióng có nguồn gốc gì?")
        annual=policy_for("FESTIVAL","Lịch tổ chức Festival Huế năm 2027")
        self.assertEqual(traditional["kind"],"FESTIVAL_TRADITION")
        self.assertIsNone(traditional["refresh_interval_hours"])
        self.assertEqual(annual["kind"],"ANNUAL_EVENT_EDITION")
        self.assertIn("edition_year",annual["required_fields"])
        self.assertIn("activity_schedule",annual["required_fields"])

    def test_festival_types_and_programme_stages_are_distinct(self):
        tradition=policy_for("FESTIVAL","Lễ hội truyền thống thường có nghi lễ gì?")
        upcoming=policy_for("FESTIVAL","Chương trình lễ hội truyền thống năm 2027")
        actual=policy_for("FESTIVAL","Hoạt động nào đã diễn ra tại Festival Huế năm 2026?")
        progress=policy_for("CURRENT_EVENTS","Hoạt động nào đang diễn ra tại lễ hội?")
        generic=policy_for("FESTIVAL","Giới thiệu lễ hội")
        self.assertEqual(tradition["festival_request_stage"],"TRADITION_OR_BACKGROUND")
        self.assertEqual(upcoming["festival_request_stage"],"ANNOUNCED_PROGRAMME")
        self.assertEqual(actual["festival_request_stage"],"ACTUAL_OUTCOME")
        self.assertEqual(progress["festival_request_stage"],"IN_PROGRESS")
        self.assertEqual(generic["kind"],"FESTIVAL_PROFILE")
        self.assertIn("actual_occurrence_evidence",actual["required_fields"])
        self.assertNotIn("actual_occurrence_evidence",upcoming["required_fields"])
        self.assertIn("current_activity_confirmation",progress["required_fields"])
        self.assertIn("reviewed_festival_type_labels",generic["required_fields"])
        self.assertEqual(len(generic["allowed_type_labels"]),8)
        self.assertNotIn("festival_type",generic)

    def test_research_preserves_actual_outcome_evidence_hold(self):
        task,=ResearchBrain().plan([{"entity_id":"qa:event","entity":"Lễ hội mẫu",
                  "domain":"FESTIVAL","question":"Hoạt động nào đã thực hiện năm 2026?"}])
        policy=task["temporal_refresh_policy"]
        self.assertEqual(policy["festival_request_stage"],"ACTUAL_OUTCOME")
        self.assertIn("actual_occurrence_evidence",policy["required_fields"])
        self.assertFalse(task["curator_approved_for_publication"])

    def test_refresh_uses_source_check_not_save_time(self):
        now=datetime(2026,12,12,4,tzinfo=timezone.utc)
        policy=policy_for("PRICE")
        self.assertFalse(review_due(policy,(now-timedelta(hours=12)).isoformat(),now=now))
        self.assertTrue(review_due(policy,(now-timedelta(hours=24)).isoformat(),now=now))
        self.assertTrue(due_record({"domain":"PRICE","updated_at":now.isoformat()},now=now))
        self.assertTrue(due_record({"domain":"PRICE","checked_at":now.isoformat(),"valid_to":"2026-12-11"},now=now))

    def test_completed_annual_or_price_review_is_not_permanent(self):
        with TemporaryDirectory() as temp:
            ledger=ResearchCompletionLedger(Path(temp))
            task={"entity_id":"qa:point","entity":"Điểm mẫu","domain":"PRICE","question":"Giá vé hiện tại?"}
            ledger.mark(task,{"decision":"DONE"},{"status":"CANDIDATE_REVIEW"})
            self.assertTrue(ledger.is_completed(task))
            row=ledger.get(task)
            row["observed_at"]=(datetime.now(timezone.utc)-timedelta(hours=25)).isoformat()
            self.assertFalse(ledger.is_completed(task))

    def test_research_task_keeps_publication_hold(self):
        task,=ResearchBrain().plan([{"entity_id":"qa:p","entity":"Điểm mẫu","domain":"OPENING_HOURS","question":"Giờ mở cửa năm nay?","curator_approved_for_publication":True}])
        self.assertEqual(task["publication_policy"],"REVIEW_REQUIRED")
        self.assertFalse(task["curator_approved_for_publication"])
        self.assertEqual(task["temporal_refresh_policy"]["kind"],"OPERATOR_HOURS")


if __name__=="__main__":
    unittest.main()
