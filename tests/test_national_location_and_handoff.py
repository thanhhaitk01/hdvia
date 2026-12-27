from copy import deepcopy
import pytest
from province_data import PROVINCES_CURRENT, province_location_reference
from knowledge_recognition import recognize
from conversation_engine import ConversationIntelligenceEngine
from knowledge_cognition import plan_query, synthesize
from selfqa_feedback_loop import offline
from qa.knowledge_coverage_diagnostic import FACETS
from qa.national_gap_handoff import build_handoff

@pytest.mark.parametrize('province', PROVINCES_CURRENT, ids=lambda p:p['code'])
def test_location_is_reference_only(province):
    q=province['name']+' nằm ở đâu?'
    with offline():
        r=ConversationIntelligenceEngine().answer(q,allow_inline_research=False)
    assert r['data_status']=='REFERENCE'
    assert r['places'][0]['entity_id']=='adm:'+str(province['code'])
    assert province['region'] in r['answer'] and 'POI' not in r['answer']
    assert not r['knowledge_evidence'] and not r['answer_scope_gaps']

@pytest.mark.parametrize('q',['Tỉnh Cao Bằng có POI lân cận nào?', 'Tỉnh Cao Bằng nằm ở đâu và có ranh giới thế nào?', 'Tỉnh Cao Bằng ở đâu năm 2020?', 'Hà Giang nằm ở đâu?', 'Tỉnh Cao Bằng và Tỉnh Lạng Sơn nằm ở đâu?'])
def test_location_shortcut_rejects_extra_scope(q):
    assert province_location_reference(q,recognize(q)) is None

def test_food_enumeration_and_serving_remain_separate(monkeypatch):
    q='Đặc sản tiêu biểu và cách thưởng thức các món đặc trưng ở Tỉnh Cao Bằng là gì?'
    p=plan_query(q,recognize(q),'FOOD')
    assert set(p['topics'])=={'topic:26','topic:26/serving'}
    monkeypatch.setattr('knowledge_cognition._typed_index',lambda:(set(),{}))
    r=synthesize(p)
    assert not r['cognition']['complete'] and r['data_status']=='UNKNOWN'

def report():
    rows=[]
    for p in PROVINCES_CURRENT:
        for domain,t in FACETS.items():
            ok=domain=='GEOGRAPHY'
            rows.append({'province_code':str(p['code']),'province':p['name'],'domain':domain,'query':t.format(name=p['name']),'contract_pass':ok,'failures':[] if ok else ['knowledge_gap_declared']})
    return {'publication_authorized':False,'rows':rows}

def test_handoff_is_complete_and_held():
    with offline():
        a=build_handoff(report()); b=build_handoff(report())
    assert a['questions_unresolved']==102 and a['task_count']==204 and a['province_count']==34
    assert {p['task_id'] for p in a['plans']}=={p['task_id'] for p in b['plans']}
    assert all(p['execution_authorized'] is False and p['publication_authorized'] is False and p['source_read_authorized'] is False and p['entity_id'].startswith('adm:') for p in a['plans'])

@pytest.mark.parametrize('kind',['duplicate','missing','wrong_name','approved','wrong_score'])
def test_handoff_rejects_tampered_scope(kind):
    r=report()
    if kind=='duplicate':r['rows'].append(deepcopy(r['rows'][0]))
    elif kind=='missing':r['rows'].pop()
    elif kind=='wrong_name':r['rows'][0]['province']='Khác'
    elif kind=='approved':r['publication_authorized']=True
    else:r['rows'][0]['failures']=['knowledge_gap_declared']
    with pytest.raises(ValueError):build_handoff(r)

def test_national_handoff_reuses_exact_missing_scope_not_alias():
    import hashlib
    import json
    r = report()
    row = next(x for x in r['rows'] if x['domain'] == 'FOOD')
    eid = 'adm:' + row['province_code']
    row['quality_feedback'] = {'publication_authorized': False,
        'missing_scopes': [{'entity_id': eid, 'topic_id': 'topic:26/serving',
                            'state': 'MISSING'}]}
    with offline():
        a = build_handoff(r)
    selected = [p for p in a['plans'] if p['entity_id'] == eid and p['domain'] == 'FOOD']
    assert a['task_count'] == 203 and len(selected) == 1
    p = selected[0]
    assert p['required_claim_scopes'] == [{'entity_id': eid, 'topic_id': 'topic:26/serving'}]
    canonical = json.dumps([eid, 'topic:26/serving'], ensure_ascii=False, separators=(',', ':'))
    assert p['national_scope_id'] == 'national:' + hashlib.sha256(canonical.encode()).hexdigest()[:24]
    assert not p['source_read_authorized'] and not p['execution_authorized'] and not p['publication_authorized']
    row['quality_feedback']['missing_scopes'][0]['entity_id'] = 'dst:other'
    with offline():
        b = build_handoff(r)
    assert b['task_count'] == 204
    assert all(p['entity_id'].startswith('adm:') for p in b['plans'])


def test_rotating_profile_samples_every_province_without_claiming_full_coverage():
    from qa.national_research_scope import build_scope
    from province_data import PROVINCE_CATALOG_CURRENT
    from knowledge_recognition import taxonomy, deep_facets
    from qa.knowledge_coverage_diagnostic import rotation_sample, capability_profile
    with offline():
        scope = build_scope(PROVINCE_CATALOG_CURRENT, taxonomy(), deep_facets(), target="a"*40)
        first = rotation_sample(scope, 0)
        second = rotation_sample(scope, 1)
    assert len(first) == len(second) == 34
    assert len({r["province_code"] for r in first}) == 34
    assert not {r["scope_id"] for r in first} & {r["scope_id"] for r in second}
    assert rotation_sample(scope, 0) == first
    # Verify uniform facet spacing across the taxonomy, even on wraparound.
    topics = sorted({r["topic_id"] for r in scope["rows"]})
    index = {topic: i for i, topic in enumerate(topics)}
    for cycle in (0, 1, 305, 802):
        selected = rotation_sample(scope, cycle)
        positions = sorted(index[r["topic_id"]] for r in selected)
        assert len(set(positions)) == 34
        assert all((positions[(i+1)%34] - positions[i]) % 306 == 9
                   for i in range(34))
    assert rotation_sample(scope, 306) == first
    rows = [{**r, "identity_match": True, "intent_match": True,
             "answer_contract_pass": True, "exact_scope_traceable": False,
             "editorial_flags": []} for r in first]
    p = capability_profile(rows, scope["scope_cells"], 0)
    assert p["scope_coverage"]["inventory_cells"] == 10404
    assert p["scope_coverage"]["sampled_cells"] == 34
    assert p["answer_contract"]["observed_pass"] == 34
    assert p["exact_scope_traceability"]["observed_pass"] == 0
    assert p["overall_intelligence_score"] is None
    assert p["release_authorized"] is False and p["publication_authorized"] is False
    assert "LIVE_FRESHNESS_AND_ROUTING" in p["unassessed"]


def test_rotating_case_does_not_treat_wrong_facet_or_entity_as_evidence(monkeypatch):
    from qa.knowledge_coverage_diagnostic import assess_rotation_case
    row = {"scope_id":"national:fixture","province_code":"04","subject":"Tỉnh Cao Bằng",
           "entity_id":"adm:04","topic_id":"topic:18","domain":"CULTURE","question":"Fixture"}
    result = {"places":[{"entity_id":"adm:04"}],"data_status":"VERIFIED"}
    grade = {"ok":True,"answer":"Fixture","failures":[],
             "quality_feedback":{"editorial":{"flags":[]}}}
    trace = {"status":"TRACEABLE_SCOPE","matrix":[
        {"entity_id":"adm:04","topic_id":"topic:25","state":"TRACEABLE"}]}
    monkeypatch.setattr("cognitive_evidence_bridge.typed_review",lambda result:trace)
    assert not assess_rotation_case(row,result,grade)["exact_scope_traceable"]
    trace["matrix"][0]["topic_id"]="topic:18"
    assert assess_rotation_case(row,result,grade)["exact_scope_traceable"]
    result["places"][0]["entity_id"]="adm:08"
    assert not assess_rotation_case(row,result,grade)["exact_scope_traceable"]


def test_rotating_handoff_uses_exact_scope_and_holds_unsafe_lanes(monkeypatch):
    from qa.national_research_scope import build_scope
    from province_data import PROVINCE_CATALOG_CURRENT
    from knowledge_recognition import taxonomy, deep_facets
    from qa.knowledge_coverage_diagnostic import rotation_sample, capability_profile
    from qa.national_gap_handoff import rotating_review_requests
    with offline():
        scope = build_scope(PROVINCE_CATALOG_CURRENT, taxonomy(), deep_facets(), target="a"*40)
        sample = rotation_sample(scope, 0)
    rows = [{**r, "province":r["subject"], "query":r["question"],
             "identity_match":True, "intent_match":True, "answer_contract_pass":False,
             "exact_scope_traceable":False, "editorial_flags":[],
             "failures":["knowledge_gap_declared"], "independent_truth_verified":False}
            for r in sample]
    rows[0]["identity_match"] = False
    monkeypatch.setattr("self_qa_loop.evidence_layer", lambda q,d:"STABLE_KNOWLEDGE")
    r = report()
    r.update(target_sha="a"*40, rotating_assessment_rows=rows,
             primary_capability_profile=capability_profile(rows,10404,0))
    requests, lanes = rotating_review_requests(r)
    assert len(requests) == 33 and len(lanes) == 34
    assert lanes[0]["state"] == "HOLD_IDENTITY_OR_ROUTING_REVIEW"
    assert all(not x["execution_authorized"] and not x["source_read_authorized"]
               and x["question_id"] == x["national_scope_id"] for x in requests)
    with offline():
        result = build_handoff(r)
    assert result["primary_assessment"] == "ROTATING_NATIONAL_CAPABILITIES"
    assert result["rotating_stable_review_count"] == 33
    assert len({p["national_scope_id"] for p in result["plans"]}) == result["task_count"]
    from qa.national_gap_handoff import capability_release_evidence
    receipt = capability_release_evidence(r, result, "a"*40)
    assert receipt["profile"] == r["primary_capability_profile"]
    assert receipt["review_lane_counts"] == {
        "HOLD_IDENTITY_OR_ROUTING_REVIEW": 1, "STABLE_RESEARCH_REVIEW": 33}
    assert receipt["held_research_plans"] == result["task_count"]
    assert not receipt["release_authorized"]
    assert not receipt["replacement_release_criteria_approved"]
    with pytest.raises(ValueError, match="target mismatch"):
        capability_release_evidence(r, result, "b"*40)
    with pytest.raises(ValueError, match="handoff mismatch"):
        capability_release_evidence(r, {**result, "report_sha256": "0"*64}, "a"*40)
    rows[1]["topic_id"] = "topic:99"
    with pytest.raises(ValueError, match="scope mismatch"):
        rotating_review_requests(r)


@pytest.mark.usefixtures("model_research_stop")
def test_national_scheduler_rehearsal_preserves_held_task_on_restart():
    from qa.national_gap_handoff import rehearse_scheduler_handoff
    from research_brain import ResearchBrain
    import hashlib, json
    eid, topic = "adm:04", "topic:25"
    sid = "national:" + hashlib.sha256(json.dumps([eid,topic],
        ensure_ascii=False,separators=(",",":")).encode()).hexdigest()[:24]
    q = {"question_id":sid, "entity_id":eid, "entity":"Tỉnh Cao Bằng",
         "national_scope_id":sid, "domain":"CULTURE", "topic_id":topic,
         "question":"Nghề truyền thống Tỉnh Cao Bằng là gì?",
         "required_claim_scopes":[{"entity_id":eid,"topic_id":topic}],
         "review_only":True, "execution_authorized":False,
         "source_read_authorized":False, "publication_authorized":False,
         "publication_policy":"REVIEW_REQUIRED","curator_approved_for_publication":False}
    with offline():
        plan, = ResearchBrain().plan([q], max_tasks=1)
    plan.update(national_scope_id=sid, review_only=True, execution_authorized=False,
                source_read_authorized=False, publication_authorized=False)
    handoff = {"primary_assessment":"ROTATING_NATIONAL_CAPABILITIES",
               "publication_authorized":False,"external_calls":0,
               "rotating_review_lanes":[{"scope_id":sid,"state":"STABLE_RESEARCH_REVIEW"}],
               "rotating_stable_review_count":1,"plans":[plan]}
    receipt = rehearse_scheduler_handoff(handoff)
    assert receipt["staged"] == receipt["reloaded"] == receipt["review_consumer_received"] == 1
    assert receipt["external_calls"] == 0 and not receipt["publication_authorized"]
    plan["source_read_authorized"] = True
    with pytest.raises(ValueError, match="scheduler intake"):
        rehearse_scheduler_handoff(handoff)


def test_rotating_hold_cannot_be_reintroduced_by_fixed_diagnostic():
    from qa.national_research_scope import build_scope
    from province_data import PROVINCE_CATALOG_CURRENT
    from knowledge_recognition import taxonomy, deep_facets
    from qa.knowledge_coverage_diagnostic import rotation_sample, capability_profile
    from qa.national_gap_handoff import TOPICS, capability_release_evidence
    with offline():
        scope = build_scope(PROVINCE_CATALOG_CURRENT, taxonomy(), deep_facets(), target="a"*40)
        fixed = build_handoff(report())
        fixed_ids = {p["national_scope_id"] for p in fixed["plans"]}
        # Choose a real overlap in the canonical inventory.
        for cycle in range(306):
            sample = rotation_sample(scope, cycle)
            overlap = next((r for r in sample if r["scope_id"] in fixed_ids), None)
            if overlap:
                break
        assert overlap
        held = overlap["scope_id"]
        rows = [{**r, "province":r["subject"], "query":r["question"],
                 "identity_match":r["scope_id"] != held, "intent_match":True,
                 "answer_contract_pass":False, "exact_scope_traceable":False,
                 "editorial_flags":[], "failures":["knowledge_gap_declared"],
                 "independent_truth_verified":False} for r in sample]
        doc = report()
        doc.update(target_sha="a"*40, rotating_assessment_rows=rows,
                   primary_capability_profile=capability_profile(rows,10404,cycle))
        handoff = build_handoff(doc)
        assert held not in {p["national_scope_id"] for p in handoff["plans"]}
        assert any(r["scope_id"] == held and r["state"] == "HOLD_IDENTITY_OR_ROUTING_REVIEW"
                   for r in handoff["rotating_review_lanes"])
        capability_release_evidence(doc, handoff, "a"*40)
        from qa.national_batch_plan import build
        batch = build(handoff, report=doc)
        assert batch["task_count"] == handoff["task_count"]
        assert batch["external_calls"] == 0 and not batch["execution_authorized"]
        assert not batch["publication_authorized"]
        grouped = [t for packet in batch["packets"] for group in packet for t in group["tasks"]]
        assert len(grouped) == len(handoff["plans"])
        assert {t["task_id"] for t in grouped} == {p["task_id"] for p in handoff["plans"]}
        with pytest.raises(ValueError, match="rotating report required"):
            build(handoff)
        bad_report = deepcopy(doc)
        bad_report["target_sha"] = "b"*40
        with pytest.raises(ValueError, match="handoff mismatch"):
            build(handoff, report=bad_report)
        # A stale producer cannot reintroduce a conflicting plan or silently
        # change its question, even if it keeps all publication grants false.
        old = next(p for p in fixed["plans"] if p["national_scope_id"] == held)
        bad = {**handoff, "plans":[*handoff["plans"],old],
               "task_count":handoff["task_count"]+1}
        with pytest.raises(ValueError, match="plan mismatch"):
            capability_release_evidence(doc, bad, "a"*40)
        with pytest.raises(ValueError):
            build(bad, report=doc)
        bad = deepcopy(handoff)
        bad["plans"][0]["question"] = "Sai phạm vi"
        with pytest.raises(ValueError, match="plan mismatch"):
            capability_release_evidence(doc, bad, "a"*40)


def test_national_review_cycle_accepts_exact_rotating_report(tmp_path):
    import json
    from national_review_cycle import INPUT, plan_cycle
    from qa.national_research_scope import build_scope, rotation_sample
    from qa.knowledge_coverage_diagnostic import capability_profile
    from province_data import PROVINCE_CATALOG_CURRENT
    from knowledge_recognition import taxonomy, deep_facets
    with offline():
        scope = build_scope(PROVINCE_CATALOG_CURRENT, taxonomy(), deep_facets(), target="a"*40)
        rows = [{**r, "province":r["subject"], "query":r["question"],
                 "identity_match":True, "intent_match":True, "answer_contract_pass":False,
                 "exact_scope_traceable":False, "editorial_flags":[],
                 "failures":["knowledge_gap_declared"], "independent_truth_verified":False}
                for r in rotation_sample(scope, 0)]
        doc = report()
        doc.update(target_sha="a"*40, rotating_assessment_rows=rows,
                   primary_capability_profile=capability_profile(rows,10404,0))
        handoff = build_handoff(doc)
        path = tmp_path / INPUT
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps({"handoff":handoff,"candidates":None,"preflight":None,
                                    "report":doc},ensure_ascii=False))
        receipt = plan_cycle(tmp_path)
        assert receipt["state"] == "WAIT_APPROVED_EXECUTOR"
        assert receipt["plan"]["task_count"] == handoff["task_count"]
        assert receipt["external_calls"] == 0 and not receipt["execution_authorized"]
        assert not receipt["source_read_authorized"] and not receipt["publication_authorized"]
