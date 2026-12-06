"""HDVIA Data Core integration bridge.

The eight warehouses remain the system of record. This layer only resolves
relationships and builds module-ready context; it does not duplicate warehouse data.
"""
from __future__ import annotations
import json
import hashlib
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
        """Resolve exact names and aliases within any explicit province context."""
        records = self.load_active() if records is None else records
        candidates = {}
        for row in records.get("destinations", []):
            did = row.get("destination_id")
            if not did:
                continue
            for value in [row.get("name"), row.get("slug"), *(row.get("aliases") or [])]:
                key = self._norm(value)
                if key:
                    candidates.setdefault(key, {}).setdefault(str(did), []).append(row)
        parents = {str(r.get("admin_id")): r for r in records.get("administrative", []) if r.get("admin_id")}
        def context(row):
            parent = parents.get(str(row.get("admin_id")), {})
            province_code = str(row.get("province_code") or parent.get("province_code") or parent.get("parent_code") or parent.get("code") or "")
            if len(province_code) != 2:
                province_code = ""
            province_name = row.get("province_name") or parent.get("province_name") or (parent.get("name") if len(str(parent.get("code") or "")) == 2 else "")
            return province_code, self._norm(province_name)
        ids = []
        for place in places or []:
            if not isinstance(place, dict):
                continue
            key = self._norm(place.get("name") or place.get("place"))
            code = str(place.get("province_code") or place.get("ma_tinh") or "")
            hint = self._norm(place.get("province_name") or place.get("province") or place.get("ten_tinh"))
            matched = []
            for did, rows in candidates.get(key, {}).items():
                if all((not code or context(row)[0] == code)
                       and (not hint or context(row)[1] == hint) for row in rows):
                    matched.append(did)
            if len(matched) == 1 and matched[0] not in ids:
                ids.append(matched[0])
        return ids

    def resolve_admin_ids(self, places: Iterable[Dict[str, Any]], records=None) -> List[str]:
        """Resolve exact commune identities without guessing across provinces."""
        records = self.load_active() if records is None else records
        lookup = {}
        for row in records.get("administrative", []):
            aid = row.get("admin_id")
            level = row.get("admin_level") or row.get("level")
            if not aid or level not in {"commune", "special_zone"}:
                continue
            for value in [row.get("name"), row.get("slug"), *(row.get("aliases") or [])]:
                key = self._norm(value)
                if key:
                    lookup.setdefault(key, {}).setdefault(str(aid), []).append(row)
        resolved = []
        for place in places or []:
            if not isinstance(place, dict):
                continue
            key = self._norm(place.get("name") or place.get("place"))
            candidates = lookup.get(key, {})
            province_code = str(place.get("province_code") or place.get("ma_tinh") or "")
            province_hint = self._norm(place.get("province_name") or place.get("province") or place.get("ten_tinh"))
            ids = [aid for aid, rows in candidates.items() if all(
                (not province_code or str(row.get("province_code") or "") == province_code)
                and (not province_hint or self._norm(row.get("province_name")) == province_hint)
                for row in rows)]
            if len(ids) == 1 and ids[0] not in resolved:
                resolved.append(ids[0])
        return resolved

    def _runtime_weather_records(self, journey_result, places, records):
        """Attach supplied journey weather/risk as read-only, provenance-labelled graph rows."""
        weather_source = journey_result.get("weather") or {}
        risk_source = journey_result.get("risk_map") or {}
        destination_by_id = {
            str(row.get("destination_id")): row
            for row in records.get("destinations", [])
            if row.get("destination_id")
        }
        admin_by_id = {
            str(row.get("admin_id")): row
            for row in records.get("administrative", [])
            if row.get("admin_id")
        }

        def values_for_place(source, place_name):
            if isinstance(source, dict):
                for key, value in source.items():
                    if self._norm(key) == self._norm(place_name):
                        if isinstance(value, list):
                            return [item for item in value if isinstance(item, dict)]
                        return [value] if isinstance(value, dict) else []
            if isinstance(source, list):
                return [
                    item for item in source
                    if isinstance(item, dict)
                    and self._norm(item.get("place") or item.get("name")) == self._norm(place_name)
                ]
            return []

        def make_id(destination_id, admin_id, observed_at, kind, index=0):
            identity = "|".join((destination_id or "", admin_id or "", observed_at, kind, str(index)))
            digest = hashlib.sha256(identity.encode("utf-8")).hexdigest()[:20]
            return "risk:journey:" + digest

        generated = []
        for place in places or []:
            if not isinstance(place, dict):
                continue
            place_name = str(place.get("name") or place.get("place") or "").strip()
            if not place_name:
                continue
            destination_ids = self.resolve_destination_ids([place], records)
            admin_ids = self.resolve_admin_ids([place], records)
            destination_id = destination_ids[0] if len(destination_ids) == 1 else None
            admin_id = admin_ids[0] if len(admin_ids) == 1 else None
            destination = destination_by_id.get(destination_id) if destination_id else None
            admin = admin_by_id.get(admin_id) if admin_id else None
            location_code = str(
                place.get("location_code")
                or (admin or {}).get("code")
                or (destination or {}).get("province_code")
                or ""
            )
            if not location_code or not (destination_id or admin_id):
                continue

            weather_rows = values_for_place(weather_source, place_name)
            risk_rows = values_for_place(risk_source, place_name)
            weather_dates = []
            for index, weather in enumerate(weather_rows):
                observed_at = str(
                    weather.get("observed_at") or weather.get("date") or weather.get("time") or ""
                ).strip()
                if not observed_at:
                    continue
                weather_dates.append(observed_at)
                risk_level = str(
                    weather.get("risk_level")
                    or next((r.get("risk_level") or r.get("level") for r in risk_rows if r.get("risk_level") or r.get("level")), "")
                    or "UNASSESSED"
                ).upper()
                generated.append({
                    "risk_id": make_id(destination_id, admin_id, observed_at, "forecast", index),
                    "destination_id": destination_id,
                    "admin_id": admin_id,
                    "location_code": location_code,
                    "observed_at": observed_at,
                    "forecast_type": "LIVE_JOURNEY",
                    "temperature_c": weather.get("temperature_c", weather.get("temperature_2m")),
                    "rain_probability": weather.get("rain_probability", weather.get("precipitation_probability")),
                    "wind_kmh": weather.get("wind_kmh", weather.get("wind_speed_10m")),
                    "hazards": weather.get("hazards") or [],
                    "risk_level": risk_level,
                    "plan_b": weather.get("plan_b"),
                    "source": weather.get("source") or "journey_runtime_weather",
                    "status": "ACTIVE",
                })

            for index, risk in enumerate(risk_rows):
                observed_at = str(
                    risk.get("observed_at")
                    or (weather_dates[0] if weather_dates else "")
                ).strip()
                if not observed_at:
                    continue
                generated.append({
                    "risk_id": make_id(destination_id, admin_id, observed_at, "risk", index),
                    "destination_id": destination_id,
                    "admin_id": admin_id,
                    "location_code": location_code,
                    "observed_at": observed_at,
                    "forecast_type": "LIVE_JOURNEY_RISK",
                    "hazards": risk.get("hazards") or [],
                    "risk_level": str(risk.get("risk_level") or risk.get("level") or "UNASSESSED").upper(),
                    "plan_b": risk.get("plan_b"),
                    "source": risk.get("source") or "journey_runtime_risk_assessment",
                    "status": "ACTIVE",
                })
        return generated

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
        # Runtime weather is attached to this journey's context only; it is not
        # persisted or published into the warehouse by the bridge.
        runtime_weather = self._runtime_weather_records(journey_result, places, records)
        known_risk_ids = {str(row.get("risk_id")) for row in graph["weather_risk"]}
        for row in runtime_weather:
            risk_id = str(row.get("risk_id") or "")
            if risk_id and risk_id not in known_risk_ids:
                graph["weather_risk"].append(row)
                known_risk_ids.add(risk_id)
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
