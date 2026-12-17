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

    def test_route_narration_context_uses_ordered_candidates_without_promoting_facts(self):
        from chat_context import operational_followup
        a={"name":"A","entity_id":"qa:a","lat":16,"lon":108}
        b={"name":"B","entity_id":"qa:b","lat":16,"lon":109}
        geometry={"type":"LineString","coordinates":[[108,16],[108.5,16.4],[109,16]]}
        result={"places":[a,b],"operations":{"kind":"SUPPLIED_TOUR","days":[
            {"day":1,"places":["A","B"],"transfer_segments":[
                {"origin":"A","destination":"B","origin_entity_id":"qa:a","destination_entity_id":"qa:b",
                 "mode_label":"Đường bộ","modes":["ROAD"],"route_geometry_status":"OSRM_CACHE_GEOMETRY",
                 "route_geometry":geometry}]},
            {"day":2,"places":["Other"],"transfer_segments":[]}]}}
        cards={"r2":{"name":"Điểm sau","lat":16.2,"lon":108.75,"history":"UNREVIEWED_FACT"},
               "r1":{"name":"Điểm trước","lat":16.2,"lon":108.25,"history":"UNREVIEWED_FACT"},
               "other":{"name":"Other","history":"OTHER_DAY"}}
        attach_tour_briefing(result,cards)
        r=result["operations"]["days"][0]["guide_briefing"]["routes"][0]
        self.assertEqual([x["name"] for x in r["route_references"]],["Điểm trước","Điểm sau"])
        self.assertEqual(r["corridor_status"],"NEEDS_REVIEWED_ADMIN_CROSSINGS")
        answer=operational_followup("Ngày 1 thuyết minh theo tuyến",result)["answer"]
        self.assertIn("Điểm trước → Điểm sau",answer)
        self.assertIn("chưa xác minh",answer.lower())
        self.assertNotIn("UNREVIEWED_FACT",answer)
        self.assertNotIn("OTHER_DAY",answer)

    def test_route_narration_geometry_unavailable_is_not_replaced_with_site_facts(self):
        from chat_context import operational_followup
        result={"operations":{"kind":"SUPPLIED_TOUR","days":[{"day":1,"places":["A","B"],
                 "transfer_segments":[{"origin":"A","destination":"B","mode_label":"Đường bộ"}]}]}}
        attach_tour_briefing(result,{"a":{"name":"A","history":"ENDPOINT_FACT"}})
        answer=operational_followup("Ngày 1 thuyết minh theo tuyến",result)["answer"]
        self.assertIn("chưa",answer.lower())
        self.assertNotIn("ENDPOINT_FACT",answer)
