"""Adaptive QA layer over independent question expectations and real answers.

The fixed 300 questions are scored under the current policy. These
diagnostics never change its pass count or publish a fact. The national
challenge rotates exact facets, independently of the answer's predicted intent.
"""
from collections import Counter
from qa.score_policy import RUBRIC_VERSION, meets_content
from knowledge_integrity import record_bytes,content_digest

POLICY="ADAPTIVE_QA_EVIDENCE_AND_SCOPE_V1"
FACETS={
    "topic:18/customs":("CULTURE","Phong tục tập quán nào tiêu biểu ở {name}?","Hãy nêu một ví dụ cụ thể về phong tục của cộng đồng tại {name}."),
    "topic:20":("RELIGION","Tín ngưỡng nào được ghi nhận tại {name}?","Hãy giới thiệu một tín ngưỡng hoặc truyền thống thờ tự tiêu biểu ở {name}."),
    "topic:25":("ECONOMY","Làng nghề nào tiêu biểu ở {name}?","Hãy nêu một nghề thủ công truyền thống được ghi nhận tại {name}."),
}
CHALLENGE_PROVINCES=6

def _digest(value):
    return content_digest(record_bytes(value))

def audit_baseline(report,actual,*,target):
    if report.get("target_sha")!=target or actual.get("target_sha")!=target:
        raise ValueError("Adaptive QA checkout mismatch")
    if report.get("review_version") != RUBRIC_VERSION:
        raise ValueError("Unrecognized scoring version")
    checks=report.get("quality_checks")
    answers=actual.get("answers")
    failures=report.get("failures")
    if (not isinstance(checks,list) or not isinstance(answers,list) or not isinstance(failures,list)
            or len(checks)!=300 or len(answers)!=300 or actual.get("count")!=300
            or report.get("questions_evaluated")!=300 or type(report.get("passed")) is not int):
        raise ValueError("Incomplete comparison baseline")
    def key(r,domain):
        return (r.get("entity_name"),r.get(domain),r.get("query"))
    by_key={key(r,"expected_domain"):r for r in failures}
    if len(by_key)!=len(failures):
        raise ValueError("Duplicate baseline failure")
    rows=[]
    inventory=[]
    route_states=Counter()
    typed_fallback_cases=[]
    seen=set()
    for check,answer in zip(checks,answers):
        identity=key(check,"domain")
        if (identity in seen or any(not isinstance(x,str) or not x for x in identity)
                or identity[2]!=answer.get("question") or type(check.get("ok")) is not bool):
            raise ValueError("Baseline case/answer identity mismatch")
        seen.add(identity)
        cid=_digest({"subject":identity[0],"domain":identity[1],"question":identity[2]})
        inventory.append({"case_id":cid,"subject":identity[0],"domain":identity[1],"question":identity[2]})
        failed=by_key.get(identity)
        if check["ok"] == (failed is not None):
            raise ValueError("Baseline outcome mismatch")
        codes=list(failed.get("failures",[])) if failed else []
        if failed and not codes:
            raise ValueError("Missing failure reason")
        from self_qa_loop import evidence_layer
        layer=evidence_layer(identity[2],identity[1])
        state=check.get("state")
        if not check["ok"]:
            if layer=="DYNAMIC_OR_OPERATIONAL":
                lane="LIVE_FRESHNESS_PROVIDER_AND_SCOPE_REVIEW"
            elif layer=="MEDIA_REVIEW":
                lane="MEDIA_IDENTITY_RIGHTS_REVIEW"
            elif "knowledge_gap_declared" in codes or check.get("missing_scopes") or check.get("evidence_issue"):
                lane="EXACT_KNOWLEDGE_EVIDENCE_REVIEW"
            elif any(c.startswith("intent:") for c in codes):
                lane="INDEPENDENT_INTENT_REVIEW"
            else:
                lane="ANSWER_OR_EDITORIAL_REVIEW"
        elif state=="TRACEABLE_ANSWER_PASSED" and layer=="STABLE_KNOWLEDGE":
            lane="TRACEABLE_CONTRACT_PASS_REVIEW_REQUIRED"
        else:
            lane="CONTRACT_PASS_NOT_INDEPENDENT_FACT_VALIDATION"
        diagnostic=answer.get("cognition_route_diagnostics")
        route_state=diagnostic.get("state") if isinstance(diagnostic,dict) else None
        if route_state not in {"TYPED_READ_FAILED_LEGACY_FALLBACK","LEGACY_OR_SPECIALIST_RESPONSE"}:
            route_state="NOT_INSTRUMENTED_OR_OTHER_PATH"
        route_states[route_state]+=1
        if route_state=="TYPED_READ_FAILED_LEGACY_FALLBACK":
            typed_fallback_cases.append({"case_id":cid,"subject":identity[0],"domain":identity[1],
                                         "question":identity[2],"contract_pass":check["ok"]})
        from self_qa_loop import answer_repair_routes
        repairs=answer_repair_routes(answer,codes,layer,check.get("missing_scopes") or [])
        rows.append({"case_id":cid,"subject":identity[0],"expected_domain":identity[1],
            "repair_routes":repairs,
            "cognition_route_state":route_state,
            "actual_intent":answer.get("intent"),"layer":layer,"contract_pass":check["ok"],
            "actual_status":answer.get("data_status"),"answer_sha256":_digest({"answer":answer.get("answer")}),
            "lane":lane,"failure_codes":codes,"missing_scopes":check.get("missing_scopes") or [],
            "quality_gap_closed":False,"publication_authorized":False})
    passed=sum(r["contract_pass"] for r in rows)
    if passed!=report["passed"] or len(failures)!=300-passed or report.get("failed")!=len(failures) or not set(by_key)<=seen:
        raise ValueError("Baseline count mismatch")
    return {"policy":POLICY,"target_sha":target,"baseline_question_sha256":_digest({"cases":inventory}),
            "baseline_passed":passed,"baseline_evaluated":300,
            "integration_threshold_met":meets_content(passed, len(rows)),
            "owner_300_case_target_met":passed==300,
            "formal_acceptance":False,"lanes":dict(Counter(r["lane"] for r in rows)),
            "cognition_route_states":dict(route_states),
            "repair_route_counts":dict(Counter(route for row in rows for route in row["repair_routes"])),
            "typed_read_failure_count":len(typed_fallback_cases),
            "typed_read_failure_cases":typed_fallback_cases,
            "typed_read_health_verified":False,
            "rows":rows,"score_delta":0,"external_calls":0,"publication_authorized":False}

def select_challenges(national,provinces,run_number):
    if type(run_number) is not int or run_number<1:
        raise ValueError("Invalid challenge rotation")
    names={"adm:"+str(p["code"]):p["name"] for p in provinces}
    coverage={r["entity_id"]:r for r in national["rows"]}
    if len(names)!=34 or len(national["rows"])!=34 or set(names)!=set(coverage):
        raise ValueError("National challenge identity inventory mismatch")
    ids=sorted(names)
    # Absolute position determines each province's visit ordinal. Using
    # run_number + local index could repeat the same facet on every return.
    # Rotate every missing facet before revisiting it for a stable inventory.
    start=(run_number-1)*CHALLENGE_PROVINCES
    out=[]
    for index in range(CHALLENGE_PROVINCES):
        visit,position=divmod(start+index,len(ids))
        eid=ids[position]
        missing=set(coverage[eid].get("missing_requested_topics") or [])
        options=[t for t in FACETS if t in missing] or list(FACETS)
        topic=options[(visit+position)%len(options)]
        domain,*templates=FACETS[topic]
        for variant,template in enumerate(templates):
            q=template.format(name=names[eid])
            out.append({"case_id":_digest({"entity_id":eid,"topic":topic,"variant":variant,"question":q}),
                        "entity_id":eid,"entity":names[eid],"topic_id":topic,"expected_domain":domain,
                        "variant":variant,"question":q,"visit_ordinal":visit,
                        "priority":"MISSING_SCOPE" if topic in missing else "REGRESSION"})
    return out

def run_challenges(national,provinces,run_number,engine):
    from cognitive_evidence_bridge import typed_review
    from self_qa_loop import evaluate_case
    from research_brain import ResearchBrain
    cases=select_challenges(national,provinces,run_number)
    rows=[]
    for case in cases:
        answer=engine.answer(case["question"],allow_inline_research=False)
        grade=evaluate_case(case["question"],case["expected_domain"],answer)
        review=typed_review(answer)
        exact=any(r.get("entity_id")==case["entity_id"] and r.get("topic_id")==case["topic_id"]
                  and r.get("state")=="TRACEABLE" for r in review.get("matrix",[]))
        revisions=sorted({(v["knowledge_id"],v["revision"]) for e in answer.get("knowledge_evidence",[])
            if isinstance(e,dict) and e.get("entity_id")==case["entity_id"] and e.get("claim_key")==case["topic_id"]
            and e.get("status")=="VERIFIED" for v in e.get("claim_revisions",[])
            if isinstance(v,dict) and isinstance(v.get("knowledge_id"),str) and type(v.get("revision")) is int})
        rows.append({**case,"actual_intent":answer.get("intent"),"actual_status":answer.get("data_status"),
            "answer_sha256":_digest({"answer":answer.get("answer")}),"contract_pass":grade["ok"],
            "failures":grade["failures"],"exact_traceable_scope":exact,
            "claim_revisions":[{"knowledge_id":k,"revision":v} for k,v in revisions],
            "scope_review":review["status"],"publication_authorized":False})
    pairs=[]
    requests=[]
    for a,b in zip(rows[::2],rows[1::2]):
        same=all(a[k]==b[k] for k in ("entity_id","topic_id","expected_domain"))
        if not same:
            raise ValueError("Challenge pair mismatch")
        both=all(r["exact_traceable_scope"] and r["claim_revisions"] for r in (a,b))
        shared={(r["knowledge_id"],r["revision"]) for r in a["claim_revisions"]}&{(r["knowledge_id"],r["revision"]) for r in b["claim_revisions"]}
        if both and shared and a["contract_pass"] and b["contract_pass"]:
            state="CONSISTENT_TRACEABLE_CONTRACT_REVIEW_REQUIRED"
        elif not both:
            state="EXACT_SCOPE_OR_EVIDENCE_REVIEW"
        else:
            state="PARAPHRASE_ROUTING_OR_DELIVERY_REVIEW"
        pair={"entity_id":a["entity_id"],"topic_id":a["topic_id"],"state":state,
              "case_ids":[a["case_id"],b["case_id"]],"quality_gap_closed":False}
        if state=="EXACT_SCOPE_OR_EVIDENCE_REVIEW":
            requests.append({"question_id":"adaptive-qa:"+a["case_id"],"entity_id":a["entity_id"],
                "entity":a["entity"],"question":a["question"],"domain":a["expected_domain"],"topic_id":a["topic_id"],
                "required_claim_scopes":[{"entity_id":a["entity_id"],"topic_id":a["topic_id"]}],
                "review_only":True,"execution_authorized":False,"source_read_authorized":False,
                "publication_policy":"REVIEW_REQUIRED","curator_approved_for_publication":False})
        pairs.append(pair)
    plans=ResearchBrain().plan(requests,max_tasks=max(1,len(requests)))
    if len(plans)!=len(requests):
        raise ValueError("Adaptive QA gap handoff incomplete")
    return {"policy":POLICY,"provinces":len(pairs),"cases":len(rows),"states":dict(Counter(r["state"] for r in pairs)),
            "pairs":pairs,"rows":rows,"research_plans":[{"task_id":p["task_id"],"question_id":p["question_id"],
            "entity_id":p["entity_id"],"topic_id":p["topic_id"],"required_claim_scopes":p["required_claim_scopes"],
            "reference_plan":p["alternative_reference_plan"],"review_only":True,"execution_authorized":False,
            "source_read_authorized":False,"publication_authorized":False} for p in plans],
            "score_delta":0,"quality_gaps_closed":0,"external_calls":0,"publication_authorized":False}
