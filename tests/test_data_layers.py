"""Bounded deterministic checks: never infer live availability from fixtures."""
from api_adapters import OpenAPIAdapter
from media_warehouse import media_is_publishable
from conversation_engine import ConversationIntelligenceEngine


def test_zero_cache_ttl_never_reuses_old_data(monkeypatch):
    clock = [100.0]
    monkeypatch.setattr("api_adapters.time.time", lambda: clock[0])
    adapter = OpenAPIAdapter()
    calls = []
    def fetch():
        calls.append(True)
        return {"ok": True, "value": len(calls)}
    assert adapter._cached("key", fetch, ttl=0)["value"] == 1
    clock[0] += 1
    assert adapter._cached("key", fetch, ttl=0)["value"] == 2
    assert "key" not in adapter._cache


def test_cache_expires_and_failure_does_not_reuse_expired_value(monkeypatch):
    clock = [100.0]
    monkeypatch.setattr("api_adapters.time.time", lambda: clock[0])
    adapter = OpenAPIAdapter()
    calls = []
    def fetch():
        calls.append(True)
        return {"ok": True, "value": len(calls)}
    assert adapter._cached("key", fetch, ttl=300)["value"] == 1
    clock[0] = 399
    assert adapter._cached("key", fetch, ttl=300)["freshness"]["state"] == "CACHE"
    clock[0] = 400
    error = adapter._cached("key", lambda: {"ok": False}, ttl=300)
    assert error["ok"] is False
    assert error["freshness"]["state"] == "ERROR"
    assert "value" not in error
    assert "key" not in adapter._cache


def test_media_metadata_without_pixel_evidence_is_not_publishable():
    record = {"entity_id": "qa:place", "verified": True, "url": "https://example.org/image.jpg", "source_url": "https://example.org/source", "license": "CC BY 4.0", "artist": "QA fixture creator"}
    assert not media_is_publishable(record)
    record["visual_verification"] = {"status": "VERIFIED", "score": 95, "verdict": "MATCH", "observed_subjects": ["Điểm đến"], "contradictions": []}
    assert media_is_publishable(record)
    record["license"] = "CC BY-NC 4.0"
    assert not media_is_publishable(record)


def test_quang_ngai_poi_answer_contains_source_backed_geography():
    result = ConversationIntelligenceEngine().answer("Các địa danh/POI quan trọng lân cận Quảng Ngãi là gì?")
    assert result["intent"] == "GEOGRAPHY"
    assert "Thiên Ấn" in result["answer"] and "Sơn Mỹ" in result["answer"]
    assert "chưa có danh sách POI" not in result["answer"]
    assert any("hoinghiketnoi.quangngai.gov.vn" in url for row in result.get("knowledge_evidence", []) for url in row.get("source_urls", []))


def test_media_review_reasons_do_not_claim_visual_mismatch():
    from media_warehouse import review_reasons
    row = {"entity_id": "qa:place", "url": "https://example.org/image.jpg", "source_url": "https://example.org/source", "license": "CC BY-NC 4.0", "verified": True}
    assert set(review_reasons(row)) == {"PIXEL_PROOF_MISSING_OR_FAILED", "REUSE_RIGHTS_NOT_APPROVED"}


def test_direct_weather_rejects_stale_forecast_even_with_numbers(monkeypatch):
    from conversation_engine import OPEN_API_ADAPTER
    monkeypatch.setattr(OPEN_API_ADAPTER, "weather", lambda *args, **kwargs: {"ok": True, "freshness": {"state": "CACHE"}, "data": {"daily": {"time": ["2000-01-01"], "temperature_2m_min": [20], "temperature_2m_max": [28]}}})
    result = ConversationIntelligenceEngine().answer("Thời tiết Đà Nẵng hôm nay thế nào?")
    assert result["intent"] == "WEATHER"
    assert result["data_status"] == "UNKNOWN"
    assert "chưa lấy được dữ liệu" in result["answer"].lower()


def test_direct_weather_rejects_date_only_payload(monkeypatch):
    from datetime import datetime, timedelta, timezone
    from conversation_engine import OPEN_API_ADAPTER
    today = datetime.now(timezone(timedelta(hours=7))).date().isoformat()
    monkeypatch.setattr(OPEN_API_ADAPTER, "weather", lambda *args, **kwargs: {"ok": True, "freshness": {"state": "LIVE"}, "data": {"daily": {"time": [today]}}})
    result = ConversationIntelligenceEngine().answer("Thời tiết Đà Nẵng hôm nay thế nào?")
    assert result["data_status"] == "UNKNOWN"
