import json
from pathlib import Path
from collections import Counter
from copy import deepcopy

import pytest
from continuous_learning_worker import run_once
from national_review_cycle import INPUT, MAX_INPUT_BYTES, plan_cycle

ROOT = Path(__file__).resolve().parents[1]

@pytest.fixture
def bundle():
    return json.loads((ROOT / INPUT).read_text())


def write_bundle(root, bundle):
    p = root / INPUT
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(bundle, ensure_ascii=False))
    return p


def records():
    return [dict(entity='Đà Nẵng', entity_id='qa:weather', domain='WEATHER',
                 question='Đà Nẵng hôm nay có mưa không?', risk=.9, user_demand=.9),
            dict(entity='Huế', entity_id='qa:history', domain='HISTORY',
                 question='Lịch sử địa phương?', risk=.1, user_demand=.2)]


def test_real_held_input(bundle, tmp_path):
    p = write_bundle(tmp_path, bundle); before = p.read_bytes()
    lane = plan_cycle(tmp_path); plan = lane['plan']
    assert lane['state'] == 'WAIT_APPROVED_EXECUTOR'
    assert plan['task_count'] == 198 and plan['awaiting_curator_count'] == 4
    assert plan['unresearched_task_count'] == 194 and plan['search_group_count'] == 97
    assert plan['packet_count'] == 9
    waiting = [t['task_id'] for packet in plan['packets'] for group in packet for t in group['tasks']]
    reviewed = {r['task_id'] for group in plan['source_review_groups'] for r in group['claims']}
    assert not set(waiting) & reviewed
    assert Counter(waiting + list(reviewed)) == Counter(t['task_id'] for t in bundle['handoff']['plans'])
    assert not lane['publication_authorized'] and not lane['execution_authorized'] and not lane['source_read_authorized']
    assert lane['external_calls'] == 0 and p.read_bytes() == before
    assert lane == plan_cycle(tmp_path)


def test_regular_learning_is_not_replaced_or_displaced(tmp_path, bundle):
    a=tmp_path/'baseline'; b=tmp_path/'sidecar'; write_bundle(b,bundle)
    plain=run_once(records(), sandbox_root=a, task_cap=1)
    extra=run_once(records(), sandbox_root=b, task_cap=1, include_national_review=True)
    assert plain['task_count']==extra['task_count']==1
    assert plain['tasks'][0]['task_key']==extra['tasks'][0]['task_key']
    assert extra['tasks'][0]['domain']=='WEATHER'
    assert 'national_review' not in plain and extra['national_review']['state']=='WAIT_APPROVED_EXECUTOR'
    rel=Path('data/acquisition/continuous_learning_candidates.json')
    assert [t['task_key'] for t in json.loads((a/rel).read_text())['items']]==[t['task_key'] for t in json.loads((b/rel).read_text())['items']]
    assert 'national_review' not in json.loads((b/rel).read_text())
    state=json.loads((b/'data/acquisition/continuous_learning_state.json').read_text())
    assert state['national_review']==extra['national_review']


@pytest.mark.parametrize('kind',['missing','bad_json','wrong_scope','approval','oversized','bad_envelope'])
def test_optional_lane_failure_does_not_stop_learning(tmp_path,bundle,kind):
    if kind!='missing':
        if kind=='wrong_scope':bundle['handoff']['plans'][0]['entity_id']='adm:99'
        elif kind=='approval':bundle['handoff']['plans'][0]['execution_authorized']=True
        elif kind=='bad_envelope':bundle['extra']=True
        p=write_bundle(tmp_path,bundle)
        if kind=='bad_json':p.write_text('{')
        elif kind=='oversized':p.write_bytes(b' '* (MAX_INPUT_BYTES+1))
    result=run_once(records(), sandbox_root=tmp_path, task_cap=1, include_national_review=True)
    assert result['ok'] and result['task_count']==1 and result['tasks'][0]['domain']=='WEATHER'
    lane=result['national_review'];assert lane['state']==('NO_INPUT' if kind=='missing' else 'INPUT_OR_PLANNER_ERROR')
    assert 'plan' not in lane and not lane['publication_authorized'] and not lane['execution_authorized']


def test_default_path_does_not_parse_review_input(tmp_path,bundle):
    p=write_bundle(tmp_path,bundle);p.write_text('{bad')
    result=run_once(records(),sandbox_root=tmp_path,task_cap=1)
    assert result['task_count']==1 and 'national_review' not in result


def test_scheduled_main_routes_to_optional_lane(tmp_path, bundle, monkeypatch):
    import continuous_learning_worker as worker
    import festival_discovery_watch as festival
    write_bundle(tmp_path,bundle)
    monkeypatch.setattr(worker, 'BASE', tmp_path)
    monkeypatch.setattr(festival, 'WATCH_STATE', tmp_path/'watch.json')
    monkeypatch.setattr(festival, 'plan_watch', lambda *_: {'tasks':[], 'coverage_units':0})
    original=worker.run_once
    def isolated_call(observations, **kwargs):
        assert kwargs == {'include_national_review':True}
        return original(records(), sandbox_root=tmp_path, task_cap=1, **kwargs)
    monkeypatch.setattr(worker, 'run_once', isolated_call)
    result=worker.main()
    assert result['national_review']['plan']['task_count']==198
    assert result['tasks'][0]['domain']=='WEATHER'
    assert result['festival_discovery_watch']['live_search_executed'] is False
