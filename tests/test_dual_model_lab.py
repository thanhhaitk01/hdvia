from copy import deepcopy
import json
import pytest
from qa.dual_model_lab import build, assess, compare

@pytest.fixture
def example(tmp_path, monkeypatch):
    import qa.dual_model_lab as lab
    from test_knowledge_publication_regressions import reviewed_claim
    pairs=sorted({pair for _,_,required,_,distractors in lab.CASES for pair in required+distractors})
    rows=[reviewed_claim(knowledge_id=f"qa:lab:{i}",entity_id=f"qa:entity:{i}",
                         entity=entity,topic_id=topic,value=f"Dữ kiện QA giả lập {i}",
                         publication_status="APPROVED_FOR_PUBLICATION")
          for i,(entity,topic) in enumerate(pairs)]
    seed=tmp_path/"lab-fixture.json"
    seed.write_text(json.dumps({"records":rows},ensure_ascii=False),encoding="utf8")
    monkeypatch.setattr(lab,"SEED",seed)
    p,k=build()
    v={'packet_sha256':p['packet_sha256'],'cases':[dict(id=i,**deepcopy(r),answer='Text is not scored.') for i,r in k.items()]}
    return p,k,v

def test_hold_without_second_model(example):
    p,k,v=example
    r=compare(p,k,v)
    assert r['state']=='WAITING_SECOND_MODEL' and r['second'] is None
    assert r['first']['selection_matches']==6 and r['first']['factual_accuracy_score'] is None

def test_agreement_never_certifies_truth(example):
    p,k,v=example
    r=compare(p,k,v,deepcopy(v))
    assert r['state']=='MANUAL_ANSWER_REVIEW_REQUIRED' and not r['automatic_publication']
    assert not r['agreement_is_truth'] and r['second']['factual_accuracy_score'] is None

def test_distractor_is_detected(example):
    p,k,v=example
    row=v['cases'][0]; row['claim_ids'].append(next(e['id'] for e in p['cases'][0]['evidence'] if e['id'] not in row['claim_ids']))
    assert assess(p,k,v)['selection_matches']==5

def test_missing_current_gap_detected(example):
    p,k,v=example
    v['cases'][4]['gaps']=[]
    r=assess(p,k,v); assert r['selection_matches']==5
    assert r['cases'][4]['missing_gaps']==['tomorrow_ferry_status']

@pytest.mark.parametrize('mode',['foreign','duplicate','wrong_packet','extra_field','missing_case','bad_answer','bad_type'])
def test_invalid_proposal(example,mode):
    p,k,v=example
    if mode=='foreign':v['cases'][0]['claim_ids']=['invented']
    elif mode=='duplicate':v['cases'][1]=deepcopy(v['cases'][0])
    elif mode=='wrong_packet':v['packet_sha256']='wrong'
    elif mode=='extra_field':v['cases'][0]['publish']=True
    elif mode=='missing_case':v['cases'].pop()
    elif mode=='bad_answer':v['cases'][0]['answer']=''
    else:v['cases'][0]['gaps']=[{}]
    with pytest.raises(ValueError):assess(p,k,v)

def test_no_prose_accuracy_claim(example):
    p,k,v=example
    v['cases'][0]['answer']='Incorrect or unsupported statement.'
    r=assess(p,k,v)
    assert r['selection_matches']==6 and r['factual_accuracy_score'] is None
    assert r['cases'][0]['answer_review']=='MANUAL_REQUIRED'


def test_incomplete_inventory_holds_lab(tmp_path,monkeypatch):
    import qa.dual_model_lab as lab
    seed=tmp_path/"empty.json"
    seed.write_text('{"records":[]}')
    monkeypatch.setattr(lab,"SEED",seed)
    with pytest.raises(ValueError,match="Reviewed lab inventory incomplete"):
        build()
