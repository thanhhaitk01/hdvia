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

def seed():
    """Load the linked seed and add explicit catalog references/data-gap nodes.

    Catalog references are labelled REFERENCE; missing experience/market data is
    represented as CANDIDATE gap records, never as invented verified facts.
    """
    data=load(SEED,{k:[] for k in COLLECTIONS})
    for kind in COLLECTIONS:
        data.setdefault(kind,[])
    try:
        from destination_catalog import DESTINATIONS
    except Exception:
        return data

    def key(value):
        return " ".join(str(value or "").casefold().split())

    admin_lookup={}
    for admin in data.get("administrative",[]):
        aid=admin.get("admin_id")
        for alias in [admin.get("name"),admin.get("slug"),*(admin.get("aliases") or [])]:
            if alias and aid:
                admin_lookup[key(alias)]=aid

    admin_by_id={str(x.get("admin_id")):x for x in data.get("administrative",[]) if x.get("admin_id")}
    # Named tourism hubs are mapped to their current 34-province administrative parent.
    special_admin={
        "Bản Giốc":"adm:04","Pác Bó":"adm:04","Đồng Văn":"adm:08",
        "Cố đô Hoa Lư":"adm:37","Chợ nổi Cái Răng":"adm:92",
        "Tháp Bà Ponagar":"adm:56","Cát Bà":"adm:31",
    }
    for place, aid in special_admin.items():
        admin_lookup[key(place)]=aid
    existing_dest={str(x.get("destination_id")):x for x in data["destinations"] if x.get("destination_id")}
    existing_by_name={key(x.get("name")):x for x in data["destinations"] if x.get("name")}
    def has_child(kind,did):
        return any(str(x.get("destination_id") or "")==str(did) for x in data[kind])
    def add_lineage(kind,rid,source,source_type,confidence):
        ref=f"{kind}:{rid}"
        if any(str(x.get("record_ref"))==ref for x in data["lineage"]):
            return
        data["lineage"].append({
            "lineage_id":f"lin:{kind}:{rid}","record_ref":ref,"source":source,
            "source_type":source_type,"collected_at":now(),"version":"2.4.2.3-linked",
            "confidence":confidence,"license":"INTERNAL_SEED","status":"ACTIVE",
        })

    for item in DESTINATIONS:
        slug=str(item.get("slug") or "").strip()
        name=str(item.get("name") or "").strip()
        if not slug or not name:
            continue
        did=f"dst:{slug}"
        destination=existing_dest.get(did) or existing_by_name.get(key(name))
        admin_id=admin_lookup.get(key(name))
        if not admin_id:
            candidates=[(alias,aid) for alias,aid in admin_lookup.items() if alias and (alias in key(name) or key(name) in alias)]
            if candidates:
                admin_id=max(candidates,key=lambda pair:len(pair[0]))[1]
        province=admin_by_id.get(str(admin_id)) if admin_id else None
        province_code=str(province.get("code")) if province and province.get("code") else ""
        if not destination:
            destination={
                "destination_id":did,"slug":slug,"name":name,
                "admin_id":admin_id or "","province_code":province_code,
                "type":item.get("type") or "điểm đến",
                "overview":item.get("overview") or "",
                "region":item.get("region") or "",
                "lat":item.get("lat"),"lon":item.get("lon"),
                "source":"HDVIA Destination Catalog",
                "confidence":"REFERENCE","status":"REFERENCE",
            }
            data["destinations"].append(destination)
            existing_dest[did]=destination
            existing_by_name[key(name)]=destination
            add_lineage("destinations",destination["destination_id"],"HDVIA Destination Catalog","curated_catalog","REFERENCE")
        else:
            did=str(destination.get("destination_id") or did)
            admin_id=destination.get("admin_id") or admin_id
            if admin_id and not destination.get("admin_id"):
                destination["admin_id"]=admin_id
            if province_code and not destination.get("province_code"):
                destination["province_code"]=province_code
            for field in ("region","lat","lon","highlights","history","culture","food","best_for"):
                if not destination.get(field) and item.get(field):
                    destination[field]=item[field]

        if not has_child("knowledge",did):
            details=[
                str(item.get("overview") or "").strip(),
                ("Lịch sử: "+str(item.get("history"))) if item.get("history") else "",
                ("Văn hóa: "+str(item.get("culture"))) if item.get("culture") else "",
                ("Ẩm thực: "+str(item.get("food"))) if item.get("food") else "",
            ]
            content=" ".join(x for x in details if x)
            if content:
                rid=f"kn:{slug}-catalog-reference"
                data["knowledge"].append({
                    "knowledge_id":rid,"destination_id":did,"admin_id":admin_id,
                    "title":f"{name} – hồ sơ điểm đến tham khảo","place":name,
                    "topic":"tổng quan","content":content,
                    "source":"HDVIA Destination Catalog","confidence":"REFERENCE","status":"REFERENCE",
                })
                add_lineage("knowledge",rid,"HDVIA Destination Catalog","curated_catalog","REFERENCE")

        if not has_child("experiences",did):
            rid=f"exp:{slug}-coverage-gap"
            data["experiences"].append({
                "experience_id":rid,"destination_id":did,"admin_id":admin_id,
                "title":f"{name} – dữ liệu kinh nghiệm HDV cần bổ sung","place":name,
                "season":"chưa xác định","risk_level":"UNKNOWN",
                "content":"Chưa có hồ sơ kinh nghiệm HDV đủ căn cứ cho điểm đến này. Cần bổ sung trải nghiệm thực tế và rà soát điều kiện vận hành trước khi tư vấn.",
                "source":"HDVIA Coverage Gap Registry","confidence":"UNASSESSED","status":"CANDIDATE",
            })
            add_lineage("experiences",rid,"HDVIA Coverage Gap Registry","coverage_gap","UNASSESSED")

        if not has_child("market",did):
            rid=f"mkt:{slug}-coverage-gap"
            data["market"].append({
                "market_id":rid,"destination_id":did,"admin_id":admin_id,
                "segment":"UNASSESSED","market":"Chưa xác định","season":"chưa xác định",
                "insight":"Chưa có dữ liệu thị trường đã xác minh cho điểm đến này; cần khảo sát hoặc bổ sung thống kê có nguồn trước khi đưa ra nhận định về nhu cầu.",
                "demand_signal":"DATA_GAP","source":"HDVIA Coverage Gap Registry",
                "confidence":"UNASSESSED","status":"CANDIDATE",
            })
            add_lineage("market",rid,"HDVIA Coverage Gap Registry","coverage_gap","UNASSESSED")

    return data

def validate(kind: str, payload: Dict[str,Any]) -> Dict[str,Any]:
    if kind not in COLLECTIONS: raise ValueError("Kho dữ liệu không hợp lệ")
    meta=schema()["collections"][kind]
    data={str(k):v for k,v in payload.items() if str(k) not in {"csrf_token","kind"}}
    # Backward-compatible IDs: old callers may omit IDs; the linked core assigns
    # deterministic IDs from the natural key before validation.
    id_field=ID_FIELDS[kind]
    if not data.get(id_field):
        natural=(data.get("slug") or data.get("title") or data.get("name") or data.get("record_ref") or data.get("location_code") or "record")
        import re
        slug=re.sub(r"[^a-z0-9]+","-",str(natural).lower()).strip("-") or "record"
        prefix={"administrative":"adm","destinations":"dst","knowledge":"kn","experiences":"exp","weather_risk":"risk","journeys":"jny","market":"mkt","lineage":"lin"}[kind]
        data[id_field]=f"{prefix}:{slug}"
    if kind in {"destinations","knowledge","experiences","weather_risk","market"} and not data.get("admin_id") and data.get("province_code"):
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
    if admin_id: admin_ids=[str(admin_id)]
    else: admin_ids=sorted({str(d.get("admin_id")) for d in destinations if d.get("admin_id")})
    admins=[idx["administrative"][x] for x in admin_ids if x in idx["administrative"]]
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

    for row in records_by_kind.get("destinations", []):
        require_ref("destinations", row, "admin_id", "administrative")
    for kind in ("knowledge", "experiences", "weather_risk", "market"):
        for row in records_by_kind.get(kind, []):
            if row.get("destination_id"):
                require_ref(kind, row, "destination_id", "destinations")
            elif row.get("admin_id"):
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
