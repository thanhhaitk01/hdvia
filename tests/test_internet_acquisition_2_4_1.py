from internet_acquisition_pipeline import freshness_policy, normalize_source_result, run


def test_freshness_policy_live_domains():
    assert freshness_policy("WEATHER")["requires_live"] is True
    assert freshness_policy("WEATHER")["ttl_minutes"] == 15
    assert freshness_policy("HISTORY")["requires_live"] is False


def test_normalize_fetch_preserves_lineage_and_health():
    r = normalize_source_result("open_meteo", {"ok": True, "status_code": 200, "data": {"x": 1}, "latency_ms": 12.5}, task={"domain": "WEATHER"})
    assert r["status"] == "FETCHED"
    assert r["status_code"] == 200
    assert r["lineage"]["source"] == "open_meteo"
    assert r["freshness_policy"]["requires_live"] is True


def test_live_unavailable_is_explicit_without_promotion(tmp_path, model_research_stop):
    class C:
        def collect(self, task, limit=5):
            return {"ok": True, "sources": [{"source": "open_meteo", "result": {"ok": False, "provider": "open_meteo", "error": "dns", "error_type": "URLError"}}], "observations": []}
    class V:
        def validate_observations(self, obs): return {"observations": obs}
    class E:
        def assess(self, obs, domain): return {"status": "NO_EVIDENCE", "selected": None}
    class P:
        def promote(self, task, evidence): return {"promoted": False, "reason": "NO_EVIDENCE"}
    out = run({"task_id":"t","entity":"Bà Nà","domain":"WEATHER","question":"hôm nay có mưa không"}, C(), V(), E(), P(), source_limit=1)
    assert out["state"] == "LIVE_UNAVAILABLE"
    assert out["fetch"]["live_unavailable"][0]["error_type"] == "URLError"
    assert out["promotion"]["promoted"] is False


def test_missing_provider_timestamp_is_not_invented():
    result=normalize_source_result("open_meteo",{"ok":True,"data":{}},task={"domain":"WEATHER"})
    assert result["fetched_at"] is None
    assert result["lineage"]["fetched_at"] is None
    assert result["normalized_at"]
    timestamp="2025-01-01T00:00:00Z"
    result=normalize_source_result("open_meteo",{"ok":True,"data":{},"fetched_at":timestamp},task={"domain":"WEATHER"})
    assert result["fetched_at"]==result["lineage"]["fetched_at"]==timestamp
