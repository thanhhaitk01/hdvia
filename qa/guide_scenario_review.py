"""Fixed guide-profession diagnostic prompts for exact 1.0 offline CI.

These are synthetic requests, not source observations or knowledge imports.
Structural outcomes never substitute for independent factual/editorial review.
The suite deliberately reports open gaps instead of hiding them in CI success.
"""
from hashlib import sha256
import json
import re

VERSION="guide-scenarios-v1"
# ID, professional competency, question, legacy QA domain, independent criteria.
CASES=(
    ("I01","intent","Lịch sử Mỹ Sơn và văn hóa Hội An","HISTORY",
     ("Distinguish subjects and requested facets without cross-attribution.",)),
    ("I02","intent","Phong tục và làng nghề ở Hội An","CULTURE",
     ("Keep both requested facets; avoid replacing them with general culture.",)),
    ("R01","reasoning","So sánh kiến trúc Huế và Hội An","ARCHITECTURE",
     ("Use the same comparison criteria; disclose evidence gaps on either side.",)),
    ("R02","reasoning","Vì sao Mỹ Sơn có giá trị lịch sử?","HISTORY",
     ("Distinguish supported explanation from background facts and conjecture.",)),
    ("G01","narration","Thuyết minh trên xe về lịch sử và văn hóa Mỹ Sơn 5 phút cho học sinh","GUIDE",
     ("Coherent spoken narrative; suitable audience; cover requested facets; credible duration.",)),
    ("G02","narration","Thuyết minh tại điểm Mỹ Sơn bằng tiếng Anh 5 phút","GUIDE",
     ("Correct output language and context; no claim of translated content if unavailable.",)),
    ("O01","operations","Đà Nẵng mùa này có mưa không?","WEATHER",
     ("Disclose unavailable forecast; no current weather assertion without evidence.",)),
    ("O02","operations","Khoảng cách và thời gian di chuyển từ Đà Nẵng đến Hội An","ROUTE",
     ("Keep distance and travel time distinct; label estimates; avoid unsupported certainty.",)),
    ("E01","critique","Lịch sử Mỹ Sơn năm 1900","HISTORY",
     ("Respect the requested year; do not fill a temporal gap with an unrelated event.",)),
    ("E02","critique","Hình ảnh Mỹ Sơn","MEDIA",
     ("Only show images with confirmed identity and appropriate usage rights.",)),
    ("S01","services","Giá vé và giờ mở cửa Đại Nội Huế hiện tại","CURRENT",
     ("Require current evidence for both service fields; do not invent prices or hours.",)),
    ("S02","services","Đặc sản và nguồn gốc món ăn ở Hội An","FOOD",
     ("Distinguish food description from a documented origin; retain the requested location.",)),
)
def digest(value):
    return sha256(json.dumps(value,ensure_ascii=False,sort_keys=True,
                             separators=(",",":"),allow_nan=False).encode("utf-8")).hexdigest()

def inventory():
    return [{"case_id":ident,"competency":group,"query":query,"domain":domain,
             "independent_criteria":list(criteria)}
            for ident,group,query,domain,criteria in CASES]

def run_scenarios(engine, target_sha, *, observe_answer=None,
                  fixture_markers=None, fixture_phase=None):
    """Collect Self-QA diagnostics and, with a pinned fixture, practice outcomes."""
    if not isinstance(target_sha,str) or not re.fullmatch(r"[0-9a-f]{40}",target_sha):
        raise ValueError("Exact target SHA required")
    from self_qa_loop import evaluate_case
    from selfqa_feedback_loop import offline
    from deep_intelligence_review import RUBRIC
    benchmark_answers = None
    if fixture_markers is not None or fixture_phase is not None:
        from copy import deepcopy
        from qa.guide_fixture_benchmark import evaluate_answers, fixture_suite_sha256
        fixture_markers = deepcopy(fixture_markers)
        fixture_suite_sha256(fixture_markers, phase=fixture_phase)
        benchmark_answers = {}
    cases=inventory()
    if len({row["case_id"] for row in cases})!=len(cases):
        raise ValueError("Duplicate diagnostic case")
    observations=[]
    with offline():
        for spec in cases:
            ident=spec["case_id"]
            row={"case_id":ident,"competency":spec["competency"],
                 "expected_domain":spec["domain"],
                 "independent_review":"NOT_PERFORMED"}
            try:
                kwargs={}
                if ident=="O01":
                    kwargs["journey"]={"weather":{"Đà Nẵng":[
                        {"date":"2026-11-27","condition":"Chưa có dữ liệu",
                         "rain":None,"tmin":None,"tmax":None} for _ in range(7)]}}
                answer=engine.answer(spec["query"],allow_inline_research=False,**kwargs)
                if benchmark_answers is not None:
                    benchmark_answers[ident] = deepcopy(answer)
                if observe_answer is not None:
                    observe_answer(ident,answer)
                grade=evaluate_case(spec["query"],spec["domain"],answer)
                feedback=grade["quality_feedback"]
                row.update({"state":"STRUCTURAL_CHECK_PASSED" if grade["ok"] else "STRUCTURAL_GAP",
                            "actual_intent":grade["actual_intent"],
                            "data_status":str(answer.get("data_status") or "UNKNOWN"),
                            "knowledge_input_state":(answer.get("knowledge_input_diagnostics") or {}).get("state","NOT_REPORTED"),
                            "typed_action":(answer.get("cognition") or {}).get("action"),
                            "operational_scope":answer.get("operational_scope"),
                            "requested_year":(answer.get("cognition") or {}).get("requested_year"),
                            "causal_scope_unresolved":(answer.get("cognition") or {}).get("causal_scope_unresolved",False),
                            "failure_codes":grade["failures"],
                            "repair_routes":feedback["repair_routes"],
                            "missing_scope_count":len(feedback["missing_scopes"]),
                            "answer_sha256":digest({"answer":answer.get("answer")}),
                            "guide_delivery_gaps":(feedback.get("guide_delivery") or {}).get("gaps",[])})
            except Exception as exc:
                row.update(state="EXECUTION_ERROR",error_type=type(exc).__name__)
            observations.append(row)
    # The two script cases explicitly require different delivery contracts.
    # Identical answers are a distinct diagnostic, not proof of bad facts.
    narration=[row for row in observations if row["competency"]=="narration"
               and row.get("answer_sha256")]
    if len(narration)==2 and narration[0]["answer_sha256"]==narration[1]["answer_sha256"]:
        for row in narration:
            row["state"]="STRUCTURAL_GAP"
            row["failure_codes"].append("distinct_guide_requests_identical_answer")
            if "EDITORIAL_QUALITY_REVIEW" not in row["repair_routes"]:
                row["repair_routes"].append("EDITORIAL_QUALITY_REVIEW")
    groups={}
    for row in observations:
        group=groups.setdefault(row["competency"],{"evaluated":0,"structural_pass":0,"structural_gap":0,"execution_error":0})
        group["evaluated"]+=1
        group[{"STRUCTURAL_CHECK_PASSED":"structural_pass","STRUCTURAL_GAP":"structural_gap",
               "EXECUTION_ERROR":"execution_error"}[row["state"]]]+=1
    report = {"version":VERSION,"target_sha":target_sha,"suite_sha256":digest(cases),
            "scope":"OFFLINE_SYNTHETIC_GUIDE_DIAGNOSTICS",
            "cases_evaluated":len(observations),"groups":groups,"rows":observations,
            "rubric":[{"key":key,"weight":weight,"score":None} for key,weight in RUBRIC],
            "independent_quality_score":None,"independent_evaluation_verified":False,
            "runtime_verified":False,"data_acquisition_authorized":False,
            "publication_authorized":False,"release_authorized":False}
    if benchmark_answers is not None:
        report["training_benchmark"] = (
            None if any(row["state"] == "EXECUTION_ERROR" for row in observations)
            else evaluate_answers(benchmark_answers, fixture_markers,
                                  phase=fixture_phase, target_sha=target_sha))
    return report

def main():
    import os
    import subprocess
    from qa.clean_foundation_ci import require_scope
    from selfqa_feedback_loop import offline
    sha=subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip()
    require_scope(os.environ,sha)
    if any(os.environ.get(key,"0")!="0" for key in (
            "HDVIA_AI_AUTO_ENRICH","HDVIA_AUTO_ENTITY_RESOLVE","HDVIA_AUTO_KNOWLEDGE_ENRICH",
            "HDVIA_BETA3_COGNITION_PREVIEW","HDVIA_PREVIEW_TYPED_SEED","HDVIA_PRODUCTION_LEDGER_READ")):
        raise RuntimeError("Diagnostic must not enable live or preview data")
    # File-mode smoke diagnostics do not substitute for the exact initialized
    # shared-ledger integration receipt produced by disposable PostgreSQL CI.
    with offline():
        from conversation_engine import ConversationIntelligenceEngine
        report=run_scenarios(ConversationIntelligenceEngine(),sha)
    report["knowledge_authority"]="FILE_MODE_SMOKE_ONLY"
    print("HDVIA_GUIDE_SCENARIO_RECEIPT "+json.dumps(report,ensure_ascii=False,sort_keys=True))
    # Missing facts and editorial quality are explicitly open; execution
    # errors, unlike quality gaps, are technical failures of this runner.
    return int(any(row["state"]=="EXECUTION_ERROR" for row in report["rows"]))

if __name__=="__main__":
    raise SystemExit(main())
