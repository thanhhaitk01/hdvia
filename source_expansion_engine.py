"""HDVIA 2.3 governed source/API expansion planner.

The learning system can continuously evaluate a catalog of useful public
providers. Only sources with a real local connector are auto-enabled; new
providers remain staged until an adapter and policy are present.
"""
from __future__ import annotations
from typing import Any, Dict, List

VERSION="2.4.2.3"
CATALOG=[
 {"id":"wikipedia","domains":["HISTORY","CULTURE","TOURISM"],"priority":.92,"mode":"AUTO"},
 {"id":"wikidata","domains":["HISTORY","CULTURE","GEOGRAPHY","TOURISM"],"priority":.96,"mode":"AUTO"},
 {"id":"unesco","domains":["HISTORY","CULTURE","ARCHITECTURE","TOURISM"],"priority":.98,"mode":"REVIEW_REQUIRED"},
 {"id":"vietnam_tourism_platform","domains":["TOURISM","CURRENT","MEDIA"],"priority":.98,"mode":"REVIEW_REQUIRED"},
 {"id":"open_data_tourism","domains":["TOURISM","GEOGRAPHY","MEDIA"],"priority":.96,"mode":"REVIEW_REQUIRED"},
 {"id":"traveltype","domains":["TOURISM","HISTORY","CULTURE","GEOGRAPHY"],"priority":.78,"mode":"REVIEW_REQUIRED"},
 {"id":"google_cse","domains":["CURRENT","TOURISM","MEDIA"],"priority":.65,"mode":"REQUIRES_CREDENTIAL"},
 {"id":"geonames","domains":["GEOGRAPHY","HISTORY","CULTURE"],"priority":.88,"mode":"REQUIRES_CREDENTIAL"},
 {"id":"khamphadisan","domains":["TOURISM","FOOD","MEDIA"],"priority":.72,"mode":"MANUAL_REVIEW"},
]
class SourceExpansionEngine:
 VERSION=VERSION
 def __init__(self, registry, connector_manager): self.registry=registry; self.connector_manager=connector_manager
 def plan(self, domains=None)->Dict[str,Any]:
  wanted={str(x).upper() for x in (domains or [])}; rows=[]
  connected=set(self.connector_manager.CONNECTED)
  for c in CATALOG:
   relevant=not wanted or bool(wanted & set(c["domains"]))
   if not relevant: continue
   registered=c["id"] in self.registry
   rows.append({**c,"registered":registered,"connected":c["id"] in connected,
                "action":"USE_NOW" if c["id"] in connected else "STAGE_ADAPTER" if registered else "STAGE_SOURCE"})
  from source_reference_catalog import reference_candidates
  references=reference_candidates(domains=wanted)
  return {"ok":True,"version":self.VERSION,"candidates":rows,"reference_candidates":references,
          "policy":"AUTONOMOUS_DISCOVERY_IS_GOVERNED;_ONLY_CONNECTOR_BACKED_SOURCES_AUTO_ACTIVATE"}
