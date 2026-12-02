"""HDVIA 2.2 connector capability registry."""
from __future__ import annotations
from typing import Any, Dict
class UniversalConnectorManager:
 VERSION="2.4.2.3"
 CONNECTED={"open_meteo_geocoding","open_meteo","open_meteo_air_quality","open_meteo_marine","openstreetmap","osrm","wikidata","wikipedia","wikimedia_commons","openverse","sunrise_sunset","opentripmap","wikivoyage","overpass_osm","rest_countries"}
 def __init__(self,collector): self.collector=collector
 def capabilities(self)->Dict[str,Any]:
  registry=set(self.collector.registry_source_ids()) if hasattr(self.collector,"registry_source_ids") else set()
  return {"registered":len(registry),"connected":sorted(registry & self.CONNECTED),"unconnected":sorted(registry-self.CONNECTED)}
 def can_collect(self,source:str)->bool: return source in self.CONNECTED
