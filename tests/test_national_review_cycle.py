import json
from pathlib import Path
from collections import Counter
from copy import deepcopy

import pytest
from continuous_learning_worker import run_once
from national_review_cycle import INPUT, LEGACY_INPUT, MAX_INPUT_BYTES, plan_cycle

ROOT = Path(__file__).resolve().parents[1]

@pytest.fixture
def bundle():
    return json.loads((ROOT / 'qa/fixtures/national-review-legacy-test-only.json').read_text())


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
    from qa.national_batch_plan import build
    p = tmp_path / LEGACY_INPUT
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(bundle, ensure_ascii=False))
    before = p.read_bytes()
    lane = plan_cycle(tmp_path)
    assert lane['state'] == 'LEGACY_INPUT_QUARANTINED' and 'plan' not in lane
    # Historical data remains available only to explicit audit tooling.
    plan = build(bundle['handoff'], bundle['candidates'], bundle['preflight'])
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
    write_bundle(tmp_path, bundle)
    rejected = plan_cycle(tmp_path)
    assert rejected['state'] == 'INPUT_OR_PLANNER_ERROR' and 'plan' not in rejected


def test_regular_learning_is_not_replaced_or_displaced(tmp_path, bundle, model_research_stop):
    a=tmp_path/'baseline'; b=tmp_path/'sidecar'; write_bundle(b,bundle)
    plain=run_once(records(), sandbox_root=a, task_cap=1)
    extra=run_once(records(), sandbox_root=b, task_cap=1, include_national_review=True)
    assert plain['task_count']==extra['task_count']==1
    assert plain['tasks'][0]['task_key']==extra['tasks'][0]['task_key']
    assert extra['tasks'][0]['domain']=='WEATHER'
    assert 'national_review' not in plain and extra['national_review']['state']=='INPUT_OR_PLANNER_ERROR'
    rel=Path('data/acquisition/continuous_learning_candidates.json')
    assert [t['task_key'] for t in json.loads((a/rel).read_text())['items']]==[t['task_key'] for t in json.loads((b/rel).read_text())['items']]
    assert 'national_review' not in json.loads((b/rel).read_text())
    state=json.loads((b/'data/acquisition/continuous_learning_state.json').read_text())
    assert state['national_review']==extra['national_review']


@pytest.mark.parametrize('kind',['missing','bad_json','wrong_scope','approval','oversized','bad_envelope'])
def test_optional_lane_failure_does_not_stop_learning(tmp_path,bundle,kind,model_research_stop):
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


def test_default_path_does_not_parse_review_input(tmp_path,bundle,model_research_stop):
    p=write_bundle(tmp_path,bundle);p.write_text('{bad')
    result=run_once(records(),sandbox_root=tmp_path,task_cap=1)
    assert result['task_count']==1 and 'national_review' not in result


def test_scheduled_main_routes_to_optional_lane(tmp_path, bundle, monkeypatch, model_research_stop):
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
    assert result['national_review']['state']=='INPUT_OR_PLANNER_ERROR'
    assert 'plan' not in result['national_review']
    assert result['tasks'][0]['domain']=='WEATHER'
    assert result['festival_discovery_watch']['live_search_executed'] is False


@pytest.mark.parametrize('large_report', [False, True])
def test_current_input_producer_and_scheduler_agree(tmp_path, large_report):
    from qa.national_research_scope import build_scope, rotation_sample
    from qa.knowledge_coverage_diagnostic import capability_profile
    from qa.national_gap_handoff import build_handoff
    from province_data import PROVINCE_CATALOG_CURRENT, PROVINCES_CURRENT
    from knowledge_recognition import taxonomy, deep_facets
    from qa.knowledge_coverage_diagnostic import FACETS
    from selfqa_feedback_loop import offline
    from national_review_cycle import prepare_current_input
    target = "a"*40
    with offline():
        scope = build_scope(PROVINCE_CATALOG_CURRENT, taxonomy(), deep_facets(), target=target)
        rows = [{**r, "province":r["subject"], "query":r["question"],
                 "identity_match":True, "intent_match":True, "answer_contract_pass":False,
                 "exact_scope_traceable":False, "editorial_flags":[],
                 "failures":["knowledge_gap_declared"], "independent_truth_verified":False}
                for r in rotation_sample(scope, 0)]
        fixed = [{'province_code':str(p['code']), 'province':p['name'], 'domain':domain,
                  'query':template.format(name=p['name']), 'contract_pass':True, 'failures':[]}
                 for p in PROVINCES_CURRENT for domain, template in FACETS.items()]
        doc = {'target_sha':target, 'publication_authorized':False, 'rows':fixed,
               'rotating_assessment_rows':rows,
               'primary_capability_profile':capability_profile(rows,10404,0)}
        if large_report:
            # Exercise the former 2 MiB bottleneck with a full-size report,
            # preserving all rows and the report digest in the handoff.
            for row in fixed:
                row['answer'] = 'x' * 20000
        handoff = build_handoff(doc)
        payload = prepare_current_input(doc, handoff, target=target)
        if large_report:
            assert len(payload) > 2 * 1024 * 1024
        path = tmp_path / INPUT
        path.parent.mkdir(parents=True)
        path.write_bytes(payload)
        receipt = plan_cycle(tmp_path)
        assert receipt['state'] == 'WAIT_APPROVED_EXECUTOR'
        assert receipt['plan']['task_count'] == handoff['task_count']
        assert not receipt['execution_authorized'] and not receipt['publication_authorized']
        with pytest.raises(ValueError):
            prepare_current_input(doc, handoff, target="b"*40)
        tampered = json.loads(payload)
        tampered['report']['target_sha'] = 'b'*40
        path.write_text(json.dumps(tampered, ensure_ascii=False))
        rejected = plan_cycle(tmp_path)
        assert rejected['state'] == 'INPUT_OR_PLANNER_ERROR'
        assert 'plan' not in rejected and rejected['execution_authorized'] is False


def test_same_host_learning_scheduler_busy_or_stopped_preserves_queue(tmp_path,model_research_stop):
    from research_task_admission import local_execution_guard
    from continuous_learning_worker import run_once
    first=run_once(records(),sandbox_root=tmp_path,task_cap=1)
    assert first["ok"]
    queue=tmp_path/"data/acquisition/continuous_learning_candidates.json"
    state=tmp_path/"data/acquisition/continuous_learning_state.json"
    before=(queue.read_bytes(),state.read_bytes())
    with local_execution_guard(tmp_path,"scheduler:continuous-learning") as acquired:
        assert acquired
        held=run_once(records(),sandbox_root=tmp_path,task_cap=1)
        assert held["state"]=="HOLD_SCHEDULER_BUSY" and not held["ok"]
    model_research_stop["HDVIA_AUTOMATION_STOP"] = "1"
    stopped=run_once(records(),sandbox_root=tmp_path,task_cap=1)
    assert stopped["state"]=="HOLD_AUTOMATION_STOPPED" and not stopped["ok"]
    assert (queue.read_bytes(),state.read_bytes())==before
    model_research_stop["HDVIA_AUTOMATION_STOP"] = "0"
    assert run_once(records(),sandbox_root=tmp_path,task_cap=1)["ok"]


def test_scheduled_stop_or_busy_does_not_write_festival_watch(tmp_path,monkeypatch,model_research_stop):
    import continuous_learning_worker as worker
    import festival_discovery_watch as festival
    from research_task_admission import local_execution_guard
    from unittest.mock import Mock
    monkeypatch.setattr(worker,"BASE",tmp_path)
    monkeypatch.setattr(festival,"WATCH_STATE",tmp_path/"watch.json")
    planner=Mock(return_value={"tasks":[],"coverage_units":0})
    monkeypatch.setattr(festival,"plan_watch",planner)
    model_research_stop["HDVIA_AUTOMATION_STOP"] = "1"
    assert worker.main()["state"]=="HOLD_AUTOMATION_STOPPED"
    model_research_stop["HDVIA_AUTOMATION_STOP"] = "0"
    with local_execution_guard(tmp_path,"scheduler:learning-entry") as acquired:
        assert acquired
        assert worker.main()["state"]=="HOLD_SCHEDULER_BUSY"
    monkeypatch.setattr(worker,"run_once",lambda *a,**k:{"ok":False,"state":"HOLD_SCHEDULER_BUSY"})
    assert worker.main()["state"]=="HOLD_SCHEDULER_BUSY"
    planner.assert_not_called()
    assert not (tmp_path/"watch.json").exists()
