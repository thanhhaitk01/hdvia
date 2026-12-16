"""Offline diagnostic, not a release gate or independent factual certification.
Keep the historical 300-case benchmark separate from a balanced national sample.
No source acquisition or publication is authorized by this diagnostic.
"""
from __future__ import annotations
from collections import Counter
from pathlib import Path
from unittest.mock import patch
import json, os, sys, subprocess
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from selfqa_feedback_loop import offline
from conversation_engine import ConversationIntelligenceEngine
from province_data import PROVINCES_CURRENT
from self_qa_loop import evaluate_case

FACETS = {
    'GEOGRAPHY': '{name} nằm ở đâu?',
    'HISTORY': 'Các mốc lịch sử hình thành và biến đổi quan trọng của {name} là gì?',
    'CULTURE': 'Những giá trị văn hóa và nghề truyền thống tiêu biểu của {name} là gì?',
    'FOOD': 'Đặc sản tiêu biểu và cách thưởng thức các món đặc trưng ở {name} là gì?',
}
FLAGS={'VERCEL_ENV':'production','HDVIA_PUBLISHED_COGNITION':'1','HDVIA_BETA3_COGNITION_PREVIEW':'0','HDVIA_PREVIEW_TYPED_SEED':'0','HDVIA_AUTO_KNOWLEDGE_ENRICH':'0','HDVIA_AUTO_ENTITY_RESOLVE':'0','HDVIA_KNOWLEDGE_LEDGER_BACKEND':'file','HDVIA_TASK_CHECKPOINT_BACKEND':'file','HDVIA_AI_AUTO_ENRICH':'0'}

def rotation_sample(scope, cycle):
    """One independently auditable topic/facet per province per cycle."""
    from qa.national_research_scope import TOPIC_DOMAIN
    if type(cycle) is not int or cycle < 0:
        raise ValueError("Invalid national assessment cycle")
    groups = {}
    for row in scope["rows"]:
        groups.setdefault(row["province_code"], []).append(row)
    expected = {str(p["code"]) for p in PROVINCES_CURRENT}
    if set(groups) != expected or any(len(rows) != 306 for rows in groups.values()):
        raise ValueError("Unbalanced national assessment inventory")
    selected = []
    for offset, code in enumerate(sorted(groups)):
        options = sorted(groups[code], key=lambda row: row["topic_id"])
        if len({r["topic_id"] for r in options}) != 306:
            raise ValueError("Duplicate national assessment facet")
        # Spread the provinces around the complete taxonomy rather than
        # selecting 34 adjacent facets (which can overrepresent one domain).
        # For each province, consecutive cycles still visit all 306 facets
        # exactly once per full rotation. No cumulative coverage is inferred.
        start = offset * len(options) // len(groups)
        row = options[(cycle + start) % len(options)]
        selected.append({**row, "domain": TOPIC_DOMAIN[row["parent_topic_id"]]})
    return selected


def assess_rotation_case(row, result, grade):
    """Evaluate observed answer signals, never infer independent truth."""
    from cognitive_evidence_bridge import typed_review
    eid = row["entity_id"]
    places = {p.get("entity_id") for p in result.get("places", [])
              if isinstance(p, dict) and p.get("entity_id")}
    identity_match = places == {eid}
    trace = typed_review(result)
    exact = [m for m in trace.get("matrix", [])
             if m.get("entity_id") == eid and m.get("topic_id") == row["topic_id"]]
    traceable = (identity_match and grade["ok"]
                 and trace.get("status") == "TRACEABLE_SCOPE"
                 and len(exact) == 1 and exact[0]["state"] == "TRACEABLE")
    editorial = grade["quality_feedback"]["editorial"]
    return {"scope_id": row["scope_id"], "province_code": row["province_code"],
            "province": row["subject"], "entity_id": eid, "topic_id": row["topic_id"],
            "domain": row["domain"], "query": row["question"],
            "answer": grade["answer"], "data_status": result.get("data_status"),
            "identity_match": identity_match,
            "observed_intent": grade.get("actual_intent"),
            "intent_match": not any(f.startswith("intent:") for f in grade["failures"]),
            "answer_contract_pass": grade["ok"], "exact_scope_traceable": traceable,
            "editorial_flags": editorial["flags"], "failures": grade["failures"],
            "quality_feedback": grade["quality_feedback"],
            "independent_truth_verified": False, "publication_authorized": False}


def capability_profile(rows, inventory_size, cycle):
    def metric(field):
        return {"observed_pass": sum(r[field] is True for r in rows),
                "evaluated": len(rows)}
    return {"policy": "NATIONAL_CAPABILITY_PROFILE_V1", "cycle": cycle,
            "assessment_mode": "ROTATING_OFFLINE_SAMPLE_NOT_RELEASE_ACCEPTANCE",
            "sampling_policy": "EVEN_TAXONOMY_SPREAD_V2",
            "geographic_coverage": {"provinces_sampled": len({r["province_code"] for r in rows}),
                                    "provinces_total": 34},
            "scope_coverage": {"sampled_cells": len({r["scope_id"] for r in rows}),
                               "inventory_cells": inventory_size,
                               "cumulative_coverage_verified": False},
            "identity": metric("identity_match"), "intent": metric("intent_match"),
            "answer_contract": metric("answer_contract_pass"),
            "exact_scope_traceability": metric("exact_scope_traceable"),
            "editorial_review_flags": dict(Counter(f for r in rows for f in r["editorial_flags"])),
            "by_province": {r["province_code"]: {k:r[k] for k in
                ("topic_id","domain","identity_match","intent_match",
                 "answer_contract_pass","exact_scope_traceable")} for r in rows},
            "by_domain": {d: {"evaluated": sum(r["domain"] == d for r in rows),
                "traceable": sum(r["domain"] == d and r["exact_scope_traceable"] for r in rows)}
                for d in sorted({r["domain"] for r in rows})},
            "unassessed": ["INDEPENDENT_FACTUAL_ACCURACY", "LIVE_FRESHNESS_AND_ROUTING",
                "MEDIA_IDENTITY", "SAFETY_AND_SECURITY_RUNTIME",
                "DURABLE_LEARNING_AND_RETEST_OUTCOMES", "COMMUNE_AND_POI_RUNTIME",
                "INDEPENDENT_LANGUAGE_QUALITY"],
            "overall_intelligence_score": None, "release_authorized": False,
            "publication_authorized": False, "external_calls": 0}


def run():
    from qa.national_research_scope import build_scope
    from province_data import PROVINCE_CATALOG_CURRENT
    from knowledge_recognition import taxonomy, deep_facets
    cycle = int(os.environ.get("GITHUB_RUN_NUMBER", "0"))
    scope = build_scope(PROVINCE_CATALOG_CURRENT, taxonomy(), deep_facets(),
                        target=os.environ.get("SELFQA_TARGET_SHA"))
    selected = rotation_sample(scope, cycle)
    rows=[]; rotation=[]
    with offline(), patch.dict(os.environ, FLAGS):
        engine=ConversationIntelligenceEngine()
        for p in PROVINCES_CURRENT:
            for domain,template in FACETS.items():
                query=template.format(name=p['name'])
                result=engine.answer(query,allow_inline_research=False)
                grade=evaluate_case(query,domain,result)
                rows.append({'province_code':str(p['code']),'province':p['name'],'domain':domain,'query':query,'contract_pass':grade['ok'],'failures':grade['failures'],'data_status':result.get('data_status'),'answer':grade['answer'],
                         'quality_feedback':grade['quality_feedback']})
        # Separate from the four fixed prompts consumed by national_gap_handoff.
        for row in selected:
            result = engine.answer(row["question"], allow_inline_research=False)
            grade = evaluate_case(row["question"], row["domain"], result)
            rotation.append(assess_rotation_case(row, result, grade))
    by_domain={domain:{'cases':sum(r['domain']==domain for r in rows),'contract_pass':sum(r['domain']==domain and r['contract_pass'] for r in rows)} for domain in FACETS}
    return {'scope':'offline sample; contract scores are not factual certification; province names are from packaged catalogue; no simulated approval','publication_authorized':False,'province_count':len({r['province_code'] for r in rows}),'cases':len(rows),'contract_pass':sum(r['contract_pass'] for r in rows),'by_domain':by_domain,'data_status':dict(Counter(str(r['data_status']) for r in rows)),'failures':dict(Counter(f for r in rows for f in r['failures'])),'rows':rows,'primary_capability_profile':capability_profile(rotation,scope['scope_cells'],cycle),'rotating_assessment_rows':rotation}

if __name__=='__main__':
    # Standalone invocation is also useful locally. CI pins the checkout SHA
    # and records this diagnostic separately from the unchanged release gate.
    target = os.environ.get("SELFQA_TARGET_SHA")
    if target:
        actual = subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip()
        if actual != target:
            raise SystemExit("National diagnostic checkout mismatch")
        if os.environ.get("HDVIA_AUTOMATION_STOP") == "1":
            raise SystemExit("Paused")
    report = run()
    report["target_sha"] = target
    report["independent_semantic_review"] = "PENDING"
    print(json.dumps(report,ensure_ascii=False,indent=2))
