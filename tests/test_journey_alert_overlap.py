"""Synthetic, network-free route and official alert window regressions."""
import unittest
from datetime import datetime
from unittest.mock import patch

from journey_alert_overlap import programme_window, review_alert_windows, reviewed_corridor_alerts
from journey_risk_evidence import transfer_endpoint_review
from tour_briefing import attach_tour_briefing, day_operational_guidance
from journey_operations import guide_decision_answer
from province_data import PROVINCES_CURRENT

DAY="2026-12-30"
P=PROVINCES_CURRENT[0]
ID="adm:"+P["code"]


def seg(**kw):
    return {"origin":"Mẫu A","destination":"Mẫu B","origin_entity_id":"qa:a",
            "destination_entity_id":"qa:b","start":"08:00","end":"10:00",
            "time_scope":"EVENT_WINDOW","modes":["ROAD"],**kw}


def alert(eid=ID, start="09:00", end="11:00", **kw):
    return {"entity_id":eid,"bulletin_id":"synthetic-1","revision":1,"place":P["name"],
            "source_url":"https://nchmf.gov.vn/synthetic-only","valid_from":DAY+"T"+start+":00+07:00",
            "valid_to":DAY+"T"+end+":00+07:00",**kw}


def lookup(place, day):
    return {"alerts":[alert(place["entity_id"])],"messages":["Bản tin giả lập dọc tuyến."]}


def review(**kw):
    return {"admin_level":"province","crossing_source":{"url":"https://example.invalid"},
            "boundary_sha256":"b"*64,"route_sha256":"a"*64,
            "crossings":[{"code":P["code"],"name":P["name"]}],**kw}


class JourneyAlertOverlap(unittest.TestCase):
    def test_overlap_half_open_and_timezone(self):
        for s,e,expected in [("09:00","11:00","OVERLAPS_PROGRAMME_WINDOW"),
                             ("06:00","08:00","OUTSIDE_PROGRAMME_WINDOW"),
                             ("10:00","12:00","OUTSIDE_PROGRAMME_WINDOW")]:
            row=review_alert_windows(seg(), DAY, [alert(start=s,end=e)],{ID})[0]
            self.assertEqual(expected,row["state"])
            self.assertFalse(row["safety_clearance"])
        other=alert();other["valid_from"]=DAY+"T02:00:00Z"
        self.assertEqual("OVERLAPS_PROGRAMME_WINDOW",review_alert_windows(seg(),DAY,[other],{ID})[0]["state"])

    def test_unknown_shared_optional_midnight_naive(self):
        for changes in ({"time_scope":"SHARED_EVENT_WINDOW"},{"choice":True},{"end":None},
                        {"start":"22:00","end":"02:00"},{"modes":["ROAD","SEA"]}):
            s=seg();s.update(changes)
            self.assertIsNone(programme_window(s,DAY))
            self.assertEqual("PROGRAMME_WINDOW_UNCONFIRMED",
                             review_alert_windows(s,DAY,[alert()],{ID})[0]["state"])
        row=alert();row["valid_from"]=DAY+"T09:00:00"
        self.assertEqual([],review_alert_windows(seg(),DAY,[row],{ID}))

    def test_wrong_area_date_and_revision(self):
        self.assertEqual([],review_alert_windows(seg(),DAY,[alert("qa:other")],{ID}))
        self.assertEqual([],review_alert_windows(seg(),"2026-12-31",[alert()],{ID}))
        row=review_alert_windows(seg(),DAY,[alert(newer_revision_unconfirmed=True)],{ID})[0]
        self.assertTrue(row["newer_revision_unconfirmed"])

    def test_corridor_exact_scoping_and_no_clearance(self):
        r=reviewed_corridor_alerts(review(),seg(),DAY,lookup=lookup)
        self.assertEqual("MATCHING_REVIEWED_CORRIDOR_ALERT",r["state"])
        self.assertEqual("OVERLAPS_PROGRAMME_WINDOW",r["matches"][0]["state"])
        self.assertFalse(r["official_coverage_complete"])
        self.assertFalse(r["passage_time_verified"])
        self.assertFalse(r["safety_clearance"])
        with patch(__name__+".lookup",side_effect=AssertionError("must not read")) as no:
            for bad in [dict(review(),admin_level="commune"),dict(review(),crossings=[{"code":P["code"],"name":"Sai"}]),dict(review(),route_sha256=None)]:
                self.assertEqual("CORRIDOR_SCOPE_UNCONFIRMED",reviewed_corridor_alerts(bad,seg(),DAY,lookup=no)["state"])
        r=reviewed_corridor_alerts(review(),seg(),DAY,lookup=lambda *a:{"alerts":[]})
        self.assertEqual("OFFICIAL_COVERAGE_UNCONFIRMED",r["state"])
        self.assertFalse(r["safety_clearance"])

    def test_endpoint_temporal_evidence_keeps_day_priority(self):
        points=[{"entity_id":"qa:a","name":"Mẫu A","date":DAY,"level":"HIGH",
                 "incomplete":False,"signals":[],"official_bulletin_ids":["synthetic-1"]}]
        r=transfer_endpoint_review([seg()],points,DAY,official_alerts=[alert("qa:a",start="11:00",end="12:00")])
        leg=r["legs"][0]
        self.assertEqual("HIGH",leg["screening_level"])
        self.assertEqual("OUTSIDE_PROGRAMME_WINDOW",leg["official_window_matches"][0]["state"])
        self.assertFalse(leg["safety_clearance"])

    def test_server_verified_corridor_alert_surfaces_in_guide_answer(self):
        places=[{"name":"Mẫu A","entity_id":"qa:a","lat":16.0,"lon":108.0},
                {"name":"Mẫu B","entity_id":"qa:b","lat":16.1,"lon":108.1}]
        leg=seg(route_geometry_status="OSRM_LIVE_GEOMETRY",
                route_geometry={"type":"LineString","coordinates":[[108.0,16.0],[108.1,16.1]]})
        day={"day":1,"date":DAY,"places":["Mẫu A","Mẫu B"],"transfer_segments":[leg]}
        result={"places":places,"operations":{"kind":"SUPPLIED_TOUR","days":[day],"start_date":DAY}}
        with patch("official_hazard_alerts.read_reviewed_snapshot",return_value={}), \
             patch("official_hazard_alerts.active_alerts",side_effect=lambda place,dates,**kw:lookup(place,dates[0])):
            attach_tour_briefing(result,{},route_evidence=lambda *a,**kw:review())
        guidance=day_operational_guidance(result,day)
        self.assertIn("Bản tin giả lập dọc tuyến.",guidance["official"])
        self.assertTrue(any("giao với khung giờ" in x for x in guidance["official"]))
        self.assertTrue(guidance["official_sources"])
        self.assertTrue(any("dọc tuyến" in x for x in guidance["backups"]))
        self.assertIn("Bản tin giả lập dọc tuyến.",guide_decision_answer(result))
        # Reattachment with no verifier must remove earlier corridor data.
        attach_tour_briefing(result,{})
        self.assertEqual([],day["route_hazard_reviews"])
        self.assertEqual([],day_operational_guidance(result,day)["official"])

    def test_no_transfer_leaves_new_day_unchanged_but_clears_stale_review(self):
        for segments in ({}, {"transfer_segments": []}):
            day = {"day": 1, "date": DAY, **segments}
            result = {"operations": {"kind": "SUPPLIED_TOUR", "days": [day]}}
            attach_tour_briefing(result, {})
            self.assertNotIn("route_hazard_reviews", day)
            day["route_hazard_reviews"] = [reviewed_corridor_alerts(review(), seg(), DAY, lookup=lookup)]
            self.assertTrue(day_operational_guidance(result, day)["official"])
            attach_tour_briefing(result, {})
            self.assertEqual([], day["route_hazard_reviews"])
            self.assertFalse(day_operational_guidance(result, day)["official"])

    def test_scope_unknown_for_saved_different_day(self):
        day={"day":1,"date":"2026-12-31","route_hazard_reviews":[reviewed_corridor_alerts(review(),seg(),DAY,lookup=lookup)]}
        self.assertEqual([],day_operational_guidance({},day)["official"])

    def test_no_match_is_explicitly_unconfirmed_in_guide(self):
        corridor=reviewed_corridor_alerts(review(),seg(),DAY,lookup=lambda *a:{"alerts":[]})
        result={"weather_impact":[{"day":1,"forecast_dates":[DAY],"level":"LOW"}]}
        guidance=day_operational_guidance(result,{"day":1,"date":DAY,"route_hazard_reviews":[corridor]})
        self.assertTrue(guidance["review"])
        self.assertTrue(any("Chưa xác nhận đầy đủ phạm vi bản tin" in x for x in guidance["actions"]))
        self.assertFalse(guidance["official"])

    def test_unambiguous_catalog_alias_keeps_canonical_entity(self):
        crossing={"code":P["code"],"name":P["aliases"][0]}
        records=[]
        r=reviewed_corridor_alerts(dict(review(),crossings=[crossing]),seg(),DAY,
                                  lookup=lambda p,d:(records.append(p),lookup(p,d))[1])
        self.assertEqual([{"entity_id":ID,"name":P["name"]}],records)
        self.assertEqual("MATCHING_REVIEWED_CORRIDOR_ALERT",r["state"])

    def test_duplicate_crossing_deduplicates_lookup(self):
        crossings=review()["crossings"]*3
        calls=[]
        r=reviewed_corridor_alerts(dict(review(),crossings=crossings),seg(),DAY,
                                  lookup=lambda p,d:(calls.append(p),lookup(p,d))[1])
        self.assertEqual(1,len(calls))
        self.assertEqual(1,len(r["matches"]))
