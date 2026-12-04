from api_adapters import OpenAPIAdapter


def test_zero_ttl_bypasses_cache_and_does_not_store_results():
    adapter = OpenAPIAdapter.__new__(OpenAPIAdapter)
    adapter.cache_ttl = 0
    adapter._cache = {}
    calls = []

    def fetch():
        calls.append(len(calls) + 1)
        return {"ok": True, "value": calls[-1]}

    first = adapter._cached("image_truth:test", fetch, ttl=0)
    second = adapter._cached("image_truth:test", fetch, ttl=0)

    assert first["value"] == 1
    assert second["value"] == 2
    assert first["cache"] == "miss"
    assert second["cache"] == "miss"
    assert len(calls) == 2
    assert "image_truth:test" not in adapter._cache


def test_positive_ttl_uses_fresh_cache_entry():
    adapter = OpenAPIAdapter.__new__(OpenAPIAdapter)
    adapter.cache_ttl = 60
    adapter._cache = {}
    calls = []

    def fetch():
        calls.append(1)
        return {"ok": True, "value": "verified"}

    first = adapter._cached("image_truth:test", fetch, ttl=60)
    second = adapter._cached("image_truth:test", fetch, ttl=60)

    assert first["cache"] == "miss"
    assert second["cache"] == "hit"
    assert second["value"] == "verified"
    assert len(calls) == 1
