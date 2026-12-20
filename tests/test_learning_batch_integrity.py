import json
from concurrent.futures import ThreadPoolExecutor
import pytest
from knowledge_change_detector import KnowledgeChangeDetector
from learning_priority_engine import LearningPriorityEngine


def test_batch_persists_once_and_keeps_transition_history(tmp_path, monkeypatch):
    d=KnowledgeChangeDetector(tmp_path/'state.json'); loads=[]; saves=[]
    orig_load,orig_save=d._load,d._save
    monkeypatch.setattr(d,'_load',lambda: (loads.append(1),orig_load())[1])
    monkeypatch.setattr(d,'_save',lambda x: (saves.append(1),orig_save(x))[1])
    with d.batch():
        assert d.observe('a',1)['status']=='NEW'
        assert d.observe('a',2)['status']=='CHANGED'
        assert d.observe('b',3,retained=True)['observed_at'] is None
    assert len(loads)==len(saves)==1
    s=json.loads(d.state_path.read_text()); assert s['observations']['a']['value']==2
    assert s['recent_revisions']['a'][0]['value']==1


def test_batch_rollback(tmp_path):
    d=KnowledgeChangeDetector(tmp_path/'state.json');d.observe('a',1); before=d.state_path.read_bytes()
    with pytest.raises(RuntimeError):
        with d.batch():
            d.observe('a',2);raise RuntimeError('fixture')
    assert d.state_path.read_bytes()==before
    assert d.observe('a',1)['status']=='UNCHANGED'


def test_invalid_store_never_replaced(tmp_path):
    p=tmp_path/'state.json';p.write_text('{invalid')
    with pytest.raises(ValueError): KnowledgeChangeDetector(p).observe('a',1)
    assert p.read_text()=='{invalid'


def test_parallel_writers_keep_both_observations(tmp_path):
    p=tmp_path/'state.json'
    def write(i):
        d=KnowledgeChangeDetector(p)
        with d.batch():
            for j in range(20):d.observe(f'{i}:{j}',j)
    with ThreadPoolExecutor(max_workers=2) as ex:list(ex.map(write,range(2)))
    assert len(json.loads(p.read_text())['observations'])==40

@pytest.mark.parametrize('value',[None,True,float('nan'),float('inf'),-1,2,'bad',{}])
def test_invalid_ranking_signals_are_bounded(value):
    row=LearningPriorityEngine().score({'risk':value})
    assert row['score']==0 and row['priority']=='LOW'

@pytest.mark.parametrize('limit',[True,0,-1,float('nan'),float('inf')])
def test_invalid_freshness_limit_is_stale(tmp_path,limit):
    from knowledge_change_detector import now
    assert KnowledgeChangeDetector(tmp_path/'state.json').stale(now(),limit)
