"""HDVIA 2.2 evidence fusion with source-family independence and provenance."""
from __future__ import annotations
from collections import defaultdict
from typing import Any, Dict, Iterable
from source_independence_engine import SourceIndependenceEngine
from verification_policy_engine import VerificationPolicyEngine
class EvidenceEngine:
    VERSION="2.4.2.3"
    def __init__(self): self.independence=SourceIndependenceEngine(); self.policy=VerificationPolicyEngine()
    def assess(self, observations:Iterable[Dict[str,Any]], domain:str="GENERAL")->Dict[str,Any]:
        rows=[r for r in observations if str(r.get("value") or r.get("answer") or "").strip() and r.get("source")]
        if not rows: return {"status":"UNVERIFIED","confidence":0.0,"evidence_grade":"NONE","independent_sources":0,"source_families":0,"conflicts":0,"selected":None,"evidence":[]}
        groups=defaultdict(list)
        for r in rows: groups[str(r.get("claim_key") or r.get("question") or "").strip().lower()].append(r)
        best=max(rows,key=lambda r:float(r.get("confidence",0) or 0)); key=str(best.get("claim_key") or best.get("question") or "").strip().lower(); peers=groups[key]
        vals={self._norm(r.get("value") or r.get("answer")) for r in peers}; conflicts=int(len(vals)>1)
        source_stats=self.independence.assess(peers); families=source_stats["independent_source_families"]
        base=max(0,min(1,float(best.get("confidence",0) or 0))); conf=base
        if families>=2 and not conflicts: conf=min(1,base+.12)
        elif families==1: conf=min(base,.74)
        if conflicts: conf*=.70
        decision=self.policy.decide(domain,conf,families,conflicts,has_evidence=True)
        return {"status":decision["decision"],"confidence":round(conf,3),"evidence_grade":"MULTI_FAMILY" if families>=2 else ("CONFLICTING" if conflicts else "SINGLE_FAMILY"),"independent_sources":source_stats["source_count"],"source_families":families,"source_family_names":source_stats["families"],"conflicts":conflicts,"selected":best,"observation_count":len(rows),"evidence":peers,"policy":decision["policy"]}
    @staticmethod
    def _norm(value:Any)->str:
        if isinstance(value,(dict,list)): import json; return json.dumps(value,ensure_ascii=False,sort_keys=True)
        return " ".join(str(value).lower().split())
