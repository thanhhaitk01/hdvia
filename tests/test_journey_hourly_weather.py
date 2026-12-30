"""Offline tests for optional hourly forecast semantics."""
import os
import unittest
from datetime import datetime,date,timedelta,timezone
from unittest.mock import Mock,patch
from journey_hourly_weather import hourly_packets, review_hourly_window, activity_hourly_review, hourly_review_messages
from journey_alert_overlap import programme_window
from weather_tour_analysis import LOCAL
from journey_engine.engine import JourneyIntelligenceEngine
import public_apis

DAY=date(2026,12,30)
DATE=DAY.isoformat()
NOW=datetime(2026,12,30,6,tzinfo=LOCAL)


def payload(day=DAY,now=NOW):
    start=datetime.combine(day,datetime.min.time())
    times=[(start+timedelta(hours=i)).isoformat(timespec="minutes") for i in range(48)]
    daily={"time":[day.isoformat(),(day+timedelta(days=1)).isoformat()],
           "weather_code":[0,0],"precipitation_probability_max":[10,10],
           "wind_speed_10m_max":[10,10],"temperature_2m_max":[28,28],
           "temperature_2m_min":[20,20],"precipitation_sum":[0,0]}
    hours={"time":times,"precipitation_probability":[10]*48,"wind_speed_10m":[10]*48,
           "temperature_2m":[28]*48,"weather_code":[0]*48}
    hours["precipitation_probability"][10]=80
    hours["wind_speed_10m"][10]=60
    hours["precipitation_probability"][24]=90
    return {"ok":True,"provider":"open_meteo","fetched_at":now.isoformat(),"freshness":{"state":"LIVE"},
            "data":{"latitude":16.0,"longitude":108.0,"timezone":LOCAL.key,"utc_offset_seconds":25200,
            "daily":daily,"hourly":hours,"hourly_units":{"time":"iso8601","precipitation_probability":"%",
               "wind_speed_10m":"km/h","temperature_2m":"°C","weather_code":"wmo code"}}}


def window(start="08:00",end="10:00",target=DATE):
    return programme_window({"start":start,"end":end,"modes":["ROAD"],"time_scope":"EVENT_WINDOW"},target)


class HourlyWeatherTests(unittest.TestCase):
    def test_preceding_hour_rain_not_instant_wind(self):
        packet=hourly_packets(payload(),16,108,DAY,now=NOW)[DATE]
        r=review_hourly_window(packet,window(),DATE,now=NOW)
        self.assertEqual("HOURLY_SAMPLES_AVAILABLE",r["state"])
        self.assertEqual("HIGH",r["level"])
        self.assertEqual([("rain","PRECEDING_HOUR")],[(s["metric"],s["metric_time_basis"]) for s in r["signals"]])
        self.assertFalse(r["safety_clearance"])
        self.assertFalse(r["continuous_coverage_verified"])
        msg=hourly_review_messages({"hourly_activity_reviews":[dict(r,name="Mẫu A")]},DATE)
        self.assertIn("09:00–10:00",msg[0])
        r=review_hourly_window(packet,window("10:00","11:00"),DATE,now=NOW)
        self.assertEqual(["wind"],[s["metric"] for s in r["signals"]])

    def test_midnight_rain_in_preceding_day(self):
        packet=hourly_packets(payload(),16,108,DAY,now=NOW)[DATE]
        # Day windows do not infer a cross-midnight visit; near midnight rain still belongs to preceding hour.
        r=review_hourly_window(packet,window("23:15","23:55"),DATE,now=NOW)
        self.assertEqual("HIGH",r["level"])
        self.assertEqual("HOURLY_PARTIAL",r["state"])
        self.assertEqual("00:00",datetime.fromisoformat(r["signals"][0]["sample_time"]).strftime("%H:%M"))

    def test_stale_wrong_scope_units_and_provider(self):
        for key,value in [("longitude",109),("utc_offset_seconds",0),("timezone","UTC")]:
            p=payload();p["data"][key]=value
            self.assertEqual({},hourly_packets(p,16,108,DAY,now=NOW))
        p=payload();p["data"]["hourly_units"]["wind_speed_10m"]="m/s"
        self.assertEqual({},hourly_packets(p,16,108,DAY,now=NOW))
        p=payload();p["provider"]="visual_crossing"
        self.assertEqual({},hourly_packets(p,16,108,DAY,now=NOW))
        self.assertEqual({},hourly_packets(payload(),16,108,DAY,now=NOW+timedelta(minutes=15)))
        p=payload();p["freshness"]["state"]="ERROR"
        self.assertEqual({},hourly_packets(p,16,108,DAY,now=NOW))

    def test_duplicate_conflict_and_missing_hold(self):
        p=payload()
        h=p["data"]["hourly"]
        h["time"][11]=h["time"][10]; h["precipitation_probability"][11]=0
        packet=hourly_packets(p,16,108,DAY,now=NOW)[DATE]
        r=review_hourly_window(packet,window(),DATE,now=NOW)
        self.assertEqual("HOURLY_PARTIAL",r["state"])
        self.assertEqual("UNKNOWN",r["level"])
        self.assertFalse(r["safety_clearance"])
        self.assertTrue(r["missing_samples"])

    def test_missing_hour_never_invented_and_past_unknown(self):
        p=payload();p["data"]["hourly"]["precipitation_probability"][10]=None
        packet=hourly_packets(p,16,108,DAY,now=NOW)[DATE]
        r=review_hourly_window(packet,window(),DATE,now=NOW)
        self.assertEqual("UNKNOWN",r["level"])
        self.assertEqual("HOURLY_UNCONFIRMED",review_hourly_window(packet,window("01:00","02:00"),DATE,now=NOW)["state"])
        self.assertEqual("HOURLY_UNCONFIRMED",review_hourly_window(packet,None,DATE,now=NOW)["state"])

    def test_identity_and_optional_visit(self):
        packet=hourly_packets(payload(),16,108,DAY,now=NOW)[DATE]
        place={"name":"Mẫu A","entity_id":"qa:a"};rows={"Mẫu A":[{"date":DATE,"hourly_forecast":packet}]}
        event={"text":"tham quan Mẫu A","start":"08:00","end":"10:00","modes":[],
               "source_mentions":[{"resolved_name":"Mẫu A"}]}
        review=activity_hourly_review({"events":[event]},[place],rows,DATE,now=NOW)
        self.assertEqual("HIGH",review[0]["level"])
        self.assertEqual([],activity_hourly_review({"events":[dict(event,choice=True)]},[place],rows,DATE,now=NOW))
        self.assertEqual([],activity_hourly_review({"events":[event]},[place,dict(place,entity_id="qa:b")],rows,DATE,now=NOW))
        self.assertEqual([],activity_hourly_review({"events":[event]},[place],{"Mẫu A":[{"date":DATE}]},DATE,now=NOW))

    def test_provider_request_flag_same_request(self):
        provider=Mock();provider.get.return_value={"ok":True}
        for flag in ("0","1"):
            with patch.dict(os.environ,{"HDVIA_HOURLY_FORECAST_ENABLED":flag}), \
                 patch.dict(public_apis.PROVIDERS,{"open_meteo":provider}), \
                 patch.object(public_apis,"_WEATHER_COOLDOWN_UNTIL",0):
                provider.get.reset_mock()
                public_apis._weather_once(16,108,7)
                provider.get.assert_called_once()
                params=provider.get.call_args.args[1]
                self.assertEqual(flag=="1","hourly" in params)
                self.assertEqual(1,provider.get.call_args.kwargs["max_attempts"])

    def test_integrated_engine_hourly_escalates_day_without_live_call(self):
        now=datetime.now(LOCAL);tomorrow=now.date()+timedelta(days=1);target=tomorrow.isoformat()
        p=payload(now.date(),now)
        p["data"]["hourly"]["precipitation_probability"][34]=80
        place={"name":"Mẫu A","entity_id":"qa:a","lat":16.0,"lon":108.0}
        engine=JourneyIntelligenceEngine()
        day={"day":1,"text":"Mẫu A","places":[place],"stops":[place],"activities":[],"time_windows":[]}
        event={"text":"tham quan Mẫu A","start":"08:00","end":"10:00","modes":[],
               "source_mentions":[{"resolved_name":"Mẫu A"}],"choice":False,"extra":False}
        ops={"days":[{"day":1,"date":target,"events":[event],"transfer_segments":[]}],
             "issues":[],"start_date":target}
        with patch.object(engine,"parse_days",return_value=[day]), \
             patch("journey_engine.engine.review_schedule",return_value=ops), \
             patch("journey_engine.engine.OPEN_API_ADAPTER.weather",return_value=p) as weather, \
             patch("journey_engine.engine.OPEN_API_ADAPTER.route",return_value={"ok":False}), \
             patch("official_hazard_alerts.read_reviewed_snapshot",return_value={}):
            result=engine.analyze("Tour mẫu","Ngày 1: Mẫu A",start_date=target)
        weather.assert_called_once()
        impact=result["weather_impact"][0]
        self.assertEqual("HIGH",impact["level"])
        self.assertEqual("HIGH",impact["hourly_activity_reviews"][0]["level"])
        self.assertFalse(impact["hourly_activity_reviews"][0]["safety_clearance"])
        self.assertIn("Mẫu A",impact["affected_places"])
        self.assertIn("dự báo theo giờ",result["plan_b"][0]["action"])
        # Same daily fixture, absent hourly receipt: retains old day-only level.
        del p["data"]["hourly"]
        with patch.object(engine,"parse_days",return_value=[day]), \
             patch("journey_engine.engine.review_schedule",return_value=ops), \
             patch("journey_engine.engine.OPEN_API_ADAPTER.weather",return_value=p), \
             patch("journey_engine.engine.OPEN_API_ADAPTER.route",return_value={"ok":False}), \
             patch("official_hazard_alerts.read_reviewed_snapshot",return_value={}):
            baseline=engine.analyze("Tour mẫu","Ngày 1: Mẫu A",start_date=target)
        self.assertEqual("LOW",baseline["weather_impact"][0]["level"])
        self.assertNotIn("hourly_activity_reviews",baseline["weather_impact"][0])

    def test_no_hourly_downgrade_or_official_override(self):
        from tour_briefing import day_operational_guidance
        packet=hourly_packets(payload(),16,108,DAY,now=NOW)[DATE]
        r=review_hourly_window(packet,window("07:00","08:00"),DATE,now=NOW)
        self.assertEqual("LOW",r["level"])
        result={"weather_impact":[{"day":1,"level":"HIGH","forecast_dates":[DATE],"action":"Daily warning",
                                   "hourly_activity_reviews":[dict(r,name="Mẫu A")]}]}
        guidance=day_operational_guidance(result,{"day":1,"date":DATE})
        self.assertTrue(guidance["risky"])
        result["weather_impact"][0]["official_messages"]=["Official synthetic warning"]
        guidance=day_operational_guidance(result,{"day":1,"date":DATE})
        self.assertEqual(["Official synthetic warning"],guidance["official"])
        self.assertEqual([],guidance["actions"])

