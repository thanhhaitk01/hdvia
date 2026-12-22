import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))


def test_new_routing_flag_overrides_legacy_false(monkeypatch):
    monkeypatch.setenv("HDVIA_LIVE_ROUTING", "false")
    monkeypatch.setenv("HDVIA_ENABLE_LIVE_ROUTING", "true")
    from api_adapters import OpenAPIAdapter
    adapter = OpenAPIAdapter()
    assert adapter.live_routing is True


def test_legacy_routing_flag_still_works(monkeypatch):
    monkeypatch.delenv("HDVIA_ENABLE_LIVE_ROUTING", raising=False)
    monkeypatch.setenv("HDVIA_LIVE_ROUTING", "true")
    from api_adapters import OpenAPIAdapter
    adapter = OpenAPIAdapter()
    assert adapter.live_routing is True


def test_routing_remains_disabled_by_default(monkeypatch):
    monkeypatch.delenv("HDVIA_ENABLE_LIVE_ROUTING", raising=False)
    monkeypatch.delenv("HDVIA_LIVE_ROUTING", raising=False)
    from api_adapters import OpenAPIAdapter
    adapter = OpenAPIAdapter()
    assert adapter.live_routing is False


def test_status_reports_only_approved_profiles(monkeypatch):
    from api_adapters import OpenAPIAdapter

    monkeypatch.setenv("HDVIA_ENABLE_LIVE_ROUTING", "true")
    monkeypatch.delenv("HDVIA_OSRM_REVIEWED_BASE_URL", raising=False)
    adapter = OpenAPIAdapter()
    assert adapter.status()["providers"]["routing"]["enabled"] is False
    monkeypatch.setenv("HDVIA_OSRM_REVIEWED_BASE_URL", "https://reviewed-router.example.invalid")
    monkeypatch.setenv("HDVIA_OSRM_REVIEWED_PROFILES", "cycling")
    assert adapter.status()["providers"]["routing"]["enabled"] is True
    assert adapter.route("1,2;3,4", profile="driving")["disabled"] is True
