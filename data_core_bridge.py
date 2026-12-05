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

    def journey_context(self, journey_result: Dict[str, Any]) -> Dict[str, Any]:
        records=self.load_active()
        destination_ids=self.resolve_destination_ids(journey_result.get("places") or [], records)
        # Journey results produced by the engine are runtime objects, not warehouse
        # records. Build a temporary graph anchor so the same resolver is used for
        # both persisted journeys and live Journey Intelligence output.
        if destination_ids:
            graph=resolve_context(records, destination_id=destination_ids[0])
            # Merge all destinations/administrative/linked records for multi-stop trips.
            if len(destination_ids)>1:
                merged={k:list(v) for k,v in graph.items()}
                merged["destinations"]=[]; merged["administrative"]=[]
                merged["knowledge"]=[]; merged["experiences"]=[]; merged["weather_risk"]=[]; merged["market"]=[]; merged["lineage"]=[]
                for did in destination_ids:
                    g=resolve_context(records,destination_id=did)
                    for k in merged:
                        for row in g[k]:
                            rid=row.get(ID_FIELDS[k])
                            if not any(x.get(ID_FIELDS[k])==rid for x in merged[k]):
                                merged[k].append(row)
                graph=merged
        else:
            graph={k:[] for k in COLLECTIONS}
        return {
            "version": self.VERSION,
            "destination_ids": destination_ids,
            "graph": graph,
            "counts": {k:len(v) for k,v in graph.items()},
        }

    def enrich_journey(self, journey_result: Dict[str, Any]) -> Dict[str, Any]:
        result=dict(journey_result)
        context=self.journey_context(result)
        result["data_core"]={
            "version": context["version"],
            "destination_ids": context["destination_ids"],
            "counts": context["counts"],
            "linked": bool(context["destination_ids"]),
        }
        # Keep full graph available to AI modules without changing the existing
        # Journey UI contract. The graph is additive and read-only.
        result["data_context"]=context["graph"]
        return result
