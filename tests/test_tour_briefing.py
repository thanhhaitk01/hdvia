import unittest
from tour_briefing import attach_tour_briefing


class TourBriefingTests(unittest.TestCase):
    def test_exact_match_day_scope_and_unresolved_corridor(self):
        result = {"operations": {"kind": "SUPPLIED_TOUR", "days": [
            {"day": 1, "places": ["Huế", "Điểm chưa biết"], "transfer_segments": [
                {"origin": "Huế", "destination": "Điểm chưa biết", "mode_label": "Đường bộ"}]},
            {"day": 2, "places": ["Hội An"], "transfer_segments": []}
        ]}}
        catalog = {"huế": {"name": "Huế", "history": "Tư liệu thử nghiệm Huế"},
                   "hội an": {"name": "Hội An", "culture": "Tư liệu thử nghiệm Hội An"},
                   "điểm chưa biết mở rộng": {"name": "Điểm chưa biết mở rộng", "overview": "Không khớp"}}
        attach_tour_briefing(result, catalog)
        a, b = [d["guide_briefing"] for d in result["operations"]["days"]]
        self.assertEqual(a["sites"][0]["status"], "CURATED_REFERENCE")
        self.assertEqual(a["sites"][1]["status"], "NEEDS_RESEARCH")
        self.assertEqual(a["routes"][0]["endpoint_topics"][0]["name"], "Huế")
        self.assertEqual(a["routes"][0]["corridor_status"], "NEEDS_ROUTE_GEOMETRY_AND_ADMIN_CROSSINGS")
        self.assertEqual(b["sites"][0]["name"], "Hội An")
        self.assertNotIn("Hội An", str(a))

    def test_ambiguous_and_optional_legs(self):
        result = {"pending_clarification": [{"mention": "Tên trùng"}],
                  "operations": {"kind": "SUPPLIED_TOUR", "days": [
                      {"day": 1, "places": ["Tên trùng"], "transfer_segments": [
                          {"origin": "Tên trùng", "destination": "B", "choice": True}]}]}}
        attach_tour_briefing(result, {"a": {"name": "Tên trùng", "overview": "Không được gắn"}})
        brief = result["operations"]["days"][0]["guide_briefing"]
        self.assertEqual(brief["sites"][0]["topics"], [])
        self.assertEqual(brief["routes"][0]["endpoint_topics"], [])

    def test_other_intents_unchanged(self):
        result = {"days": [{"day": 1, "places": ["Huế"]}]}
        self.assertEqual(attach_tour_briefing(result, {}), result)
