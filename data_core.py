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
COMMUNE_CATALOG=os.path.join(ROOT,"commune_catalog_2026.json")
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
    """Explicit legacy graph rehearsal, not the 1.0 application bootstrap.

    The packaged 1.0 seed is empty. A supplied, complete parent graph is
    required before any verified commune catalog can be materialized.
    """
    data=load(SEED,{k:[] for k in COLLECTIONS})
    if (not isinstance(data,dict) or set(data)!=set(COLLECTIONS)
            or any(not isinstance(rows,list) for rows in data.values())):
        raise ValueError("Invalid linked warehouse seed")
    if not os.path.exists(COMMUNE_CATALOG):
        return data
    catalog=load(COMMUNE_CATALOG,None)
    if not isinstance(catalog,dict):
        raise ValueError("Danh mục xã/phường/đặc khu bị thiếu hoặc không đọc được")
    # A non-official snapshot is retained for audit only. Never seed it into runtime
    # until every row has been reconciled against the official NSO list.
    if catalog.get("verification_status") != "OFFICIAL_VERIFIED":
        return data
    units=catalog.get("units")
    expected=int(catalog.get("count") or 0)
    if not isinstance(units,list) or expected!=3321 or len(units)!=expected:
        raise ValueError("Danh mục cấp xã không đủ 3.321 bản ghi theo hợp đồng dữ liệu")
    administrative=data.setdefault("administrative",[])
    province_by_code={str(r.get("code")):r for r in administrative if len(str(r.get("code") or ""))==2}
    if (len(province_by_code)!=34
            or any(not row.get("admin_id") or row["admin_id"]!="adm:"+code
                   for code,row in province_by_code.items())):
        raise ValueError("Explicit complete province graph required")
    existing_by_id={str(r.get("admin_id")):r for r in administrative if r.get("admin_id")}
    seen=set()
    type_counts={}
    new_records=[]
    new_lineage=[]
    source_ref=str(catalog.get("official_source_url") or "")+"; "+str(catalog.get("dataset_source_url") or "")
    snapshot=str(catalog.get("data_as_of") or "")
    updated=str(catalog.get("built_at") or "2026-11-02")+"T00:00:00Z"
    for unit in units:
        code=str(unit.get("code") or "")
        name=str(unit.get("name") or "").strip()
        province_code=str(unit.get("province_code") or "")
        province_name=str(unit.get("province_name") or "").strip()
        unit_type=str(unit.get("type") or "").strip().lower()
        if len(code)!=5 or not code.isdigit() or code in seen or not name:
            raise ValueError("Mã/tên đơn vị cấp xã bị thiếu, sai định dạng hoặc trùng")
        parent=province_by_code.get(province_code)
        if not parent:
            raise ValueError("Đơn vị cấp xã tham chiếu tỉnh không tồn tại: "+province_code)
        if unit_type not in {"xã","phường","đặc khu"}:
            raise ValueError("Loại đơn vị cấp xã không hợp lệ: "+unit_type)
        seen.add(code)
        type_counts[unit_type]=type_counts.get(unit_type,0)+1
        admin_id="adm:"+code
        record={
            "admin_id":admin_id,"code":code,"slug":"xa-"+code,"name":name,"type":unit_type,
            "admin_level":"commune","region":parent.get("region") or "Việt Nam",
            "province_code":province_code,"province_name":province_name or parent.get("name"),
            "parent_admin_id":parent.get("admin_id"),"parent_code":province_code,
            "aliases":[],"formed_from":[],"predecessor_admin_ids":[],"successor_admin_ids":[],
            "relations":[],"effective_from":"2025-07-01","effective_date_basis":"national_reorganization_2025-07-01",
            "reference_as_of":snapshot,"status":"ACTIVE","verification_status":"ROW_LEVEL_LEGAL_REVIEW_PENDING",
            "evidence_status":"SOURCE_COMPILED_REFERENCE","source":source_ref,"updated_at":updated
        }
        prior=existing_by_id.get(admin_id)
        if prior:
            if str(prior.get("name"))!=name or str(prior.get("parent_admin_id") or "")!=str(record["parent_admin_id"]):
                raise ValueError("Mã đơn vị cấp xã xung đột với bản ghi đã có: "+code)
        else:
            new_records.append(record)
        new_lineage.append({
            "lineage_id":"lin:administrative:"+admin_id,
            "record_ref":"administrative:"+admin_id,
            "source":source_ref,"source_type":"OFFICIAL_INDEX_PLUS_CC_BY_4_REFERENCE",
            "collected_at":updated,"version":str(catalog.get("version") or "2026-09-20"),
            "confidence":"SOURCE_COMPILED_REFERENCE","license":str(catalog.get("license") or "CC BY 4.0"),
            "status":"ACTIVE","notes":"Chỉ lưu mã, tên, loại và tỉnh trực thuộc; không nhập nội dung mô tả."
        })
    if len(seen)!=expected or type_counts!={"xã":2599,"phường":709,"đặc khu":13}:
        raise ValueError("Tổng số hoặc cơ cấu loại đơn vị cấp xã không khớp danh mục đã kiểm tra")
    administrative.extend(new_records)
    lineage=data.setdefault("lineage",[])
    lineage_ids={str(r.get("lineage_id")) for r in lineage if r.get("lineage_id")}
    lineage.extend(r for r in new_lineage if r["lineage_id"] not in lineage_ids)
    return data

def _admin_parent_mismatch(row, parent=None):
    """Check declared codes without inferring a parent from names or dates.

    Only legacy adm:<digits> IDs expose a plain code. For opaque or temporal
    IDs, compare against the actual target when the graph is available.
    Historical districts are immediate parents, not province codes.
    """
    target = str(row.get("parent_admin_id") or "")
    if not target:
        return False
    if target == str(row.get("admin_id")):
        return True
    parent = parent or {}
    suffix = target.removeprefix("adm:")
    id_code = suffix if target.startswith("adm:") and suffix.isdigit() else ""
    code = str(parent.get("code") or "").strip() or id_code
    parent_code = str(row.get("parent_code") or "").strip()
    if code and ((id_code and code != id_code) or (parent_code and code != parent_code)):
        return True
    level = str(parent.get("admin_level") or parent.get("level") or "").strip().casefold()
    child_level = str(row.get("admin_level") or row.get("level") or "").strip().casefold()
    if child_level in {"commune", "special_zone", "district"} and (
            level in {"commune", "special_zone"} or len(id_code) == 5):
        return True
    province = str(row.get("province_code") or "").strip()
    if level == "district":
        if len(id_code) == 2:
            return True
        expected = str(parent.get("province_code") or "").strip()
    elif level in {"province", "provincial"} or len(code) == 2:
        expected = code
    else:
        return False
    return bool(province and expected and province != expected)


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
    if kind == "administrative" and _admin_parent_mismatch(data):
        raise ValueError("Liên kết hành chính không khớp: parent_admin_id")
    data.setdefault("status","ACTIVE")
    data["updated_at"]=now()
    return data

def lineage_for(kind, record_id, *, source, source_type="manual", confidence="UNASSESSED", version="1.0.0", license=""):
    return validate("lineage", {"lineage_id":f"lin:{kind}:{record_id}","record_ref":f"{kind}:{record_id}","source":source,"source_type":source_type,"collected_at":now(),"confidence":confidence,"version":version,"license":license,"status":"ACTIVE"})

def index_records(records: Iterable[Dict[str,Any]], kind: str):
    field=ID_FIELDS[kind]
    return {str(r.get(field)):r for r in records if r.get(field)}

def resolve_context(records_by_kind: Dict[str,List[Dict[str,Any]]], *, journey_id=None, destination_id=None, admin_id=None, admin_ids=None):
    """Resolve exact administrative and destination links without expanding sibling destinations."""
    out={k:[] for k in COLLECTIONS}
    idx={k:index_records(records_by_kind.get(k,[]),k) for k in COLLECTIONS}
    j=idx["journeys"].get(journey_id) if journey_id else None
    if j:
        out["journeys"]=[j]
        destination_ids=[str(x) for x in j.get("destination_ids",[])]
    else:
        destination_ids=[str(destination_id)] if destination_id else []
    destinations=[idx["destinations"][x] for x in destination_ids if x in idx["destinations"]]
    explicit_admin_ids={str(x) for x in (admin_ids or []) if x}
    if admin_id:
        explicit_admin_ids.add(str(admin_id))
    # Destination-linked communes are direct context; province-linked destinations
    # are parent context only. Never expand every sibling destination in that province.
    destination_admin_ids=set()
    parent_admin_ids=set()
    for destination in destinations:
        aid=str(destination.get("admin_id") or "")
        admin=idx["administrative"].get(aid)
        if not aid:
            continue
        if admin and str(admin.get("admin_level") or "") in {"commune","special_zone"}:
            destination_admin_ids.add(aid)
        else:
            parent_admin_ids.add(aid)
    for aid in explicit_admin_ids|destination_admin_ids:
        admin=idx["administrative"].get(aid)
        parent_id=admin.get("parent_admin_id") if admin else None
        if parent_id:
            parent = idx["administrative"].get(str(parent_id))
            if parent is not None and not _admin_parent_mismatch(admin, parent):
                parent_admin_ids.add(str(parent_id))
            else:
                # Keep direct facts, but never propagate an untrusted parent
                # into the journey graph or alter the stored source row.
                idx["administrative"][aid] = {
                    k: v for k, v in admin.items() if k not in {"parent_admin_id", "parent_code"}
                }
    parent_admin_ids.difference_update(explicit_admin_ids|destination_admin_ids)
    direct_admin_ids=explicit_admin_ids|destination_admin_ids
    all_admin_ids=direct_admin_ids|parent_admin_ids
    admins=[idx["administrative"][aid] for aid in sorted(all_admin_ids) if aid in idx["administrative"]]
    level_order={"province":0,"district":1,"commune":2,"special_zone":2}
    admins.sort(key=lambda row:(level_order.get(str(row.get("admin_level") or "province"),1),str(row.get("code") or "")))
    out["destinations"]=destinations
    out["administrative"]=admins
    destset=set(destination_ids)
    # Parent-level records remain available but are explicitly marked as context.
    def scoped_records(kind):
        selected=[]
        for row in records_by_kind.get(kind,[]):
            admin_ref=str(row.get("admin_id") or "")
            destination_ref=str(row.get("destination_id") or "")
            if destination_ref:
                if destination_ref not in destset:
                    continue
                scope="destination_context"
            elif admin_ref in direct_admin_ids:
                scope="direct_admin"
            elif admin_ref in parent_admin_ids:
                scope="parent_admin_context"
            elif kind=="market" and admin_ref=="GLOBAL":
                scope="global_context"
            else:
                continue
            item=dict(row)
            item["_context_scope"]=scope
            selected.append(item)
        return selected
    out["knowledge"]=scoped_records("knowledge")
    out["experiences"]=scoped_records("experiences")
    out["weather_risk"]=scoped_records("weather_risk")
    out["market"]=scoped_records("market")
    refs={f"{kind}:{row.get(ID_FIELDS[kind])}" for kind,rows in out.items() for row in rows if row.get(ID_FIELDS[kind]) and kind!="lineage"}
    out["lineage"]=[row for row in records_by_kind.get("lineage",[]) if str(row.get("record_ref")) in refs]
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
        parent_id = row.get("parent_admin_id")
        parent = indexes["administrative"].get(str(parent_id))
        if parent is not None and _admin_parent_mismatch(row, parent):
            issues.append({"kind": "administrative", "type": "ADMIN_PARENT_MISMATCH",
                           "id": row.get("admin_id"), "field": "parent_admin_id",
                           "value": str(parent_id), "target": "administrative"})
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
        "broken_references": sum(1 for x in issues if x["type"] in {"BROKEN_REFERENCE", "BROKEN_RECORD_REF", "INVALID_RECORD_REF", "ADMIN_PARENT_MISMATCH"}),
        "missing_lineage": len(missing_lineage),
    }

def kind_requires_provenance(kind): return kind in {"administrative","knowledge","experiences","weather_risk","market","lineage"}
