"""Offline synthetic forecasts; never provider calls or real travel advisories."""
import unittest
from unittest.mock import patch
from datetime import datetime
from journey_engine.engine import JourneyIntelligenceEngine
from weather_tour_analysis import LOCAL, describe_impact
from journey_risk_evidence import forecast_risk_evidence, transfer_endpoint_review, risk_evidence_messages
from tour_briefing import day_operational_guidance

DATE = "2026-12-30"


def forecast(**kw):
    return {"date":DATE,"code":0,"rain":10,"wind":10,"tmax":29,"provider_state":"LIVE",**kw}


def point(eid, name, **kw):
    return {"entity_id":eid,"name":name,"date":DATE,"level":"LOW",
            "incomplete":False,"signals":[],"official_bulletin_ids":[],**kw}


def segment(**kw):
    return {"origin":"Mẫu A","destination":"Mẫu B","origin_entity_id":"qa:a",
            "destination_entity_id":"qa:b","modes":["ROAD"],**kw}


class JourneyRiskEvidenceTests(unittest.TestCase):
    def test_signal_explains_threshold_and_source(self):
        result=forecast_risk_evidence([forecast(rain=72,wind=31,tmax=35,provider="open_meteo")])
        self.assertEqual("HIGH",result["level"])
        self.assertEqual({"rain","wind","tmax"},{s["metric"] for s in result["signals"]})
        self.assertTrue(all(s["date"]==DATE and s["provider"]=="open_meteo" for s in result["signals"]))
        self.assertFalse(result["safety_clearance"])

    def test_missing_and_error_never_low_or_storm(self):
        r=forecast_risk_evidence([forecast(code=95,provider_state="ERROR")])
        self.assertEqual("UNKNOWN",r["level"])
        self.assertEqual([],r["signals"])
        self.assertFalse(any("dự báo có dông" in line for line in describe_impact([forecast(code=95,provider_state="ERROR")])))
        self.assertEqual("HIGH",forecast_risk_evidence([forecast(rain=80,wind=None)])["level"])
        self.assertTrue(forecast_risk_evidence([forecast(rain=80,wind=None)])["incomplete"])

    def test_identity_date_and_non_corridor_guards(self):
        a=point("qa:a","Mẫu A")
        b=dict(point("qa:b","Mẫu B"),level="HIGH",date="2026-12-31")
        result=transfer_endpoint_review([segment()], [a,b], DATE)["legs"][0]
        self.assertEqual("UNKNOWN",result["screening_level"])
        self.assertFalse(result["endpoint_scope_complete"])
        self.assertFalse(result["corridor_coverage_verified"])
        self.assertFalse(result["hourly_overlap_verified"])
        b["date"]=DATE
        result=transfer_endpoint_review([segment()], [a,b], DATE)["legs"][0]
        self.assertEqual("HIGH",result["screening_level"])
        self.assertTrue(result["endpoint_scope_complete"])
        self.assertFalse(result["safety_clearance"])
        self.assertEqual("UNKNOWN",transfer_endpoint_review([segment()], [a,b,dict(b,level="LOW")], DATE)["legs"][0]["screening_level"])

    def test_official_priority_and_clear_day_scope_in_chat(self):
        signals=forecast_risk_evidence([forecast(rain=80)])["signals"]
        a=point("qa:a","Mẫu A",signals=signals)
        b=point("qa:b","Mẫu B")
        impact={"day":1,"forecast_dates":[DATE],"level":"HIGH",
                "point_risk_evidence":[a],"transfer_weather_review":transfer_endpoint_review([segment()],[dict(a,level="HIGH"),b],DATE)}
        result={"weather_impact":[impact]}
        advice=day_operational_guidance(result,{"day":1,"date":DATE})
        self.assertTrue(any("80%" in x for x in advice["actions"]))
        self.assertTrue(any("dọc tuyến" in x for x in advice["actions"]))
        self.assertFalse(any("80%" in x for x in day_operational_guidance(result,{"day":1,"date":"2026-12-31"})["actions"]))
        impact["official_messages"]=["Cảnh báo giả lập, ưu tiên hướng dẫn chính thức."]
        advice=day_operational_guidance(result,{"day":1,"date":DATE})
        self.assertTrue(advice["official"])
        self.assertEqual([],advice["actions"])

    def test_bound_and_unknown_date(self):
        self.assertEqual("SCOPE_LIMIT",transfer_endpoint_review([segment()]*257,[],DATE)["state"])
        self.assertEqual("UNKNOWN",transfer_endpoint_review([segment()],[point("qa:a","Mẫu A"),point("qa:b","Mẫu B")],None)["legs"][0]["screening_level"])
        self.assertEqual([],risk_evidence_messages({},None))

    def test_engine_analyze_projects_exact_date(self):
        today=datetime.now(LOCAL).date().isoformat()
        places=[{"name":"Mẫu A","entity_id":"qa:a","lat":16.0,"lon":108.0},
                {"name":"Mẫu B","entity_id":"qa:b","lat":16.1,"lon":108.1}]
        engine=JourneyIntelligenceEngine(weather_provider=lambda p:[forecast(date=today,rain=80 if p["entity_id"]=="qa:a" else 5)])
        day={"day":1,"text":"Mẫu A - Mẫu B","places":places,"stops":places,"activities":[],"time_windows":[]}
        ops={"days":[{"day":1,"transfer_segments":[segment()]}],"issues":[],"start_date":today}
        # Exercise real analyze with fixed schedule and fixture forecast; all external providers held.
        with patch.object(engine,"parse_days",return_value=[day]), \
             patch("journey_engine.engine.review_schedule",return_value=ops), \
             patch("journey_engine.engine.OPEN_API_ADAPTER.route",return_value={"ok":False}), \
             patch("official_hazard_alerts.read_reviewed_snapshot",return_value={}):
            result=engine.analyze("Tour mẫu","Ngày 1: Mẫu A – Mẫu B",start_date=today)
        impact=result["weather_impact"][0]
        self.assertEqual("HIGH",impact["level"])
        self.assertEqual("HIGH",impact["transfer_weather_review"]["legs"][0]["screening_level"])
        self.assertEqual("qa:a",impact["point_risk_evidence"][0]["entity_id"])
        self.assertFalse(impact["transfer_weather_review"]["safety_clearance"])
