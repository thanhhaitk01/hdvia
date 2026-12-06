"""HDVIA Data Core integration bridge.

The eight warehouses remain the system of record. This layer only resolves
relationships and builds module-ready context; it does not duplicate warehouse data.
"""
from __future__ import annotations
import json
import re
import unicodedata
from typing import Any, Dict, Iterable, List
from data_core import COLLECTIONS, ID_FIELDS, resolve_context

class DataCoreBridge:
    VERSION = "2.4.2.3"

    def __init__(self, db_factory):
        self.db_factory = db_factory

    @staticmethod
    def _merge_compatible_duplicate(existing: Dict[str, Any], candidate: Dict[str, Any]):
        """Merge duplicate IDs only when all overlapping non-empty facts agree."""
        merged=dict(existing)
        empty=(None,"",[],{})
        for key,value in candidate.items():
            current=merged.get(key)
            if current not in empty and value not in empty and current!=value:
                return None
            if current in empty and value not in empty:
                merged[key]=value
        return merged

    def load_active(self) -> Dict[str, List[Dict[str, Any]]]:
        """Load only core-shaped records; safely collapse exact/partial duplicate rows in memory."""
        c = self.db_factory()
        try:
            result={}
            for kind in COLLECTIONS:
                field=ID_FIELDS[kind]
                rows=c.execute(
                    "SELECT payload_json FROM warehouse_records "
                    "WHERE kind=? AND status IN ('PUBLISHED','ACTIVE') ORDER BY id",
                    (kind,)).fetchall()
                by_id={}
                unresolved=[]
                for row in rows:
                    payload=json.loads(row["payload_json"])
                    record_id=str(payload.get(field) or "")
                    # Legacy compatibility rows share the table but are not Core records.
                    if not record_id:
                        continue
                    if record_id not in by_id:
                        by_id[record_id]=payload
                        continue
                    merged=self._merge_compatible_duplicate(by_id[record_id],payload)
                    if merged is None:
                        # Conflicting duplicate facts remain visible for review; never guess.
                        unresolved.append(payload)
                    else:
                        by_id[record_id]=merged
                result[kind]=list(by_id.values())+unresolved
            return result
        finally:
            c.close()

    @staticmethod
    def _norm(value: str) -> str:
        value = unicodedata.normalize("NFKD", str(value or "").strip().casefold())
        value = "".join(ch for ch in value if not unicodedata.combining(ch))
        value = value.replace("đ", "d")
        return re.sub(r"[^a-z0-9]+", " ", value).strip()

    def resolve_destination_ids(self, places: Iterable[Dict[str, Any]], records=None) -> List[str]:
        records = records or self.load_active()
        destinations = records.get("destinations", [])
        # Aliases can collide after administrative boundary changes. Never let
        # iteration order silently choose one destination for an ambiguous name.
        candidates: Dict[str, set[str]] = {}
        for d in destinations:
            did = d.get("destination_id")
            if not did:
                continue
            for value in [d.get("name"), d.get("slug"), *(d.get("aliases") or [])]:
                key = self._norm(value)
                if key:
                    candidates.setdefault(key, set()).add(str(did))
        lookup = {key: next(iter(ids)) for key, ids in candidates.items() if len(ids) == 1}
        ids=[]
        for p in places or []:
            key=self._norm(p.get("name"))
            did=lookup.get(key)
            if did and did not in ids:
                ids.append(did)
        return ids

    def resolve_admin_ids(self, places: Iterable[Dict[str, Any]], records=None) -> List[str]:
        """Resolve exact commune names; repeated names require an explicit province hint."""
        records = records or self.load_active()
        admins = records.get("administrative", [])
        lookup: Dict[str, List[Dict[str, Any]]] = {}
        for row in admins:
            aid = row.get("admin_id")
            if not aid or str(row.get("admin_level") or "") not in {"commune", "special_zone"}:
                continue
            for value in [row.get("name"), row.get("slug"), *(row.get("aliases") or [])]:
                key = self._norm(value)
                if key:
                    lookup.setdefault(key, []).append(row)
        resolved=[]
        for place in places or []:
            key=self._norm(place.get("name") or place.get("place"))
            candidates=list(lookup.get(key, []))
            if len(candidates)>1:
                province_code=str(place.get("province_code") or place.get("ma_tinh") or "")
                province_hint=self._norm(place.get("province_name") or place.get("province") or place.get("ten_tinh"))
                if province_code:
                    candidates=[r for r in candidates if str(r.get("province_code") or "")==province_code]
                elif province_hint:
                    candidates=[r for r in candidates if self._norm(r.get("province_name"))==province_hint]
            if len(candidates)==1:
                aid=str(candidates[0].get("admin_id"))
                if aid and aid not in resolved:
                    resolved.append(aid)
        return resolved

    def journey_context(self, journey_result: Dict[str, Any]) -> Dict[str, Any]:
        records=self.load_active()
        places=journey_result.get("places") or []
        destination_ids=self.resolve_destination_ids(places, records)
        administrative_ids=self.resolve_admin_ids(places, records)
        graph={k:[] for k in COLLECTIONS}
        anchors=[]
        if destination_ids:
            for did in destination_ids:
                anchors.append(resolve_context(records,destination_id=did,admin_ids=administrative_ids))
        elif administrative_ids:
            anchors.append(resolve_context(records,admin_ids=administrative_ids))
        for anchor in anchors:
            for kind in COLLECTIONS:
                field=ID_FIELDS[kind]
                for row in anchor[kind]:
                    rid=row.get(field)
                    if rid and not any(existing.get(field)==rid for existing in graph[kind]):
                        graph[kind].append(row)
        return {
            "version": self.VERSION,
            "destination_ids": destination_ids,
            "administrative_ids": administrative_ids,
            "graph": graph,
            "counts": {k:len(v) for k,v in graph.items()},
        }

    def enrich_journey(self, journey_result: Dict[str, Any]) -> Dict[str, Any]:
        result=dict(journey_result)
        context=self.journey_context(result)
        result["data_core"]={
            "version": context["version"],
            "destination_ids": context["destination_ids"],
            "administrative_ids": context["administrative_ids"],
            "counts": context["counts"],
            "linked": bool(context["destination_ids"] or context["administrative_ids"]),
        }
        # Keep full graph available to AI modules without changing the existing
        # Journey UI contract. The graph is additive and read-only.
        result["data_context"]=context["graph"]
        return result
