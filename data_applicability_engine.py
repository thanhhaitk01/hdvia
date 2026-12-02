"""Explicit semantic data-state layer for HDVIA."""
from __future__ import annotations
from typing import Any, Dict

VERSION="2.4.2.3"
VALID={"AVAILABLE","LIVE_REQUIRED","UNKNOWN","NOT_APPLICABLE","CONFLICTED","STALE"}
class DataApplicabilityEngine:
    VERSION=VERSION
    def annotate(self, capability: Dict[str,Any], observed: Dict[str,Any] | None=None) -> Dict[str,Any]:
        observed=observed or {}; statuses=dict(capability.get("field_status") or {})
        for field, value in observed.items():
            if value in (None,"",[],{}):
                if statuses.get(field) not in {"NOT_APPLICABLE","LIVE_REQUIRED"}: statuses[field]="UNKNOWN"
            elif statuses.get(field)=="LIVE_REQUIRED": statuses[field]="AVAILABLE"
            elif field in capability.get("not_applicable",[]): statuses[field]="NOT_APPLICABLE"
            else: statuses[field]="AVAILABLE"
        return {"version":self.VERSION,"fields":statuses,"unknown":[k for k,v in statuses.items() if v=="UNKNOWN"],"not_applicable":[k for k,v in statuses.items() if v=="NOT_APPLICABLE"],"live_required":[k for k,v in statuses.items() if v=="LIVE_REQUIRED"]}
