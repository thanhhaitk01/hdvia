import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from tourism_depth_engine import audit_journey, build_image_acquisition_queue, build_knowledge_coverage, enrich

def test_audit_preserves_all_places_and_weather_status():
    result={
        "days":[
            {"day":1,"places":[{"name":"Đà Nẵng"}]},
            {"day":2,"places":[{"name":"Hội An"}]},
            {"day":3,"places":[{"name":"Huế"}]},
        ],
        "places":[{"name":"Đà Nẵng"},{"name":"Hội An"},{"name":"Huế"}],
        "weather":{
            "Đà Nẵng":[{"date":str(i),"code":1} for i in range(7)],
            "Hội An":[{"date":"1","code":1}],
            "Huế":[]
        }
    }
    a=audit_journey(result)
    assert a["place_count"]==3
    assert a["weather_coverage"]["Đà Nẵng"]["complete_7_day"]
    assert a["weather_coverage"]["Hội An"]["status"]=="LIVE_PARTIAL"
    assert a["weather_coverage"]["Huế"]["status"]=="UNKNOWN"
    assert a["continuity_ok"]

def test_image_queue_is_continuous_and_bounded():
    result={"places":[{"name":"Đà Nẵng"},{"name":"Hội An"}],"destination_context":[{"name":"Đà Nẵng","image_url":"https://example/a.jpg","image_source_url":"x"}]}
    q=build_image_acquisition_queue(result, max_per_place=3)
    assert q["continuous_mode"]=="ENABLED"
    assert q["places_queued"]==2
    assert q["queue"][0]["status"]=="HAS_REPRESENTATIVE_IMAGE"
    assert q["queue"][1]["status"]=="SEARCH_REQUIRED"
    assert all(len(x["queries"])<=3 for x in q["queue"])

def test_knowledge_coverage_has_nine_plus_domains():
    result={"destination_context":[{"name":"Đà Nẵng","coordinates":{"lat":1,"lon":2},"history":"h","culture":"c","food":"f","highlights":["x"]}]}
    k=build_knowledge_coverage(result)
    assert k["domain_count"]>=9
    assert "history" in k["places"][0]["covered_domains"]
    assert "economy" in k["places"][0]["missing_domains"]

def test_enrich_is_additive():
    result={"days":[{"day":1,"places":[{"name":"Huế"}]}],"places":[{"name":"Huế"}],"weather":{"Huế":[]}}
    out=enrich(result)
    assert out["places"]==result["places"]
    assert "tourism_depth" in out
    assert out["tourism_depth"]["image_acquisition"]["max_images_per_place"]==3
