from pathlib import Path
import json
import pytest
from national_reference_discovery import discover, _references, _search
from national_review_cycle import INPUT, plan_cycle

ROOT = Path(__file__).resolve().parents[1]

@pytest.fixture(scope="module")
def current_input(tmp_path_factory):
    """Generate a valid current held plan through real producer, not retired staging."""
    from qa.national_research_scope import build_scope, rotation_sample
    from qa.knowledge_coverage_diagnostic import capability_profile, FACETS
    from qa.national_gap_handoff import build_handoff
    from province_data import PROVINCE_CATALOG_CURRENT, PROVINCES_CURRENT
    from knowledge_recognition import taxonomy, deep_facets
    from selfqa_feedback_loop import offline
    from national_review_cycle import prepare_current_input
    root = tmp_path_factory.mktemp("national-reference")
    target = "a"*40
    with offline():
        scope = build_scope(PROVINCE_CATALOG_CURRENT, taxonomy(), deep_facets(), target=target)
        rows = [{**r, "province":r["subject"], "query":r["question"],
                 "identity_match":True, "intent_match":True, "answer_contract_pass":False,
                 "exact_scope_traceable":False, "editorial_flags":[],
                 "failures":["knowledge_gap_declared"], "independent_truth_verified":False}
                for r in rotation_sample(scope, 0)]
        fixed = [{"province_code":str(p["code"]), "province":p["name"], "domain":domain,
                  "query":template.format(name=p["name"]), "contract_pass":True, "failures":[]}
                 for p in PROVINCES_CURRENT for domain,template in FACETS.items()]
        doc = {"target_sha":target,"publication_authorized":False,"rows":fixed,
               "rotating_assessment_rows":rows,"primary_capability_profile":capability_profile(rows,10404,0)}
        payload = prepare_current_input(doc,build_handoff(doc),target=target)
    p = root / INPUT
    p.parent.mkdir(parents=True)
    p.write_bytes(payload)
    assert plan_cycle(root)["state"] == "WAIT_APPROVED_EXECUTOR"
    return root

def good(source, query):
    return {'ok':True,'data':{'query':{'search':[{'ns':0,'pageid':123,'title':'Tham chiếu thử nghiệm','snippet':'not evidence'}]}}}


def test_disabled_no_calls(current_input):
    r=discover(current_input,search=lambda *_:pytest.fail('unexpected call'))
    assert r['external_calls']==0 and r['state']=='READS_NOT_ENABLED'


def test_valid_bound_receipts_and_cursor(current_input):
    calls=[]
    def fetch(s,q):
        calls.append((s,q));return good(s,q)
    r=discover(current_input,offset=7,limit=3,allow_public_reads=True,search=fetch)
    assert r['external_calls']==len(calls)==3 and len(r['receipts'])==3
    assert len({x['batch_id'] for x in r['receipts']})==3
    assert r['next_cursor']=={'packet':0,'offset':10}
    groups=plan_cycle(current_input)["plan"]["packets"][0][7:10]
    for receipt, group in zip(r["receipts"],groups):
        assert len(receipt["batch_sha256"])==64 and receipt["tasks"]==group["tasks"] and receipt["tasks"]
        assert all(len(t['task_sha256'])==64 for t in receipt['tasks'])
        assert not receipt['claim_verified'] and not receipt['publication_authorized']
        assert receipt['references']==[{'page_id':123,'title':'Tham chiếu thử nghiệm','reference_only':True}]
    assert not r['publication_authorized'] and not r['execution_authorized']

@pytest.mark.parametrize('bad',[{'ok':False,'status_code':429}, {'ok':True,'data':{'error':{ 'code':'maxlag'}}}, None, {'ok':True,'data':{'query':{'search':[{}]*6}}}])
def test_stops_after_first_failure(bad,current_input):
    calls=[]
    def fetch(*args):calls.append(args);return bad
    r=discover(current_input,offset=7,limit=3,allow_public_reads=True,search=fetch)
    assert r['state']=='STOPPED_SOURCE_FAILURE' and r['external_calls']==len(calls)==1
    assert r['next_cursor']=={'packet':0,'offset':7} and not r['receipts'][0]['references']

@pytest.mark.parametrize('kwargs',[{'limit':0},{'limit':4},{'limit':True},{'packet':-1},{'packet':99},{'offset':99}])
def test_invalid_bounds(kwargs,current_input):
    with pytest.raises(ValueError):discover(current_input,**kwargs)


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


def test_input_tampering_does_not_read(tmp_path,current_input):
    bundle=json.loads((current_input/INPUT).read_text());bundle['handoff']['plans'][0]['source_read_authorized']=True
    p=tmp_path/INPUT;p.parent.mkdir(parents=True);p.write_text(json.dumps(bundle))
    r=discover(tmp_path,allow_public_reads=True,search=lambda *_:pytest.fail('unexpected call'))
    assert r['state']=='INPUT_OR_PLANNER_ERROR' and r['external_calls']==0


@pytest.mark.parametrize("offset", [0,3])
def test_unsupported_domain_or_source_holds_cursor_without_reading(current_input,offset):
    r=discover(current_input,offset=offset,allow_public_reads=True,search=lambda *_:pytest.fail("unexpected read"))
    assert r["state"]=="SOURCE_POLICY_HOLD" and r["external_calls"]==0
    assert r["next_cursor"]=={"packet":0,"offset":offset}
