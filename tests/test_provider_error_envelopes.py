import json
from unittest.mock import MagicMock, patch
import pytest
from public_apis import PublicProvider, overpass_query


def response(body):
    res=MagicMock();res.__enter__.return_value=res;res.read.return_value=body
    res.status=200;res.headers.get_content_charset.return_value='utf-8'
    return res


@pytest.mark.parametrize('provider,data,code', [
    ('wikipedia', {'error':{'code':'maxlag','info':'not evidence'}}, 'maxlag'),
    ('wikidata', {'error':{'code':'ratelimited'}}, 'ratelimited'),
    ('wikimedia_commons', {'error':{'code':'readonly'}}, 'readonly'),
    ('open_meteo', {'error':True,'reason':'invalid latitude'}, None),
    ('osm_nominatim', {'error':'not found'}, None),
    ('osrm', {'code':'NoRoute','routes':[]}, None),
    ('sunrise_sunset', {'status':'INVALID_REQUEST','results':{}}, None),
])
def test_provider_error_is_not_live(provider,data,code):
    p=PublicProvider(provider,'https://example.test','test')
    with patch('public_apis.urllib.request.urlopen', return_value=response(json.dumps(data).encode())) as call:
        result=p.get('/test')
    assert result['ok'] is False
    assert result['failure_class']=='PROVIDER_REPORTED_ERROR'
    assert result['status_code']==200
    assert result.get('provider_error_code')==code
    assert 'data' not in result
    call.assert_called_once()

@pytest.mark.parametrize('body',[b'{"x":1e309}',b'{"x":-1e309}',b'{"x":1,"x":2}'])
def test_ambiguous_or_nonfinite_json_rejected(body):
    with patch('public_apis.urllib.request.urlopen',return_value=response(body)):
        result=PublicProvider('qa','https://example.test','QA').get('/test')
    assert not result['ok'] and result['failure_class']=='INVALID_PAYLOAD'

@pytest.mark.parametrize('provider,data', [('open_meteo',{'error':False,'daily':{}}),('osrm',{'code':'Ok','routes':[]}),('sunrise_sunset',{'status':'OK','results':{}}),('wikipedia',{'query':{'pages':{}}}),('qa',[])])
def test_valid_envelopes_remain_supported(provider,data):
    with patch('public_apis.urllib.request.urlopen',return_value=response(json.dumps(data).encode())):
        result=PublicProvider(provider,'https://example.test','QA').get('/test')
    assert result['ok'] is True and result['data']==data


def test_overpass_partial_error_not_success():
    with patch('public_apis._throttle_public_host'),patch('public_apis.urllib.request.urlopen',return_value=response(b'{"elements":[],"remark":"runtime error"}')):
        result=overpass_query('[out:json];out;')
    assert result['ok'] is False and result['failure_class']=='PROVIDER_REPORTED_ERROR'


def test_cache_retries_after_invalid_response():
    from api_adapters import OpenAPIAdapter
    p=PublicProvider('wikipedia','https://example.test','QA'); a=OpenAPIAdapter()
    with patch('public_apis.urllib.request.urlopen',side_effect=[response(b'{"error":{"code":"badrequest"}}'),response(b'{"query":{"pages":{}}}')]) as call:
        first=a._cached('qa:cache',lambda:p.get('/test'))
        second=a._cached('qa:cache',lambda:p.get('/test'))
        third=a._cached('qa:cache',lambda:p.get('/test'))
    assert first['freshness']['state']=='ERROR'
    assert second['freshness']['state']=='LIVE'
    assert third['freshness']['state']=='CACHE'
    assert call.call_count==2


def test_integrated_qa_stops_on_structured_error():
    from qa.integrated_internet_qa import LiveTransport
    p=PublicProvider('wikipedia','https://vi.wikipedia.org','QA')
    original=lambda *a,**kw:{'ok':False,'status_code':200,'failure_class':'PROVIDER_REPORTED_ERROR','provider_error_code':'maxlag'}
    t=LiveTransport(original)
    assert t.get(p)['ok'] is False
    assert t.stopped and len(t.calls)==1
    assert t.get(p)['failure_class']=='QA_SCOPE_HOLD'


def test_persona_qa_stops_on_structured_error():
    from qa.persona_live_research import discover
    from province_data import PROVINCES_CURRENT
    class Provider:
        def get(self,*a,**kw):return {'ok':False,'status_code':200,'failure_class':'PROVIDER_REPORTED_ERROR','provider_error_code':'maxlag'}
    p=PROVINCES_CURRENT[0]
    case={'case_id':'qa-case','role':'GUIDE','subject':p['name'],'province_code':str(p['code']),'domain':'HISTORY','question':'Lịch sử '+p['name']}
    result=discover([case]*3,Provider())
    assert result['request_count']==1 and result['stopped_for_provider']
