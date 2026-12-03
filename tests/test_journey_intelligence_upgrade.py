from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from journey_engine import JourneyIntelligenceEngine


def weather(_p):
    return [{"date":f"2026-11-{25+i:02d}","condition":"Mưa","code":61,"tmin":23,"tmax":29,"rain":55,"wind":20} for i in range(7)]

def test_natural_day_markers_are_split():
    e=JourneyIntelligenceEngine(weather_provider=weather)
    days=e.parse_days("Ngày 1 Đà Nẵng, Ngày 2 Hội An, Ngày 3 Huế")
    assert [d["day"] for d in days]==[1,2,3]
    assert [d["places"][0]["name"] for d in days]==["Đà Nẵng","Hội An","Huế"]

def test_journey_has_time_weather_impact_and_memory():
    e=JourneyIntelligenceEngine(weather_provider=weather)
    r=e.analyze("Tour miền Trung", "Ngày 1: Đà Nẵng → Hội An\nNgày 2: Hội An → Huế")
    assert r["version"]=="2.4.2.3"
    assert all("estimated_drive_minutes" in d for d in r["days"])
    assert len(r["weather_impact"])==2
    assert r["journey_memory"]["places"]==["Đà Nẵng","Hội An","Huế"]
    assert all("plan_c" in p for p in r["plan_b"])


def test_multi_day_weather_impact_uses_matching_forecast_slot():
    def weather_slots(_p):
        return [
            {"date":"2026-12-02","condition":"Ngày 1","code":0,"tmin":20,"tmax":25,"rain":5,"wind":10},
            {"date":"2026-12-03","condition":"Ngày 2","code":61,"tmin":20,"tmax":25,"rain":80,"wind":20},
            {"date":"2026-12-04","condition":"Ngày 3","code":0,"tmin":20,"tmax":25,"rain":5,"wind":10},
            {"date":"2026-12-05","condition":"Ngày 4","code":0,"tmin":20,"tmax":25,"rain":5,"wind":10},
            {"date":"2026-12-06","condition":"Ngày 5","code":0,"tmin":20,"tmax":25,"rain":5,"wind":10},
            {"date":"2026-12-07","condition":"Ngày 6","code":0,"tmin":20,"tmax":25,"rain":5,"wind":10},
            {"date":"2026-12-08","condition":"Ngày 7","code":0,"tmin":20,"tmax":25,"rain":5,"wind":10},
        ]
    e=JourneyIntelligenceEngine(weather_provider=weather_slots)
    r=e.analyze("Miền Trung 3 ngày","Ngày 1: Đà Nẵng\nNgày 2: Hội An\nNgày 3: Huế")
    assert [x["level"] for x in r["weather_impact"]]==["LOW","HIGH","LOW"]
    assert r["weather_impact"][1]["max_rain_probability"]==80


def test_duration_only_request_builds_all_requested_days():
    e=JourneyIntelligenceEngine(weather_provider=lambda p: [])
    days=e.parse_days("Phú Quốc 5 ngày 4 đêm")
    assert [d["day"] for d in days]==[1,2,3,4,5]
    assert all(d["places"] for d in days)


def test_reordered_multi_day_route_preserves_day_structure():
    e=JourneyIntelligenceEngine(weather_provider=lambda p: [])
    r=e.analyze("Tuyến đổi thứ tự","Ngày 1: Huế\nNgày 2: Hội An\nNgày 3: Đà Nẵng")
    assert [d["places"][0]["name"] for d in r["days"]]==["Huế","Hội An","Đà Nẵng"]
    assert [d["day"] for d in r["days"]]==[1,2,3]


def test_calendar_date_mapping_exposes_evidence_for_day_1_to_day_7():
    def weather_slots(_p):
        return [
            {"date":f"2026-12-{i:02d}","condition":"Ngày "+str(i-1),"code":0,"tmin":20,"tmax":25,"rain":5,"wind":10}
            for i in range(3,10)
        ]
    e=JourneyIntelligenceEngine(weather_provider=weather_slots)
    r=e.analyze("Tour 7 ngày","Ngày 1: Đà Nẵng\nNgày 2: Hội An\nNgày 3: Huế\nNgày 4: Huế\nNgày 5: Huế\nNgày 6: Huế\nNgày 7: Huế",start_date="2026-12-03")
    assert [x["forecast_dates"] for x in r["weather_impact"]] == [
        ["2026-12-03"],["2026-12-04"],["2026-12-05"],["2026-12-06"],
        ["2026-12-07"],["2026-12-08"],["2026-12-09"]
    ]
    assert all(x["forecast_basis"]=="calendar_date" for x in r["weather_impact"])


def test_calendar_date_mapping_marks_missing_day_unknown_instead_of_low():
    def weather_slots(_p):
        return [
            {"date":"2026-12-03","condition":"Trời quang","code":0,"tmin":20,"tmax":25,"rain":5,"wind":10}
        ]
    e=JourneyIntelligenceEngine(weather_provider=weather_slots)
    r=e.analyze("Tour 3 ngày","Ngày 1: Đà Nẵng\nNgày 2: Hội An\nNgày 3: Huế",start_date="2026-12-03")
    assert [x["level"] for x in r["weather_impact"]] == ["LOW","UNKNOWN","UNKNOWN"]
    assert r["weather_impact"][1]["forecast_dates"] == []
