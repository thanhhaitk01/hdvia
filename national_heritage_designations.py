"""Read-only, historical designation evidence candidates from official catalogues."""
import json
from pathlib import Path
from functools import lru_cache
from copy import deepcopy

_DOMAINS={"HISTORY","CULTURE","PEOPLE","RELIGION","FESTIVAL","ARCHITECTURE","GUIDE","TOURISM","ENTITY_DISCOVERY","GEOGRAPHY","DESTINATION"}

@lru_cache(maxsize=1)
def _load():
    from historical_province_references import GROUPS
    valid={"province-pre-2025-06-12:"+name:"adm:"+code for code,_,names in GROUPS for name in names}
    path=Path(__file__).resolve().parent/"data"/"warehouse"/"national_heritage_designation_receipts.json"
    try:
        data=json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"records":[],"publication_authorized":False,"full_text_saved":0}
    if data.get("publication_authorized") is not False or data.get("full_text_saved")!=0:
        raise ValueError("Unexpected publication scope")
    seen=set()
    for row in data["records"]:
        scopes=row["historical_scope_ids"]
        if (row["record_id"] in seen or not scopes or len(scopes)!=len(set(scopes))
            or any(s not in valid for s in scopes)
            or set(row["successor_entity_ids"])!={valid[s] for s in scopes}
            or row.get("publication_authorized") is not False
            or row.get("exact_subject_mapping_verified") is not False):
            raise ValueError("Invalid designation scope")
        seen.add(row["record_id"])
    return data

def coverage_report():
    rows=_load()["records"]
    return {"designation_receipts":len(rows),
            "historical_scope_count":len({s for r in rows for s in r["historical_scope_ids"]}),
            "successor_scope_count":len({s for r in rows for s in r["successor_entity_ids"]}),
            "full_text_saved":0,"publication_authorized":False}

def reference_leads(entity_id,domain):
    if not isinstance(entity_id,str) or domain not in _DOMAINS:
        return []
    return [deepcopy(r) for r in _load()["records"]
            if entity_id in r["historical_scope_ids"] or entity_id in r["successor_entity_ids"]]
