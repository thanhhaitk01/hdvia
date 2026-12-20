import pytest

import coordinate_acquisition
from public_apis import PROVIDERS


@pytest.mark.parametrize("source,reason", [
    ("open_meteo", "HOSTED_PROVIDER_LICENSE_REQUIRED"),
    ("open_meteo_geocoding", "HOSTED_PROVIDER_LICENSE_REQUIRED"),
    ("open_meteo_air_quality", "HOSTED_PROVIDER_LICENSE_REQUIRED"),
    ("open_meteo_marine", "HOSTED_PROVIDER_LICENSE_REQUIRED"),
    ("osm_nominatim", "SHARED_PROVIDER_LIMIT_REQUIRED"),
])
def test_unapproved_production_service_is_held_before_transport(monkeypatch, source, reason):
    monkeypatch.setenv("VERCEL_ENV", "production")

    def outside_call(*args, **kwargs):
        pytest.fail("A held provider cannot make a network request")

    monkeypatch.setattr("urllib.request.urlopen", outside_call)
    result = PROVIDERS[source].get("/v1")
    assert result == {"ok": False, "provider": source, "disabled": True,
                      "failure_class": reason, "attempts": 0}


def test_alternate_coordinate_acquisition_paths_share_the_production_hold(monkeypatch):
    monkeypatch.setenv("VERCEL_ENV", "production")

    def outside_call(*args, **kwargs):
        pytest.fail("Coordinate resolution cannot evade the production hold")

    monkeypatch.setattr("urllib.request.urlopen", outside_call)
    assert coordinate_acquisition._resolve("Đà Nẵng") is None
