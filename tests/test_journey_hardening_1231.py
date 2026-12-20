from conversation_engine import ConversationIntelligenceEngine
from journey_engine.engine import JourneyIntelligenceEngine


def test_compact_multi_place_duration_is_itinerary():
    engine = ConversationIntelligenceEngine()
    q = "Đà Nẵng - Hội An - Huế 3 ngày"
    assert "ITINERARY" in engine.detect_intents(q)
    assert engine._primary_intent(q, engine.detect_intents(q)) == "ITINERARY"


def test_compact_multi_place_duration_preserves_all_days():
    result = JourneyIntelligenceEngine().analyze("Hành trình miền Trung", "Đà Nẵng - Hội An - Huế 3 ngày")
    assert [(d["day"], d["places"]) for d in result["days"]] == [
        (1, ["Đà Nẵng"]), (2, ["Hội An"]), (3, ["Huế"])
    ]


def test_unknown_weather_metrics_are_not_marked_low():
    engine = JourneyIntelligenceEngine(weather_provider=lambda _place: [])
    result = engine.analyze("Hành trình", "Đà Nẵng 2 ngày")
    assert all(item["level"] == "UNKNOWN" for item in result["weather_impact"])


def test_local_journey_cache_is_isolated_and_revision_bound(monkeypatch):
    import journey_engine.engine as module
    e=module.JourneyIntelligenceEngine()
    revision=[1]
    monkeypatch.setattr(module,"_reference_revision",lambda:tuple(revision))
    result=e.detect_places("Đà Nẵng")
    assert result[0]["name"]=="Đà Nẵng"
    result[0]["name"]="mutated"
    assert e.detect_places("Đà Nẵng")[0]["name"]=="Đà Nẵng"
    days=e.parse_days("Ngày 1: Huế")
    days[0]["places"].clear()
    assert e.parse_days("Ngày 1: Huế")[0]["places"]
    revision[0]=2
    e.detect_places("Đà Nẵng")
    assert any(k[2]==(2,) for k in e._local_cache)


def test_failed_geocoder_is_not_negative_cached():
    from journey_engine import JourneyIntelligenceEngine
    calls=[]
    def provider(name):
        calls.append(name)
        if len(calls)>1:
            return {"name":name,"lat":1.2,"lon":2.3,"source":"qa"}
    e=JourneyIntelligenceEngine(geocoder=provider)
    assert not e.detect_places("Điểm QA chưa biết")
    assert e.detect_places("Điểm QA chưa biết")[0]["lat"]==1.2
    assert len(calls)==2


def test_disabled_geocoder_never_falls_back_to_network(monkeypatch):
    from journey_engine.engine import JourneyIntelligenceEngine, OPEN_API_ADAPTER
    e=JourneyIntelligenceEngine()
    monkeypatch.setattr(OPEN_API_ADAPTER,"live_geocoding",False)
    monkeypatch.setattr(e,"_persistent_coordinate",lambda name:None)
    def denied(*args):
        raise AssertionError("disabled provider invoked")
    monkeypatch.setattr(OPEN_API_ADAPTER,"geocode",denied)
    monkeypatch.setattr(e,"_nominatim",denied)
    assert e._open_api_geocoder("QA") is None
    monkeypatch.setattr(e,"_persistent_coordinate",lambda name:{"name":name,"lat":1,"lon":2})
    assert e._open_api_geocoder("QA")["lat"]==1
