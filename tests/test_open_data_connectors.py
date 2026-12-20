import json, os, sys
from types import SimpleNamespace
import pytest
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
import open_data_connectors as od

class FakeResponse:
    def __init__(self, payload):
        self.payload=payload
        self.headers=self

    def __enter__(self): return self
    def __exit__(self,*a): pass
    def read(self, size): return json.dumps(self.payload).encode()[:size]
    def get_content_charset(self): return 'utf-8'
    def get(self, key, default=None): return default

def test_status_is_open_data_first(monkeypatch):
    monkeypatch.delenv('GEONAMES_USERNAME', raising=False)
    s=od.open_data_status()
    assert s['providers']['osm_nominatim']['api_key_required'] is False
    assert s['providers']['geonames_download']['enabled'] is True

def test_osm_normalizes_results(monkeypatch):
    monkeypatch.setattr(od.urllib.request, 'urlopen', lambda *a, **k: FakeResponse([{'osm_type':'node','osm_id':1,'name':'Đà Nẵng','display_name':'Đà Nẵng, Việt Nam','lat':'16.05','lon':'108.2','type':'city','category':'place','address':{'city':'Đà Nẵng'}}]))
    monkeypatch.setattr(od.time, 'monotonic', lambda: 100.0)
    monkeypatch.setattr(od.time, 'sleep', lambda _: None)
    od._last_nominatim_call=0
    r=od.osm_nominatim_search('Đà Nẵng')
    assert r['provider']=='osm_nominatim'
    assert r['results'][0]['name']=='Đà Nẵng'
    assert r['attribution']=='© OpenStreetMap contributors'

def test_geonames_normalizes_results(monkeypatch):
    monkeypatch.setenv('GEONAMES_USERNAME','testuser')
    response = FakeResponse({'geonames':[{'geonameId':123,'name':'Hue','lat':'16.46','lng':'107.59','fcl':'P','fcode':'PPLA','countryCode':'VN','adminName1':'Huế','population':500000}]})
    def open_request(request, **kwargs):
        assert request.full_url.startswith("https://secure.geonames.org/")
        return response
    monkeypatch.setattr(od.urllib.request, 'build_opener', lambda _: SimpleNamespace(open=open_request))
    r=od.geonames_search('Huế')
    assert r['provider']=='geonames'
    assert r['results'][0]['geoname_id']==123
    assert r['results'][0]['country_code']=='VN'

def test_geonames_requires_username(monkeypatch):
    monkeypatch.delenv('GEONAMES_USERNAME', raising=False)
    try: od.geonames_search('Huế')
    except ValueError as exc: assert 'GEONAMES_USERNAME' in str(exc)
    else: raise AssertionError('GeoNames username must be required for web service')


def test_production_geocoders_preserve_the_provider_hold(monkeypatch):
    from journey_engine.engine import JourneyIntelligenceEngine

    def unexpected_transport(*args, **kwargs):
        pytest.fail("A held geocoder attempted to open a connection")

    monkeypatch.setenv("VERCEL_ENV", "production")
    monkeypatch.setattr(od.urllib.request, "urlopen", unexpected_transport)
    assert JourneyIntelligenceEngine._nominatim(None, "Đà Nẵng") is None
    assert not od.open_data_status()["providers"]["osm_nominatim"]["enabled"]
    with pytest.raises(ValueError, match="SHARED_PROVIDER_LIMIT_REQUIRED"):
        od.osm_nominatim_search("Đà Nẵng")


def test_transport_error_omits_cause_from_rendered_traceback(monkeypatch):
    from traceback import format_exception
    from urllib.error import URLError

    def unavailable(*args, **kwargs):
        raise URLError("fixture-sensitive")

    monkeypatch.setattr(od.urllib.request, "urlopen", unavailable)
    with pytest.raises(ValueError, match="Không truy cập được nguồn dữ liệu mở") as caught:
        od._get_json("https://example.test/catalog")
    assert "fixture-sensitive" not in "".join(format_exception(caught.value))


def test_geonames_cannot_send_account_to_unreviewed_or_insecure_endpoint(monkeypatch):
    monkeypatch.setenv("GEONAMES_USERNAME", "fixture")
    monkeypatch.setattr(od, "GEONAMES_URL", "http://api.geonames.org/searchJSON")
    with pytest.raises(ValueError, match="chưa được duyệt"):
        od.geonames_search("Huế")
    monkeypatch.setenv("VERCEL_ENV", "production")
    with pytest.raises(ValueError, match="SHARED_PROVIDER_LIMIT_REQUIRED"):
        od.geonames_search("Huế")
    assert not od.open_data_status()["providers"]["geonames"]["enabled"]
