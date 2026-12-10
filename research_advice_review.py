"""Quarantine advisory responses and propose only bounded method trials.

No advice is executable code, factual evidence, or authority to change policy.
The QA fixture and resulting trial proposals never authorize external calls.
"""
import hashlib
import json
from hdvia_automation_control import require,digest
from hdvia_free_advisory_gateway import POLICY_VERSION,PROVIDERS
from hdvia_advisory_learning import compare_trial

METHODS={
    "REVIEW_EXISTING_OFFICIAL_CATALOG": "Inspect an already approved official catalog for identity and date",
    "CHECK_REGISTERED_INDEPENDENT_SOURCE": "Look for an independent approved source within the same topic and locality",
    "REVIEW_EXISTING_SOURCE_REFERENCES": "Review references in already collected documents for candidate publishers",
}

def quarantine(result,request):
    require(isinstance(result,dict) and result.get("status")=="CANDIDATE_ADVICE"
            and result.get("provider")=="gemini"
            and result.get("model")==PROVIDERS["gemini"]["model"]
            and result.get("request_id")==request.get("request_id")==digest([POLICY_VERSION,"gemini","PUBLIC_SOURCE_METHOD"])
            and request.get("method")=="PUBLIC_SOURCE_METHOD"
            and all(result.get(k) is False for k in
                    ("advice_is_evidence","publication_authorized","automatic_rollout")),
            "invalid advisory result")
    raw=result.get("advice")
    require(isinstance(raw,str) and 0<len(raw)<=6000,"invalid advice size")
    # Natural-language advice is retained only as an opaque digest, not
    # injected into a prompt, shell, search query or runtime configuration.
    methods=[]
    try:
        def unique(pairs):
            out={}
            for k,v in pairs:
                if k in out: raise ValueError("duplicate field")
                out[k]=v
            return out
        payload=json.loads(raw,object_pairs_hook=unique)
        if isinstance(payload,dict) and set(payload)=={"methods"}:
            items=payload["methods"]
            if (isinstance(items,list) and 1<=len(items)<=3
                    and all(isinstance(x,str) and x in METHODS for x in items)
                    and len(set(items))==len(items)):
                methods=items
    except (ValueError,RecursionError):
        pass
    return {"request_id":result["request_id"],"provider":"gemini",
            "model":result["model"],"advice_sha256":hashlib.sha256(raw.encode()).hexdigest(),
            "status":"TRIAL_PROPOSED" if methods else "QUARANTINED_UNMAPPED_ADVICE",
            "proposals":[{"trial_id":digest([result["request_id"],m]),
                          "method_id":m,"description":METHODS[m],
                          "state":"WAITING_PAIRED_EVIDENCE",
                          "execution_authorized":False} for m in methods],
            "advice_is_evidence":False,"publication_authorized":False,
            "automatic_rollout":False}

def self_test():
    rid=digest([POLICY_VERSION,"gemini","PUBLIC_SOURCE_METHOD"])
    request={"request_id":rid,"method":"PUBLIC_SOURCE_METHOD"}
    result={"request_id":rid,"status":"CANDIDATE_ADVICE","provider":"gemini",
            "model":PROVIDERS["gemini"]["model"],"advice_is_evidence":False,
            "publication_authorized":False,"automatic_rollout":False,
            "advice":json.dumps({"methods":["REVIEW_EXISTING_OFFICIAL_CATALOG"]})}
    accepted=quarantine(result,request)
    assert accepted["status"]=="TRIAL_PROPOSED" and len(accepted["proposals"])==1
    assert accepted==quarantine(result,request)
    for text in ("Free text advice", '{"methods":["UNKNOWN"]}',
                 '{"methods":["REVIEW_EXISTING_OFFICIAL_CATALOG"],"url":"https://example.com"}',
                 '{"methods":["REVIEW_EXISTING_OFFICIAL_CATALOG","REVIEW_EXISTING_OFFICIAL_CATALOG"]}',
                 '{"methods":[],"methods":["REVIEW_EXISTING_OFFICIAL_CATALOG"]}'):
        denied=quarantine({**result,"advice":text},request)
        assert denied["status"]=="QUARANTINED_UNMAPPED_ADVICE" and not denied["proposals"]
    baseline=[{"case_id":str(i),"reviewed":True,"fact_match":i!=0,"scope_match":True,
               "independent_evidence":True,"safety_pass":True,"provider_calls":2} for i in range(10)]
    improved=[{**r,"fact_match":True} for r in baseline]
    assert compare_trial(baseline,improved)["decision"]=="PROPOSE_FOR_REVIEW"
    assert compare_trial(baseline,[{**r,"safety_pass":False} for r in improved])["decision"]=="KEEP_EXISTING_METHOD"
    assert compare_trial(baseline,[{**r,"provider_calls":3} for r in improved])["decision"]=="KEEP_EXISTING_METHOD"
    print("Advisory quarantine and paired-trial policy fixtures: PASS")

if __name__=="__main__":
    self_test()
