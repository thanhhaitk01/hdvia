from entity_context_engine import EntityContextEngine
from relationship_intelligence_engine import RelationshipIntelligenceEngine
from temporal_entity_engine import TemporalEntityEngine
from journey_intelligence_2_4 import JourneyIntelligence24

def test_ba_na_context_and_ambiguity():
    e=EntityContextEngine().classify("Bà Nà","Hôm nay Bà Nà có mưa không?")
    assert "LIVE_WEATHER" in e["context"]
    assert e["ambiguity"]["is_ambiguous"]

def test_relationship_cable_car_and_tourism():
    r=RelationshipIntelligenceEngine().infer([
        {"entity":"Cáp treo Bà Nà","entity_type":"CABLE_CAR"},
        {"entity":"Khu du lịch Bà Nà","entity_type":"TOURISM_COMPLEX"},
    ])
    assert r["edges"][0]["relation"]=="serves_access_to"

def test_temporal_da_nang_and_hue():
    e=TemporalEntityEngine().analyze("Đà Nẵng","Đà Nẵng bây giờ và trước kia có khác không?")
    h=TemporalEntityEngine().analyze("Huế","Huế trước đây và bây giờ có khác không?")
    assert len(e["timeline"])>=2 and len(h["timeline"])>=2

def test_journey_scoring():
    r=JourneyIntelligence24().plan("Nghệ An","Hà Nội",2,[{"name":"A","historical_relevance":1,"route_fit":1,"visitability":1,"weather_score":1,"status_score":1}])
    assert r["ranked_stops"][0]["journey_score"]==1.0


def test_journey_24_scoring_is_bounded_and_weather_aware():
    r=JourneyIntelligence24().plan(
        "Đà Nẵng","Huế",2,
        [{"name":"Huế","historical_relevance":1,"route_fit":1,"visitability":1,"weather_score":0.5,"status_score":1}],
        weather={"Huế":[{"weather_code":63}]},
        status={"resolved_places":1},
    )
    assert r["candidate_count"]==1
    assert 0 <= r["ranked_stops"][0]["journey_score"] <= 1
    assert r["weather_checked"] is True
    assert r["status_checked"] is True


def test_journey_external_freshness_state_and_degraded_flag():
    live = JourneyIntelligence24().plan(
        "Đà Nẵng","Huế",2,
        [{"name":"Huế","historical_relevance":1,"route_fit":1,"visitability":1,"weather_score":1,"status_score":1}],
        weather={"Huế":{"freshness":{"state":"LIVE"}}},
        status={"freshness":{"state":"LIVE"}},
    )
    assert live["external_data_state"] == "LIVE"
    assert live["degraded"] is False

    degraded = JourneyIntelligence24().plan(
        "Đà Nẵng","Huế",2,
        [{"name":"Huế","historical_relevance":1,"route_fit":1,"visitability":1,"weather_score":0.4,"status_score":0.7}],
        weather={"Huế":{"freshness":{"state":"ERROR"}}},
        status={"freshness":{"state":"ERROR"}},
    )
    assert degraded["external_data_state"] == "ERROR"
    assert degraded["degraded"] is True
    assert degraded["ranked_stops"]
    assert 0 <= degraded["ranked_stops"][0]["journey_score"] <= 1
