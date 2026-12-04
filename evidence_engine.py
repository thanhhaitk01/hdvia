"""HDVIA 2.2 evidence fusion with source-family independence and provenance."""
from __future__ import annotations
from collections import defaultdict
from typing import Any, Dict, Iterable
from source_independence_engine import SourceIndependenceEngine
from source_trust_engine import score as source_trust_score
from verification_policy_engine import VerificationPolicyEngine

class EvidenceEngine:
    VERSION="2.4.2.5"

    def __init__(self):
        self.independence=SourceIndependenceEngine()
        self.policy=VerificationPolicyEngine()

    @staticmethod
    def _claim_value(row: Dict[str,Any]) -> Any:
        for key in ("claim_value", "answer"):
            if key in row and row.get(key) not in (None, ""):
                return row.get(key)
        value=row.get("value")
        if isinstance(value, (str, int, float, bool)) or value is None:
            return value
        return None

    @staticmethod
    def _claim_norm(value: Any, field: str = "") -> str:
        """Normalize comparable atomic claims without erasing real differences."""
        import json
        import re
        import unicodedata
        if isinstance(value, (dict, list)):
            return json.dumps(value, ensure_ascii=False, sort_keys=True)
        text = " ".join(str(value).strip().lower().split())
        field = str(field or "").strip().lower()
        if field in {"name", "admin_unit", "description"}:
            text = "".join(
                ch for ch in unicodedata.normalize("NFD", text)
                if unicodedata.category(ch) != "Mn"
            )
            text = re.sub(r"[^a-z0-9\s]", " ", text)
            text = " ".join(text.split())
            # Different providers often attach an administrative class to the
            # same entity name (e.g. "thanh pho da nang" vs "da nang").
            # Strip only generic class prefixes; keep the substantive name.
            if field in {"name", "admin_unit"}:
                generic_prefixes = (
                    "thanh pho ", "tp ", "t p ", "city ",
                    "tinh ", "province ", "quan ", "district ",
                    "huyen ", "county ", "thi xa ", "town ",
                    "phuong ", "ward ", "xa ", "commune ",
                    "thi tran ",
                )
                changed = True
                while changed:
                    changed = False
                    for prefix in generic_prefixes:
                        if text.startswith(prefix) and len(text) > len(prefix):
                            text = text[len(prefix):].strip()
                            changed = True
                            break
        elif field == "coordinates":
            parts = re.split(r"\s*,\s*", text)
            try:
                if len(parts) == 2:
                    # Geocoding providers may represent the same tourism entity
                    # with different centroid/reference points. A city result
                    # can legitimately differ by a few hundred metres between
                    # Open-Meteo and OSM. Normalize to a ~1 km grid so these
                    # representation differences do not become false conflicts.
                    return f"{float(parts[0]):.2f},{float(parts[1]):.2f}"
            except ValueError:
                pass
        return text

    def assess(self, observations:Iterable[Dict[str,Any]], domain:str="GENERAL")->Dict[str,Any]:
        # Expand provider observations into stable atomic claims. The original
        # observation is retained as provenance/discovery evidence, but raw
        # dictionaries/lists are never treated as one factual claim.
        rows=[]
        for observation in observations:
            atomic=observation.get("atomic_claims") or []
            if atomic:
                rows.extend(
                    {
                        **observation,
                        **claim,
                        "observation_claim_key": observation.get("claim_key"),
                    }
                    for claim in atomic
                    if isinstance(claim, dict)
                )
            else:
                rows.append(observation)
        rows=[
            r for r in rows
            if r.get("source") and str(
                r.get("claim_value") or r.get("answer") or r.get("value") or ""
            ).strip()
        ]
        if not rows:
            return {"status":"UNVERIFIED","confidence":0.0,"evidence_grade":"NONE","independent_sources":0,"source_families":0,"conflicts":0,"selected":None,"evidence":[]}

        groups=defaultdict(list)
        for r in rows:
            groups[str(r.get("claim_key") or r.get("question") or "").strip().lower()].append(r)
        best=max(rows,key=lambda r:float(r.get("confidence",0) or 0))
        key=str(best.get("claim_key") or best.get("question") or "").strip().lower()
        peers=groups[key]

        # Never treat different JSON/API envelopes as factual disagreement.
        atomic=[r for r in rows if self._claim_value(r) is not None]
        # Conflict detection is field/claim scoped: coordinates, admin_unit,
        # name, etc. are independent facts and must never conflict merely
        # because they came from different follow-up providers.
        conflicts=0
        conflict_details=[]
        for claim_key, claim_rows in groups.items():
            claim_atomic=[r for r in claim_rows if self._claim_value(r) is not None]
            # A claim key can legitimately contain several atomic fields
            # (name, coordinates, admin_unit, ...). Never compare different
            # fields as if they were competing answers.
            field_groups=defaultdict(list)
            for row in claim_atomic:
                field=str(row.get("claim_field") or "value").strip().lower()
                field_groups[field].append(row)
            for claim_field, field_rows in field_groups.items():
                by_family=defaultdict(set)
                for row in field_rows:
                    family=self.independence.family(row.get("source",""))
                    by_family[family].add(
                        self._claim_norm(self._claim_value(row), claim_field)
                    )
                # A disagreement inside one source family (for example
                # Wikipedia vs Wikidata, both Wikimedia) is not enough to
                # declare a factual conflict. Only independent source families
                # can create a conflict on the SAME atomic field.
                distinct_values=set().union(*by_family.values()) if by_family else set()
                if len(by_family)>=2 and len(distinct_values)>1:
                    conflicts += 1
                    conflict_details.append({
                        "claim_key": claim_key,
                        "claim_field": claim_field,
                        "source_families": sorted(by_family),
                        "values_by_family": {
                            family: sorted(values)
                            for family, values in by_family.items()
                        },
                    })

        source_stats=self.independence.assess(peers)
        families=source_stats["independent_source_families"]

        trust_scores=[]
        for r in peers:
            freshness=float(r.get("freshness",1.0) or 1.0)
            corroboration=max(0.0,min(1.0,(families-1)/2))
            trust_scores.append(source_trust_score(r.get("source",""),freshness,corroboration))
        trust=max(trust_scores or [0.0])
        base=max(0,min(1,float(best.get("confidence",0) or 0)))
        conf=max(base,trust)
        if families>=2 and not conflicts:
            conf=min(1,conf+.04)
        elif families==1:
            conf=min(conf,.74)
        if conflicts:
            conf*=.70

        decision=self.policy.decide(domain,conf,families,conflicts,has_evidence=True)
        return {
            "status":decision["decision"],"confidence":round(conf,3),
            "evidence_grade":"MULTI_FAMILY" if families>=2 else ("CONFLICTING" if conflicts else "SINGLE_FAMILY"),
            "independent_sources":source_stats["source_count"],"source_families":families,
            "source_family_names":source_stats["families"],"conflicts":conflicts,
            "selected":best,"observation_count":len(rows),"evidence":peers,
            "conflict_details":conflict_details,
            "policy":decision["policy"],"source_trust":round(trust,3),
            "atomic_claim_observations":len(atomic),
        }
