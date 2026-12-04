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
        records = records or self.load_active()
        destinations = records.get("destinations", [])
        lookup: Dict[str, str] = {}
        for d in destinations:
            did = d.get("destination_id")
            if not did:
                continue
            for value in [d.get("name"), d.get("slug"), *(d.get("aliases") or [])]:
                key = self._norm(value)
                if key:
                    lookup[key] = did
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
        graph=context["graph"]
        # Runtime forecasts and risks are linked to this journey but remain
        # REFERENCE context; they are not promoted to verified warehouse facts.
        destinations={self._norm(row.get("name")):row for row in graph.get("destinations",[]) if row.get("name")}
        runtime_weather_count=0
        runtime_risk_count=0
        weather=result.get("weather") if isinstance(result.get("weather"),dict) else {}
        risk_map=result.get("risk_map") if isinstance(result.get("risk_map"),dict) else {}
        for place, forecasts in weather.items():
            destination=destinations.get(self._norm(place))
            if not destination or not isinstance(forecasts,list):
                continue
            destination_id=destination.get("destination_id")
            admin_id=destination.get("admin_id")
            risk=risk_map.get(place) if isinstance(risk_map.get(place),dict) else {}
            slug=re.sub(r"[^a-z0-9]+","-",self._norm(place)).strip("-") or "place"
            for index, forecast in enumerate(forecasts):
                if not isinstance(forecast,dict):
                    continue
                date=str(forecast.get("date") or "slot-"+str(index+1))
                risk_id="risk:journey-weather:"+slug+":"+date
                if any(row.get("risk_id")==risk_id for row in graph.get("weather_risk",[])):
                    continue
                rain=forecast.get("rain")
                wind=forecast.get("wind")
                hazards=[]
                condition=str(forecast.get("condition") or "").strip()
                if condition and condition.lower() not in {"chưa có dữ liệu","không rõ"}:
                    hazards.append(condition)
                if isinstance(rain,(int,float)) and rain>=50:
                    hazards.append("mưa có khả năng cao")
                if isinstance(wind,(int,float)) and wind>=30:
                    hazards.append("gió mạnh")
                graph.setdefault("weather_risk",[]).append({
                    "risk_id":risk_id,"destination_id":destination_id,"admin_id":admin_id,
                    "location_code":destination_id,"observed_at":date,
                    "forecast_type":"JOURNEY_CONTEXT","temperature_c":forecast.get("tmax"),
                    "rain_probability":rain,"wind_kmh":wind,"hazards":hazards,
                    "risk_level":str(risk.get("level") or "UNKNOWN"),
                    "plan_b":str(risk.get("action") or ""),
                    "source":"HDVIA Journey Runtime Context","source_type":"runtime_context",
                    "confidence":"RUNTIME_REFERENCE","status":"REFERENCE",
                })
                runtime_weather_count+=1
            if risk:
                risk_id="risk:journey-summary:"+slug
                if not any(row.get("risk_id")==risk_id for row in graph.get("weather_risk",[])):
                    graph.setdefault("weather_risk",[]).append({
                        "risk_id":risk_id,"destination_id":destination_id,"admin_id":admin_id,
                        "location_code":destination_id,"observed_at":str(result.get("generated_at") or ""),
                        "forecast_type":"JOURNEY_RISK_CONTEXT","hazards":[str(risk.get("reason") or "")],
                        "risk_level":str(risk.get("level") or "UNKNOWN"),
                        "plan_b":str(risk.get("action") or ""),
                        "source":"HDVIA Journey Runtime Context","source_type":"runtime_context",
                        "confidence":"RUNTIME_REFERENCE","status":"REFERENCE",
                    })
                    runtime_risk_count+=1
        context["counts"]={kind:len(rows) for kind,rows in graph.items()}
        result["data_core"]={
            "version":context["version"],"destination_ids":context["destination_ids"],
            "counts":context["counts"],"runtime_weather_count":runtime_weather_count,
            "runtime_risk_count":runtime_risk_count,"linked":bool(context["destination_ids"]),
        }
        # Keep the full graph available to AI modules. Runtime rows remain REFERENCE only.
        result["data_context"]=graph
        return result
