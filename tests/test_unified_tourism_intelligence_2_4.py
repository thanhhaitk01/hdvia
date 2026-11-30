from unified_tourism_intelligence_view import build_unified_view


def test_unified_view_keeps_all_major_domains():
    result={
        "query":"Hôm nay Bà Nà có mưa không?",
        "answer":"Bà Nà hôm nay có khả năng có mưa.",
        "intent":"WEATHER",
        "confidence":"HIGH",
        "data_status":"LIVE",
        "places":[{"name":"Bà Nà","entity_type":"TOURISM_COMPLEX","knowledge_status":"VERIFIED","image_url":"https://example.test/banahill.jpg"}],
        "weather":{"Bà Nà":[{"date":"2026-11-30","condition":"Mưa","rain":70,"tmax":24,"tmin":18,"wind":22}]},
        "risks":[{"place":"Bà Nà","level":"MEDIUM","reason":"Khả năng mưa"}],
        "knowledge_evidence":[{"claim_key":"banana:type","value":"Khu du lịch","status":"VERIFIED"}],
        "sources":["Open-Meteo","Wikipedia"],
        "predicted_questions":["Ngày mai Bà Nà có mưa không?"]
    }
    v=build_unified_view(result)
    assert v["enabled"] is True
    assert v["entities"][0]["type"]=="TOURISM_COMPLEX"
    assert v["live"]["weather"][0]["place"]=="Bà Nà"
    assert v["alerts"][0]["level"]=="MEDIUM"
    assert v["knowledge"]["status"]=="VERIFIED"
    assert v["media"][0]["image_url"].endswith("banahill.jpg")


def test_unknown_entity_remains_unknown_without_fake_claims():
    v=build_unified_view({"query":"Món X ở Sài Gòn ở đâu?","answer":"Chưa đủ dữ liệu để xác minh.","data_status":"UNKNOWN"})
    assert v["data_state"]=="UNKNOWN"
    assert v["knowledge"]["status"]=="UNKNOWN"
    assert v["entities"]==[]


def test_unified_view_exposes_central_nervous_system_trace():
    cns={"mandatory":True,"stage":"DISCOVER→ENTITY→CONTEXT→CAPABILITY→ROUTING","specialist_dispatch":[]}
    v=build_unified_view({"query":"Hôm nay Bà Nà có mưa không?","central_nervous_system":cns})
    assert v["trace"]["central_nervous_system"]["mandatory"] is True
    assert v["trace"]["central_nervous_system"]["stage"].endswith("ROUTING")
