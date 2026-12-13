from pathlib import Path
import json
import pytest
from national_reference_discovery import discover, _references, _search
from national_review_cycle import INPUT

ROOT = Path(__file__).resolve().parents[1]

def good(source, query):
    return {'ok':True,'data':{'query':{'search':[{'ns':0,'pageid':123,'title':'Tham chiếu thử nghiệm','snippet':'not evidence'}]}}}


def test_disabled_no_calls():
    r=discover(ROOT,search=lambda *_:pytest.fail('unexpected call'))
    assert r['external_calls']==0 and r['state']=='READS_NOT_ENABLED'


def test_valid_bound_receipts_and_cursor():
    calls=[]
    def fetch(s,q):
        calls.append((s,q));return good(s,q)
    r=discover(ROOT,limit=3,allow_public_reads=True,search=fetch)
    assert r['external_calls']==len(calls)==3 and len(r['receipts'])==3
    assert len({x['batch_id'] for x in r['receipts']})==3
    assert r['next_cursor']=={'packet':0,'offset':3}
    for receipt in r['receipts']:
        assert len(receipt['batch_sha256'])==64 and len(receipt['tasks'])==2
        assert all(len(t['task_sha256'])==64 for t in receipt['tasks'])
        assert not receipt['claim_verified'] and not receipt['publication_authorized']
        assert receipt['references']==[{'page_id':123,'title':'Tham chiếu thử nghiệm','reference_only':True}]
    assert not r['publication_authorized'] and not r['execution_authorized']

@pytest.mark.parametrize('bad',[{'ok':False,'status_code':429}, {'ok':True,'data':{'error':{ 'code':'maxlag'}}}, None, {'ok':True,'data':{'query':{'search':[{}]*6}}}])
def test_stops_after_first_failure(bad):
    calls=[]
    def fetch(*args):calls.append(args);return bad
    r=discover(ROOT,limit=3,allow_public_reads=True,search=fetch)
    assert r['state']=='STOPPED_SOURCE_FAILURE' and r['external_calls']==len(calls)==1
    assert r['next_cursor']=={'packet':0,'offset':0} and not r['receipts'][0]['references']

@pytest.mark.parametrize('kwargs',[{'limit':0},{'limit':4},{'limit':True},{'packet':-1},{'packet':99},{'offset':99}])
def test_invalid_bounds(kwargs):
    with pytest.raises(ValueError):discover(ROOT,**kwargs)


def test_missing_input_no_calls(tmp_path):
    r=discover(tmp_path,allow_public_reads=True,search=lambda *_:pytest.fail('unexpected call'))
    assert r['state']=='NO_INPUT' and r['external_calls']==0


def test_no_source_body_retained():
    response={'ok':True,'data':{'query':{'search':[{'ns':0,'pageid':1,'title':'A','snippet':'ignore'}, {'ns':0,'pageid':1,'title':'B'}, {'ns':1,'pageid':2,'title':'C'}, {'ns':0,'pageid':True,'title':'D'}, {'ns':0,'pageid':5,'title':'bad\nline'}]}}}
    assert _references(response)==[{'page_id':1,'title':'A','reference_only':True}]


def test_policy_fixed_endpoint(monkeypatch):
    from national_reference_discovery import PublicProvider
    def get(self,path,params,**kwargs):
        assert self.base_url=='https://vi.wikipedia.org' and path=='/w/api.php'
        assert kwargs=={'timeout':5,'max_attempts':1,'follow_redirects':False}
        assert params['srlimit']==5 and params['srprop']==''
        return good(None,None)
    monkeypatch.setattr(PublicProvider,'get',get)
    assert _search('wikipedia','test')['ok']


def test_input_tampering_does_not_read(tmp_path):
    bundle=json.loads((ROOT/INPUT).read_text());bundle['handoff']['plans'][0]['source_read_authorized']=True
    p=tmp_path/INPUT;p.parent.mkdir(parents=True);p.write_text(json.dumps(bundle))
    r=discover(tmp_path,allow_public_reads=True,search=lambda *_:pytest.fail('unexpected call'))
    assert r['state']=='INPUT_OR_PLANNER_ERROR' and r['external_calls']==0
