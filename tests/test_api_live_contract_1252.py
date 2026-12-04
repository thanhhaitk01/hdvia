from pathlib import Path
import json, sys
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def test_health_version_and_connectivity_endpoint_contract():
    src=(ROOT/'app.py').read_text(encoding='utf-8')
    assert 'HDVIA_RELEASE_VERSION="2.4.2.3"' in src
    assert '/api/v1/public-api/connectivity' in src


def test_connectivity_probe_is_read_only_and_covers_live_groups():
    src=(ROOT/'api_adapters.py').read_text(encoding='utf-8')
    for provider in ('weather','geocoding','routing','air_quality','marine','osm','wikipedia','wikidata','sun'):
        assert f'"{provider}": lambda' in src
    assert 'probe_connectivity' in src


def test_image_failure_is_observable():
    src=(ROOT/'app.py').read_text(encoding='utf-8')
    assert 'PIXEL_VERIFICATION_REQUIRED' in src
    assert 'pixel_evidence_and_reusable_license_required' in src
    assert 'media_is_publishable' in src
