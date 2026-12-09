import unittest
from chat_context import contextualize, issue_context, read_context
from coverage_registry import resolve_known_place

class ChatAttachmentRegressions(unittest.TestCase):
    def test_missing_tour_context(self):
        q="Hãy cho tôi thông tin về hành trình này nếu ngày mai xuất phát"
        _, scoped, clarification = contextualize(q, {"subjects":["Bà Nà Hills"],"journey_id":None})
        self.assertFalse(scoped)
        self.assertTrue(clarification)

    def test_empty_journey_does_not_get_context_id(self):
        token = issue_context("qa-test-secret", 1, 1, {"days":[{"day":1}],"places":[],"intent":"ITINERARY"}, 2)
        self.assertIsNone(read_context("qa-test-secret",token,1,1)["journey_id"])

    def test_ba_na_has_point_specific_catalog(self):
        matches=resolve_known_place("Bà Nà")
        row=next(r for r in matches if r["name"]=="Bà Nà Hills")
        self.assertIn("Cầu Vàng",row["catalog"]["highlights"])
        self.assertTrue(row["catalog"]["source_urls"])
