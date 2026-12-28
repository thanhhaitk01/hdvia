"""Replay an independently admitted combined route receipt using the existing rubric."""
from datetime import datetime, timezone
import os
import unittest
from unittest.mock import patch

from knowledge_recognition import recognize
from qa.operational_evidence import assess_operation, provider_review_scope, scoped_provider_answer
from selfqa_catalog import fingerprint


WHEN = datetime(2026, 12, 26, 16, tzinfo=timezone.utc)
QUESTION = "Từ Huế đến Đà Nẵng bao xa và mất bao lâu?"
URL = "https://example.invalid/reviewed-operational-source"
COORDS = [[1.0, 2.0], [3.0, 4.0]]  # synthetic; no route or external provider


class CombinedRouteReceiptReplayTests(unittest.TestCase):
    def setUp(self):
        context = patch.dict(os.environ, {"VERCEL_ENV": "qa", "HDVIA_AUTOMATION_STOP": "1",
                                           "HDVIA_PRODUCTION_LEDGER_READ": "0"})
        context.start()
        self.addCleanup(context.stop)
        for key in ("VERCEL", "DATABASE_URL", "POSTGRES_URL", "HDVIA_PRODUCTION_KNOWLEDGE_READ_URL"):
            os.environ.pop(key, None)
        coordinates = patch("qa.operational_evidence._coordinates", return_value=COORDS)
        coordinates.start()
        self.addCleanup(coordinates.stop)

    def receipt(self, **changes):
        row = dict(receipt_id="route-scope", domain="ROUTE", field="scope",
                   provider_revision="synthetic-1", status="AUTHORIZED", transport_status=200,
                   request_sha256=fingerprint(QUESTION),
                   subject_ids=[e["entity_id"] for e in recognize(QUESTION)["entities"]],
                   source_url=URL, coordinates=COORDS, fact="Tuyến mẫu dài 90 km, mất 2 giờ.",
                   observed_at="2026-12-26T15:50:00+00:00", valid_from="2026-12-26T15:00:00+00:00",
                   valid_to="2026-12-26T18:00:00+00:00")
        return dict(row, **changes)

    def answer(self, rows):
        return scoped_provider_answer(QUESTION, "ROUTE")

    def test_complete_combined_receipt_is_replayed_and_accepted_by_existing_assessor(self):
        row = self.receipt()
        with provider_review_scope([row], approved_sources={URL}, serving_at=WHEN):
            result = self.answer([row])
            self.assertEqual(result["data_status"], "LIVE")
            self.assertEqual(result["operational_evidence"], [row])
            self.assertIsNone(assess_operation(QUESTION, "ROUTE", result, WHEN))

    def test_partial_combined_receipt_is_not_replayed(self):
        for fact in ("Tuyến mẫu dài 90 km.", "Thời gian mẫu 2 giờ."):
            with self.subTest(fact=fact):
                row = self.receipt(fact=fact)
                with provider_review_scope([row], approved_sources={URL}, serving_at=WHEN):
                    self.assertEqual(self.answer([row])["data_status"], "UNKNOWN")

    def test_coordinates_are_still_required_in_order(self):
        for coords in (None, COORDS[::-1], [[0, 0], [0, 0]]):
            with self.subTest(coords=coords):
                row = self.receipt(coordinates=coords)
                if coords is None:
                    row.pop("coordinates")
                with provider_review_scope([row], approved_sources={URL}, serving_at=WHEN):
                    self.assertEqual(self.answer([row])["data_status"], "UNKNOWN")

    def test_no_conflicting_or_mixed_partial_receipts(self):
        complete = self.receipt()
        other = self.receipt(receipt_id="other", fact="Tuyến mẫu dài 100 km, mất 3 giờ.")
        distance = self.receipt(receipt_id="distance", field="distance", fact="Tuyến mẫu dài 90 km.")
        for rows in ([complete, other], [complete, distance]):
            with self.subTest(rows=[r["receipt_id"] for r in rows]):
                with provider_review_scope(rows, approved_sources={URL}, serving_at=WHEN):
                    self.assertEqual(self.answer(rows)["data_status"], "UNKNOWN")

    def test_existing_split_fields_still_replay(self):
        rows = [self.receipt(receipt_id="distance", field="distance", fact="Tuyến mẫu dài 90 km."),
                self.receipt(receipt_id="duration", field="duration", fact="Tuyến mẫu mất 2 giờ.")]
        with provider_review_scope(rows, approved_sources={URL}, serving_at=WHEN):
            result = self.answer(rows)
            self.assertEqual(result["operational_evidence"], rows)
            self.assertIsNone(assess_operation(QUESTION, "ROUTE", result, WHEN))


if __name__ == "__main__":
    unittest.main()
