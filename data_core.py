"""HDVIA 8-domain linked data core.

Additive to the legacy warehouse.  All eight domains use stable IDs and explicit
foreign-key-like references so Journey -> Destination -> Administrative ->
Knowledge/Experience/Weather/Risk/Market/Lineage can be resolved as one context.
"""
from __future__ import annotations
import json, os
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List

BASE=os.path.dirname(__file__)
ROOT=os.path.join(BASE,"data","warehouse")
SCHEMA=os.path.join(ROOT,"schema_v2.json")
SEED=os.path.join(ROOT,"seed_v2.json")
COLLECTIONS=("administrative","destinations","knowledge","experiences","weather_risk","journeys","market","lineage")

ID_FIELDS={
    "administrative":"admin_id","destinations":"destination_id","knowledge":"knowledge_id",
    "experiences":"experience_id","weather_risk":"risk_id","journeys":"journey_id",
    "market":"market_id","lineage":"lineage_id",
}

def now(): return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00","Z")
def load(path, default):
    try:
        with open(path,"r",encoding="utf-8") as f: return json.load(f)
    except (FileNotFoundError,json.JSONDecodeError): return default

def schema(): return load(SCHEMA,{"collections":{}})
def seed(): return load(SEED,{k:[] for k in COLLECTIONS})

def validate(kind: str, payload: Dict[str,Any]) -> Dict[str,Any]:
    if kind not in COLLECTIONS: raise ValueError("Kho dữ liệu không hợp lệ")
    meta=schema()["collections"][kind]
    data={str(k):v for k,v in payload.items() if str(k) not in {"csrf_token","kind"}}
    # Backward-compatible IDs: old callers may omit IDs; the linked core assigns
    # deterministic IDs from the natural key before validation.
    import re
    id_field=ID_FIELDS[kind]
    if not data.get(id_field):
        # Administrative IDs are temporal and level-aware. Preserve the legacy
        # province contract (adm:01) while preventing a commune/historical code
        # from colliding with a province or a later unit reusing the same code.
        if kind == "administrative":
            import hashlib
            level = str(data.get("admin_level") or "").strip().casefold()
            type_text = str(data.get("type") or "").strip().casefold()
            if not level:
                if "đặc khu" in type_text:
                    level = "special_zone"
                elif any(token in type_text for token in ("xã", "phường")):
                    level = "commune"
                elif any(token in type_text for token in ("huyện", "quận", "thị xã")):
                    level = "district"
                else:
                    level = "province"
            code = str(data.get("code") or "record").strip()
            if level in {"province", "provincial"}:
                data["admin_level"] = "province"
                natural = code
            else:
                data["admin_level"] = level
                identity = [level, code, str(data.get("effective_from") or data.get("slug") or "undated")]
                material = json.dumps(identity, ensure_ascii=False, separators=(",", ":"))
                digest = hashlib.sha256(material.encode("utf-8")).hexdigest()[:12]
                natural = f"{level}:{code}:{digest}"
            data[id_field] = f"adm:{natural}"
        else:
            # Stable IDs must represent the full natural key. Using title alone
            # for knowledge/experience caused collisions across different places.
            natural_fields = {
                "destinations": ("slug",),
                "knowledge": ("title", "place", "topic"),
                "experiences": ("title", "place", "season"),
                "weather_risk": ("destination_id", "admin_id", "location_code", "observed_at", "forecast_type"),
                "journeys": ("title", "destination_ids", "duration_days"),
                "market": ("destination_id", "admin_id", "segment", "market", "season"),
                "lineage": ("record_ref",),
            }[kind]
            natural_parts = [data.get(field) for field in natural_fields if data.get(field) not in (None, "", [])]
            import hashlib
            material = json.dumps(natural_parts, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
            readable = "-".join(str(x) for x in natural_parts)
            slug = re.sub(r"[^a-z0-9]+", "-", readable.lower()).strip("-") or "record"
            digest = hashlib.sha256(material.encode("utf-8")).hexdigest()[:10]
            natural = f"{slug[:72]}-{digest}"
            prefix = {"destinations":"dst","knowledge":"kn","experiences":"exp","weather_risk":"risk","journeys":"jny","market":"mkt","lineage":"lin"}[kind]
            data[id_field] = f"{prefix}:{natural}"
    if kind in {"destinations","knowledge","experiences","weather_risk","market"} and not data.get("admin_id") and data.get("province_code"):
        # Backward compatibility: legacy province_code links remain adm:{code}.
        data["admin_id"]=f"adm:{data['province_code']}"
    missing=[k for k in meta["required"] if data.get(k) is None or (isinstance(data.get(k),str) and not data.get(k).strip())]
    if missing: raise ValueError("Thiếu trường bắt buộc: "+", ".join(missing))
    data.setdefault("status","ACTIVE")
    data["updated_at"]=now()
    return data

def lineage_for(kind, record_id, *, source, source_type="manual", confidence="UNASSESSED", version="1.0.0", license=""):
    return validate("lineage", {"lineage_id":f"lin:{kind}:{record_id}","record_ref":f"{kind}:{record_id}","source":source,"source_type":source_type,"collected_at":now(),"confidence":confidence,"version":version,"license":license,"status":"ACTIVE"})

def index_records(records: Iterable[Dict[str,Any]], kind: str):
    field=ID_FIELDS[kind]
    return {str(r.get(field)):r for r in records if r.get(field)}

def resolve_context(records_by_kind: Dict[str,List[Dict[str,Any]]], *, journey_id=None, destination_id=None, admin_id=None):
    """Resolve a connected context graph. Returns only linked records, never guessed links."""
    out={k:[] for k in COLLECTIONS}
    idx={k:index_records(records_by_kind.get(k,[]),k) for k in COLLECTIONS}
    j=idx["journeys"].get(journey_id) if journey_id else None
    if j:
        out["journeys"]=[j]
        destination_ids=[str(x) for x in j.get("destination_ids",[]) ]
    else:
        destination_ids=[str(destination_id)] if destination_id else []
    destinations=[idx["destinations"][x] for x in destination_ids if x in idx["destinations"]]
    if admin_id:
        direct_admin_ids=[str(admin_id)]
    else:
        direct_admin_ids=list(dict.fromkeys(
            str(d.get("admin_id")) for d in destinations if d.get("admin_id")
        ))
    # Expand only explicit parent_admin_id links. Never infer a parent from a
    # name, alias, coordinate, or province text.
    admin_ids=[]
    pending=list(direct_admin_ids)
    while pending:
        current=pending.pop(0)
        if current in admin_ids:
            continue
        admin_ids.append(current)
        record=idx["administrative"].get(current)
        parent=record.get("parent_admin_id") if record else None
        if parent and str(parent) not in admin_ids:
            pending.append(str(parent))
    admins=[idx["administrative"][x] for x in admin_ids if x in idx["administrative"]]
    # Present parent units before child units while preserving stable IDs.
    level_order={"province":0,"district":1,"commune":2,"special_zone":2}
    admins.sort(key=lambda r:(level_order.get(str(r.get("admin_level") or "province"),1),str(r.get("code") or "")))
    out["destinations"]=destinations; out["administrative"]=admins
    destset=set(destination_ids); adminset=set(admin_ids)
    out["knowledge"]=[r for r in records_by_kind.get("knowledge",[]) if str(r.get("destination_id")) in destset or str(r.get("admin_id")) in adminset]
    out["experiences"]=[r for r in records_by_kind.get("experiences",[]) if str(r.get("destination_id")) in destset or str(r.get("admin_id")) in adminset]
    out["weather_risk"]=[r for r in records_by_kind.get("weather_risk",[]) if str(r.get("destination_id")) in destset or str(r.get("admin_id")) in adminset]
    out["market"]=[r for r in records_by_kind.get("market",[]) if str(r.get("destination_id")) in destset or str(r.get("admin_id")) in adminset or str(r.get("admin_id"))=="GLOBAL"]
    refs={f"{k}:{r.get(ID_FIELDS[k])}" for k,rows in out.items() for r in rows if r.get(ID_FIELDS[k]) and k!="lineage"}
    out["lineage"]=[r for r in records_by_kind.get("lineage",[]) if str(r.get("record_ref")) in refs]
    return out

class LearningPipeline:
    """Candidate -> validated -> reviewed -> published; never auto-publishes."""
    VERSION="2.0.0-linked"
    def ingest(self, *, kind, payload, source, source_type="external"):
        record=validate(kind,payload)
        rid=record.get(ID_FIELDS[kind],"candidate")
        return {"status":"CANDIDATE","kind":kind,"record":record,"lineage":lineage_for(kind,rid,source=source,source_type=source_type,version=self.VERSION)}
    def validate(self, item):
        issues=[]
        if not item.get("lineage",{}).get("source"): issues.append("MISSING_SOURCE")
        if kind_requires_provenance(item.get("kind")) and not item.get("lineage",{}).get("source"): issues.append("MISSING_PROVENANCE")
        item["status"]="VALIDATED" if not issues else "REJECTED"; item["issues"]=issues; return item
    def review(self,item,approved=False,reviewer=""):
        item["reviewed_by"]=reviewer; item["reviewed_at"]=now(); item["status"]="PUBLISHED" if approved else "REJECTED"; return item



def graph_integrity_report(records_by_kind: Dict[str, List[Dict[str, Any]]]) -> Dict[str, Any]:
    """Return deterministic integrity diagnostics for the linked 8-domain seed graph."""
    counts = {k: len(records_by_kind.get(k, [])) for k in COLLECTIONS}
    issues: List[Dict[str, Any]] = []

    indexes = {}
    for kind in COLLECTIONS:
        field = ID_FIELDS[kind]
        indexes[kind] = {}
        for row in records_by_kind.get(kind, []):
            rid = row.get(field)
            if not rid:
                issues.append({"kind": kind, "type": "MISSING_ID"})
                continue
            key = str(rid)
            if key in indexes[kind]:
                issues.append({"kind": kind, "type": "DUPLICATE_ID", "id": key})
            indexes[kind][key] = row

    def require_ref(kind: str, row: Dict[str, Any], field: str, target: str):
        value = row.get(field)
        if value is not None and str(value) not in indexes[target]:
            issues.append({"kind": kind, "type": "BROKEN_REFERENCE", "field": field, "value": str(value), "target": target})

    for row in records_by_kind.get("administrative", []):
        require_ref("administrative", row, "parent_admin_id", "administrative")
        for field in ("predecessor_admin_ids", "successor_admin_ids"):
            for value in row.get(field, []) or []:
                if str(value) not in indexes["administrative"]:
                    issues.append({"kind":"administrative","type":"BROKEN_REFERENCE","field":field,"value":str(value),"target":"administrative"})
        for relation in row.get("relations", []) or []:
            if not isinstance(relation, dict):
                issues.append({"kind":"administrative","type":"INVALID_RELATION"})
                continue
            target=relation.get("target_admin_id")
            if target and str(target) not in indexes["administrative"]:
                issues.append({"kind":"administrative","type":"BROKEN_REFERENCE","field":"relations.target_admin_id","value":str(target),"target":"administrative"})
    for row in records_by_kind.get("destinations", []):
        require_ref("destinations", row, "admin_id", "administrative")
    for kind in ("knowledge", "experiences", "weather_risk", "market"):
        for row in records_by_kind.get(kind, []):
            # These are independent optional links. Validate both when present;
            # checking admin_id only when destination_id is absent can hide a
            # stale administrative parent on an otherwise valid destination row.
            if row.get("destination_id"):
                require_ref(kind, row, "destination_id", "destinations")
            if row.get("admin_id"):
                require_ref(kind, row, "admin_id", "administrative")
    for row in records_by_kind.get("journeys", []):
        for destination_id in row.get("destination_ids", []) or []:
            if str(destination_id) not in indexes["destinations"]:
                issues.append({"kind": "journeys", "type": "BROKEN_REFERENCE", "field": "destination_ids", "value": str(destination_id), "target": "destinations"})
    for row in records_by_kind.get("lineage", []):
        ref = str(row.get("record_ref", ""))
        if ref and ":" in ref:
            target, record_id = ref.split(":", 1)
            if target in ID_FIELDS and record_id not in indexes[target]:
                issues.append({"kind": "lineage", "type": "BROKEN_RECORD_REF", "record_ref": ref, "target": target})
        elif ref:
            issues.append({"kind": "lineage", "type": "INVALID_RECORD_REF", "record_ref": ref})

    linked_ids = {
        f"{kind}:{row.get(ID_FIELDS[kind])}"
        for kind in COLLECTIONS if kind != "lineage"
        for row in records_by_kind.get(kind, [])
        if row.get(ID_FIELDS[kind])
    }
    lineage_refs = {str(row.get("record_ref")) for row in records_by_kind.get("lineage", []) if row.get("record_ref")}
    missing_lineage = sorted(linked_ids - lineage_refs)
    for ref in missing_lineage:
        issues.append({"kind": "lineage", "type": "MISSING_LINEAGE", "record_ref": ref})

    return {
        "ok": not issues,
        "counts": counts,
        "issues": issues,
        "duplicate_ids": sum(1 for x in issues if x["type"] == "DUPLICATE_ID"),
        "broken_references": sum(1 for x in issues if x["type"] in {"BROKEN_REFERENCE", "BROKEN_RECORD_REF", "INVALID_RECORD_REF"}),
        "missing_lineage": len(missing_lineage),
    }

def kind_requires_provenance(kind): return kind in {"administrative","knowledge","experiences","weather_risk","market","lineage"}
