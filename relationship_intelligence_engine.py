"""HDVIA 2.4 explicit entity-to-entity relationship inference."""
from __future__ import annotations
import re
from typing import Any, Dict, List
VERSION="2.4.2.3"

def norm(s): return " ".join(re.findall(r"[\wÀ-ỹĐđ]+", str(s or "").lower(), flags=re.UNICODE))

class RelationshipIntelligenceEngine:
    VERSION=VERSION
    def infer(self, entities: List[Dict[str,Any]], question: str = "") -> Dict[str,Any]:
        q=norm(question); edges=[]
        for i,a in enumerate(entities):
            for j,b in enumerate(entities):
                if i>=j: continue
                at=(a.get("entity_type") or "").upper(); bt=(b.get("entity_type") or "").upper()
                an=norm(a.get("entity") or a.get("name")); bn=norm(b.get("entity") or b.get("name"))
                rel=None; conf=.55
                if {at,bt}=={"CABLE_CAR","TOURISM_COMPLEX"}: rel="serves_access_to"; conf=.9
                elif {at,bt}=={"HISTORICAL_PERSON","HISTORICAL_SITE"}: rel="worshipped_at_or_related_to"; conf=.65
                elif {at,bt}=={"FOOD","RESTAURANT"}: rel="served_at"; conf=.9
                elif {at,bt}=={"RESERVOIR","ADMINISTRATIVE_AREA"}: rel="located_in_or_adjacent_to"; conf=.7
                elif {at,bt}=={"MOUNTAIN_PEAK","CABLE_CAR"}: rel="accessed_by_or_near"; conf=.8
                elif {at,bt}=={"TOURISM_COMPLEX","ADMINISTRATIVE_AREA"}: rel="located_in_or_associated_with"; conf=.8
                if rel:
                    edges.append({"source":a.get("entity") or a.get("name"),"target":b.get("entity") or b.get("name"),"relation":rel,"confidence":conf})
        return {"version":self.VERSION,"edges":edges,"count":len(edges),"reasoning_context":q}
