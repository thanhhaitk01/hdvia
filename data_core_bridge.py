"""HDVIA Data Core integration bridge.

The eight warehouses remain the system of record. This layer only resolves
relationships and builds module-ready context; it does not duplicate warehouse data.
"""
from __future__ import annotations
import json
import re
from typing import Any, Dict, Iterable, List
from data_core import COLLECTIONS, ID_FIELDS, resolve_context

class DataCoreBridge:
    VERSION = "2.4.2.3"

    def __init__(self, db_factory):
        self.db_factory = db_factory

    def load_active(self) -> Dict[str, List[Dict[str, Any]]]:
        c = self.db_factory()
        try:
            return {
                kind: [json.loads(row["payload_json"])
                       for row in c.execute(
                           "SELECT payload_json FROM warehouse_records "
                           "WHERE kind=? AND status IN ('PUBLISHED','ACTIVE') ORDER BY id",
                           (kind,)).fetchall()]
                for kind in COLLECTIONS
            }
        finally:
            c.close()

    @staticmethod
    def _norm(value: str) -> str:
        value = str(value or "").strip().lower()
        value = re.sub(r"[àáạảãâầấậẩẫăằắặẳẵ]", "a", value)
        value = re.sub(r"[èéẹẻẽêềếệểễ]", "e", value)
        value = re.sub(r"[ìíịỉĩ]", "i", value)
        value = re.sub(r"[òóọỏõôồốộổỗơờớợởỡ]", "o", value)
        value = re.sub(r"[ùúụủũưừứựửữ]", "u", value)
        value = re.sub(r"[ỳýỵỷỹ]", "y", value)
        value = value.replace("đ", "d")
        return re.sub(r"[^a-z0-9]+", " ", value).strip()

    def resolve_destination_ids(self, places: Iterable[Dict[str, Any]], records=None) -> List[str]:
        """Resolve exact destination names; ambiguous aliases require parent context."""
        records = records or self.load_active()
        destinations = records.get("destinations", [])
        lookup: Dict[str, Dict[str, Dict[str, Any]]] = {}
        for destination in destinations:
            destination_id = destination.get("destination_id")
            if not destination_id:
                continue
            for value in [destination.get("name"), destination.get("slug"), *(destination.get("aliases") or [])]:
                key = self._norm(value)
                if key:
                    lookup.setdefault(key, {})[str(destination_id)] = destination
        resolved = []
        for place in places or []:
            key = self._norm(place.get("name") or place.get("place"))
            candidates = list(lookup.get(key, {}).values())
            province_code = str(place.get("province_code") or place.get("ma_tinh") or "")
            province_hint = self._norm(
                place.get("province_name") or place.get("province") or place.get("ten_tinh")
            )
            if province_code:
                candidates = [
                    row for row in candidates
                    if str(row.get("province_code") or "") == province_code
                ]
            if province_hint:
                candidates = [
                    row for row in candidates
                    if self._norm(row.get("province_name") or row.get("province")) == province_hint
                ]
            if len(candidates) == 1:
                destination_id = str(candidates[0].get("destination_id"))
                if destination_id and destination_id not in resolved:
                    resolved.append(destination_id)
        return resolved

    def resolve_admin_ids(self, places: Iterable[Dict[str, Any]], records=None) -> List[str]:
        """Resolve exact administrative names; ambiguous names require a province hint."""
        records = records or self.load_active()
        admins = records.get("administrative", [])
        lookup: Dict[str, Dict[str, Dict[str, Any]]] = {}
        for row in admins:
            admin_id = row.get("admin_id")
            if not admin_id:
                continue
            for value in [row.get("name"), row.get("slug"), *(row.get("aliases") or [])]:
                key = self._norm(value)
                if key:
                    lookup.setdefault(key, {})[str(admin_id)] = row
        resolved = []
        for place in places or []:
            key = self._norm(place.get("name") or place.get("place"))
            candidates = list(lookup.get(key, {}).values())
            # Apply supplied parent hints even when the name currently has a
            # single match. Conflicting context must never silently resolve.
            province_code = str(place.get("province_code") or place.get("ma_tinh") or "")
            province_hint = self._norm(
                place.get("province_name") or place.get("province") or place.get("ten_tinh")
            )
            if province_code:
                candidates = [
                    row for row in candidates
                    if str(row.get("province_code") or "") == province_code
                ]
            if province_hint:
                candidates = [
                    row for row in candidates
                    if self._norm(row.get("province_name")) == province_hint
                ]
            if len(candidates) == 1:
                admin_id = str(candidates[0].get("admin_id"))
                if admin_id and admin_id not in resolved:
                    resolved.append(admin_id)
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
