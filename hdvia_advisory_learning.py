"""Controlled advisory and improvement policy, using candidate-only research results.

No live AI calls, arbitrary prompts, account data, production writes, or automatic
algorithm changes. Outputs are durable consultation requests for approved channels.
Quality improvements require paired, independently reviewed trial evidence.
"""
from __future__ import annotations
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
from urllib.parse import urlsplit
from hdvia_automation_control import require, digest, read_json
from phase2_v23_handoff import scope_rows, plan, COUNTS, save

RULES={
    "MISSING_ORIGINAL_CLAIM":("INTERNAL_DATA_OWNER","BIND_PRIVATE_CLAIM","WAITING_PRIVATE_INPUT"),
    "NEED_INDEPENDENT_EVIDENCE":("AUTHORITATIVE_SOURCE","CHECK_INDEPENDENT_SOURCE","WAITING_AUTHORIZED_SOURCE"),
    "NO_PUBLIC_LEAD":("GEMINI","SUGGEST_PUBLIC_RESEARCH_METHOD","WAITING_APPROVED_BUDGET"),
    "NEED_DEPTH_REVIEW":("GUIDE_EXPERT","REVIEW_TOURISM_DEPTH","WAITING_EXPERT_REVIEW"),
    "NEED_QUALITY_REVIEW":("INTERNAL_QA","CHECK_SCOPE_AND_EVIDENCE","READY_INTERNAL_REVIEW"),
    "EVIDENCE_CONFLICT":("AUTHORITATIVE_SOURCE","RESOLVE_CONFLICT","WAITING_INDEPENDENT_EVIDENCE"),
    "PRIVILEGED_ACTION":("ADMIN","REVIEW_AUTHORIZATION","WAITING_ADMIN_DECISION"),
}
# Fixed prompts only; no original claim, private question, URL, or user text is sent.
ADVISORY_METHODS={
    "REVIEW_EXISTING_OFFICIAL_CATALOG": "Inspect an already approved official catalog for identity and date",
    "CHECK_REGISTERED_INDEPENDENT_SOURCE": "Look for an independent approved source within the same topic and locality",
    "REVIEW_EXISTING_SOURCE_REFERENCES": "Review references in already collected documents for candidate publishers",
}
GEMINI_PROMPT=(
    "Select one to three distinct candidate methods for lawful public Vietnamese tourism research "
    "when previous public-source searches return no useful leads. Return only a JSON object "
    'with exactly one key "methods" containing an array of the following allowed method IDs: '
    + json.dumps(ADVISORY_METHODS, ensure_ascii=False, sort_keys=True)
    + ". Return no URLs, commands, factual claims, credentials, private information, or extra keys. "
      "If none is appropriate, return an empty methods array. The suggestions do not authorize access or publication."
)

def route(reason):
    require(reason in RULES,"unsupported advisory reason")
    channel,action,state=RULES[reason]
    return {"reason":reason,"channel":channel,"action":action,"state":state,
            "advice_is_evidence":False,"publication_authorized":False,"external_ai_calls":0}

def validate_report(scope,report):
    require(report.get("scope_hash")==digest(scope) and report.get("original_sha256")==scope["original_sha256"],"scope hash mismatch")
    require(report.get("scope_counts")==COUNTS and report.get("verified_facts")==0 and report.get("external_ai_calls")==0 and report.get("publication_authorized") is False and report.get("production_write") is False and report.get("formal_acceptance")=="LOCKED","unsafe report")
    expected={r["cell_id"]:r for r in plan(scope)}
    tasks=report["tasks"];require(isinstance(tasks,list) and len(tasks)==1360,"incomplete report")
    seen=set();observed=0
    for r in tasks:
        cid=r["cell_id"];require(cid in expected and cid not in seen,"identity mismatch");seen.add(cid)
        e=expected[cid]
        require(all(r.get(k)==e.get(k) for k in ("province","topic","topic_id","lane","task_id","question")),"task scope mismatch")
        require(r.get("verified") is False and r.get("publication_authorized") is False,"unsafe task")
        lead=r.get("source_discovery")
        if lead is None:
            require(r["state"]==e["state"],"invalid waiting state")
            continue
        require(r["lane"]=="DEPTH" and r["state"]=="WAITING_FACT_AND_DEPTH_REVIEW","invalid discovery scope")
        require(lead.get("verified") is False and lead.get("publication_authorized") is False,"unsafe discovery")
        ls=lead["leads"];require(isinstance(ls,list) and len(ls)<=3 and lead["state"]==("LEADS_FOUND" if ls else "NO_LEADS"),"lead mismatch")
        ids=set()
        for x in ls:
            u=urlsplit(x["url"])
            require(u.scheme=="https" and u.netloc=="vi.wikipedia.org" and u.path.startswith("/wiki/") and not u.query and not u.fragment,"unapproved lead")
            require(type(x["pageid"]) is int and x["pageid"]>0 and x["pageid"] not in ids and x["source_family"]=="wikimedia" and x["verified"] is False and x["publication_authorized"] is False,"invalid lead")
            ids.add(x["pageid"])
        observed+=1
    require(seen==set(expected) and report["depth_cells_discovered"]==observed and report["depth_cells_not_discovered"]==251-observed,"report accounting")
    return tasks

def build_advisory(scope,report):
    tasks=validate_report(scope,report);requests=[];measure=Counter()
    for t in tasks:
        lane=t["lane"];lead=t.get("source_discovery")
        if lane=="EXACT_CLAIM":reasons=["MISSING_ORIGINAL_CLAIM","NEED_INDEPENDENT_EVIDENCE"]
        elif lane=="QUALITY_REVIEW":reasons=["NEED_QUALITY_REVIEW"]
        elif lead is None:
            measure["depth_discovery_pending"]+=1;continue
        elif lead["leads"]:
            measure["depth_with_leads"]+=1;reasons=["NEED_INDEPENDENT_EVIDENCE","NEED_DEPTH_REVIEW"]
        else:
            measure["depth_without_leads"]+=1;reasons=["NO_PUBLIC_LEAD","NEED_INDEPENDENT_EVIDENCE"]
        for reason in reasons:
            req=route(reason);requests.append({"request_id":digest([scope["original_sha256"],t["cell_id"],reason]),"cell_id":t["cell_id"],"task_id":t["task_id"],"topic_id":t["topic_id"],**req})
    require(len({r["request_id"] for r in requests})==len(requests),"duplicate advisory")
    # One provider request for a repeated method, not one call per knowledge cell.
    gemini=[r for r in requests if r["channel"]=="GEMINI"]
    grouped=[]
    if gemini:
        grouped=[{"request_id":digest([scope["original_sha256"],"GEMINI_METHOD_V1"]),"channel":"GEMINI",
            "prompt":GEMINI_PROMPT,"affected_cells":len(gemini),"request_ids":sorted(r["request_id"] for r in gemini),
            "state":"WAITING_APPROVED_BUDGET","max_provider_calls":1,"advice_is_evidence":False}]
    return {"schema":"hdvia-advisory-learning-v1","scope_hash":digest(scope),"input_report_hash":digest(report),
            "scope_counts":COUNTS,"measurement":dict(measure),"request_counts":dict(Counter(r["channel"] for r in requests)),
            "requests":requests,"grouped_gemini_requests":grouped,"external_ai_calls":0,"verified_facts":0,
            "published_facts":0,"production_write":False,"formal_acceptance":"LOCKED",
            "next_policy":"NO_AUTOMATIC_PROMOTION; EVIDENCE_AND_PAIRED_TRIAL_REQUIRED"}

def compare_trial(baseline,challenger):
    """Accept only a candidate method recommendation, not a rollout.

    Each row is a curator-reviewed outcome on the same frozen evaluation case.
    A source lead is not a factual pass. This function cannot authenticate a
    curator; a caller must verify provenance outside this isolated contract.
    """
    def index(rows):
        require(isinstance(rows,list) and 10<=len(rows)<=1360,"insufficient paired evaluation")
        out={}
        for r in rows:
            require(set(r)=={"case_id","reviewed","fact_match","scope_match","independent_evidence","safety_pass","provider_calls"},"invalid trial row")
            require(isinstance(r["case_id"],str) and r["case_id"] not in out and r["reviewed"] is True,"unreviewed or duplicate case")
            require(all(type(r[k]) is bool for k in ("fact_match","scope_match","independent_evidence","safety_pass")),"invalid outcome")
            require(type(r["provider_calls"]) is int and 0<=r["provider_calls"]<=20,"invalid call count")
            out[r["case_id"]]=r
        return out
    a,b=index(baseline),index(challenger);require(set(a)==set(b),"unpaired cases")
    quality=lambda r:all(r[k] for k in ("fact_match","scope_match","independent_evidence","safety_pass"))
    wins=sum(quality(b[k]) and not quality(a[k]) for k in a)
    losses=sum(quality(a[k]) and not quality(b[k]) for k in a)
    calls_a=sum(r["provider_calls"] for r in a.values());calls_b=sum(r["provider_calls"] for r in b.values())
    safety=all(r["safety_pass"] for r in b.values())
    proposal=safety and losses==0 and calls_b<=calls_a and (wins>0 or (wins==0 and calls_b<calls_a))
    return {"cases":len(a),"wins":wins,"losses":losses,"baseline_calls":calls_a,"challenger_calls":calls_b,
            "decision":"PROPOSE_FOR_REVIEW" if proposal else "KEEP_EXISTING_METHOD","automatic_rollout":False,"publication_authorized":False}

def main():
    p=argparse.ArgumentParser()
    for k in ("scope","report","output"):p.add_argument("--"+k,required=True,type=Path)
    a=p.parse_args();require(len({a.scope.resolve(),a.report.resolve(),a.output.resolve()})==3,"distinct paths")
    result=build_advisory(read_json(a.scope),read_json(a.report));save(a.output,result)
    print(json.dumps({k:v for k,v in result.items() if k not in {"requests","grouped_gemini_requests"}},ensure_ascii=False))
if __name__=="__main__":main()
