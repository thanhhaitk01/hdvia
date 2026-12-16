"""Read-only cultural artifact research receipts; no operational custody claims."""
import json
from pathlib import Path
from functools import lru_cache
from copy import deepcopy

DOMAINS={"HISTORY","CULTURE","HERITAGE","ARCHITECTURE","GUIDE","TOURISM","ENTITY_DISCOVERY","DESTINATION"}

@lru_cache(maxsize=1)
def _load():
    from historical_province_references import GROUPS
    mapping={"province-pre-2025-06-12:"+old:"adm:"+code for code,_,names in GROUPS for old in names}
    path=Path(__file__).resolve().parent/"data"/"warehouse"/"national_treasure_factual_receipts.json"
    try:
        data=json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"records":[],"conflicts":[],"publication_authorized":False,"full_text_saved":0}
    if data.get("publication_authorized") is not False or data.get("full_text_saved")!=0:
        raise ValueError("Invalid publication scope")
    ids=set()
    for row in data["records"]:
        if (row["record_id"] in ids or mapping.get(row["custodian_historical_scope_id"])!=row["custodian_successor_scope_id"]
            or row["scope_role"]!="CUSTODY_AT_DESIGNATION_NOT_ORIGIN"
            or any(row.get(key) is not False for key in ("current_custody_verified","origin_verified","exact_subject_mapping_verified","publication_authorized"))):
            raise ValueError("Invalid custody scope")
        ids.add(row["record_id"])
    return data

def coverage_report():
    data=_load()
    return {"treasure_receipts":len(data["records"]),"custodian_historical_scopes":len({r["custodian_historical_scope_id"] for r in data["records"]}),
            "source_date_conflicts_resolved":len(data["conflicts"]),"publication_authorized":False}

def reference_leads(entity_id,domain):
    if not isinstance(entity_id,str) or domain not in DOMAINS:
        return []
    return [deepcopy(r) for r in _load()["records"] if entity_id in (r["custodian_historical_scope_id"],r["custodian_successor_scope_id"])]
