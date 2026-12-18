import unittest
from unittest.mock import Mock
from tour_briefing import attach_tour_briefing
from test_reviewed_route_context import (DAY, DESTINATION, ORIGIN, RELEASE_PATH, ROUTE, ROUTE_REVIEW_PATH,
                                         SOURCE, directory_file, prepared)


def reviewed_leg_fixture():
    a = {"name": "Bến Mẫu", "entity_id": "qa:review:a", "lat": 16, "lon": 108}
    b = {"name": "Đồi Mẫu", "entity_id": "qa:review:b", "lat": 16, "lon": 109}
    geometry = {"type": "LineString", "coordinates": [[108, 16], [108.5, 16.4], [109, 16]]}
    leg = {"origin": a["name"], "destination": b["name"], "origin_entity_id": a["entity_id"],
           "destination_entity_id": b["entity_id"], "modes": ["ROAD"], "mode_label": "Đường bộ",
           "route_geometry_status": "OSRM_CACHE_GEOMETRY", "route_geometry": geometry}
    day = {"day": 1, "date": "2027-01-01", "places": [a["name"], b["name"]], "transfer_segments": [leg]}
    return {"operations": {"kind": "SUPPLIED_TOUR", "days": [day]}, "places": [a, b]}, day, leg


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

    def test_briefing_uses_current_verified_order_and_citations_for_exact_leg(self):
        from chat_context import operational_followup

        result, day, leg = reviewed_leg_fixture()
        source = {"url": "https://example.invalid/review", "attribution": "Tài liệu kiểm thử", "license": "Fixture"}
        crossings = [{"code": "QA:A", "name": "Xã Mẫu A"}, {"code": "QA:B", "name": "Xã Mẫu B"},
                     {"code": "QA:A", "name": "Xã Mẫu A"}]
        notice = {"kind": "vehicle_restriction", "detail": "Cảnh báo giả lập cho đúng chặng.",
                  "source": source, "issued_at": "2026-12-31", "valid_until": "2027-01-01"}
        verifier = Mock(return_value={"crossings": crossings, "admin_level": "commune", "route_sha256": "a" * 64,
                                      "boundary_sha256": "b" * 64, "crossing_source": source, "notices": [notice]})
        attach_tour_briefing(result, {}, route_evidence=verifier)
        verifier.assert_called_once_with(leg["route_geometry"], *result["places"], travel_date=day["date"])
        route = day["guide_briefing"]["routes"][0]
        self.assertEqual(route["corridor_status"], "VERIFIED_ADMIN_CROSSINGS")
        self.assertEqual(route["route_evidence"]["crossings"], crossings)
        self.assertEqual(route["route_evidence"]["crossing_source"], source)
        self.assertEqual(route["route_evidence"]["notices"], [notice])
        self.assertIn("chặng có ghi nguồn", day["guide_briefing"]["corridor_note"])
        saved_answer = operational_followup("Ngày 1 thuyết minh theo tuyến", result)["answer"]
        self.assertNotIn(crossings[0]["name"], saved_answer)
        self.assertNotIn(notice["detail"], saved_answer)
        attach_tour_briefing(result, {}, route_evidence=Mock(return_value={}))
        restored = day["guide_briefing"]["routes"][0]
        self.assertEqual(restored["corridor_status"], "NEEDS_REVIEWED_ADMIN_CROSSINGS")
        self.assertNotIn("route_evidence", restored)

    def test_route_briefing_does_not_promote_candidate_trace_or_stored_flags(self):
        result, day, leg = reviewed_leg_fixture()
        leg["corridor_status"] = "VERIFIED_ADMIN_CROSSINGS"
        leg["route_evidence"] = {"crossings": [{"code": "UNKNOWN", "name": "Chưa được duyệt"}]}
        candidate = {"status": "REVIEW_REQUIRED", "route_sha256": "c" * 64, "complete_coverage": True,
                     "intervals": [{"status": "CANDIDATE_CROSSING", "name": "Chưa được duyệt"}]}
        attach_tour_briefing(result, {}, route_evidence=Mock(return_value=candidate))
        route = day["guide_briefing"]["routes"][0]
        self.assertEqual(route["corridor_status"], "NEEDS_REVIEWED_ADMIN_CROSSINGS")
        self.assertNotIn("route_evidence", route)

    def test_review_requires_unambiguous_road_geometry_in_endpoint_order(self):
        for changes in ({"choice": True}, {"modes": ["ROAD", "RAIL"]}, {"origin_entity_id": "wrong-id"},
                        {"route_geometry": {"type": "LineString", "coordinates": [[109, 16], [108, 16]]}}):
            with self.subTest(changes=changes):
                result, day, leg = reviewed_leg_fixture()
                leg.update(changes)
                verifier = Mock()
                attach_tour_briefing(result, {}, route_evidence=verifier)
                verifier.assert_not_called()
                self.assertNotIn("route_evidence", day["guide_briefing"]["routes"][0])


def test_briefing_refresh_uses_real_review_pins_and_holds_other_route_or_date(prepared, tmp_path):
    review, resolve = prepared
    pin = directory_file(tmp_path, ROUTE_REVIEW_PATH, review)
    leg = {"origin": ORIGIN["name"], "destination": DESTINATION["name"], "origin_entity_id": ORIGIN["entity_id"],
           "destination_entity_id": DESTINATION["entity_id"], "modes": ["ROAD"], "mode_label": "Đường bộ",
           "route_geometry_status": "OSRM_CACHE_GEOMETRY", "route_geometry": ROUTE}
    day = {"day": 1, "date": DAY, "places": [leg["origin"], leg["destination"]], "transfer_segments": [leg]}
    result = {"operations": {"kind": "SUPPLIED_TOUR", "days": [day]}, "places": [ORIGIN, DESTINATION]}

    def verify(geometry, origin, destination, *, travel_date):
        return resolve(day=travel_date, geometry=geometry, origin=origin, dest=destination, pin=pin)

    def refresh():
        attach_tour_briefing(result, {}, route_evidence=verify)
        return day["guide_briefing"]["routes"][0]

    current = refresh()
    assert current["corridor_status"] == "VERIFIED_ADMIN_CROSSINGS"
    assert [x["code"] for x in current["route_evidence"]["crossings"]] == ["QA1", "QA2"]
    assert current["route_evidence"]["crossing_source"] == SOURCE
    assert [x["kind"] for x in current["route_evidence"]["notices"]] == ["congestion", "single_access", "vehicle_restriction"]

    day["date"] = "2035-06-12"
    future = refresh()
    assert future["corridor_status"] == "VERIFIED_ADMIN_CROSSINGS"
    assert "notices" not in future["route_evidence"]

    leg["route_geometry"] = {**ROUTE, "coordinates": [[.2, .5], [.6, .2], [1.8, .5]]}
    assert "route_evidence" not in refresh()

    leg["route_geometry"] = ROUTE
    (tmp_path / RELEASE_PATH).unlink()
    withdrawn = refresh()
    assert withdrawn["corridor_status"] == "NEEDS_REVIEWED_ADMIN_CROSSINGS"
    assert "route_evidence" not in withdrawn
