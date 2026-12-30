"""HDVIA BETA 2.1 lightweight source collector.

Turns a Research Task into bounded observations using existing public API
helpers. It deliberately returns observations only; Validation/Memory decide
what becomes knowledge.
"""
from __future__ import annotations
from typing import Any, Dict, List
import re
import unicodedata
from public_apis import (
    geocode, search_place, wikipedia_search, wikidata_search, wikivoyage_search,
    overpass_tourism, rest_countries, wikimedia_image_search, openverse_image_search,
    weather, opentripmap_places, route, air_quality, marine, sun_times
)
from source_registry import source_keys_for, status as registry_status
from universal_connector_manager import UniversalConnectorManager
from destination_catalog import DESTINATIONS
from coverage_registry import resolve_known_place

VERSION = "2.4.2.6"


def _norm_place(value: str) -> str:
    import re
    return " ".join(re.findall(r"[\\wÀ-ỹĐđ]+", str(value or "").casefold()))


def _catalog_coordinates(entity: str):
    key = _norm_place(entity)
    if not key:
        return None
    for place in DESTINATIONS:
        names = [place.get("name", ""), place.get("slug", "")]
        names.extend(place.get("aliases") or [])
        if any(_norm_place(name) == key for name in names if name):
            lat, lon = place.get("lat"), place.get("lon")
            if isinstance(lat, (int, float)) and isinstance(lon, (int, float)):
                return float(lat), float(lon), "DESTINATION_CATALOG"
    try:
        rows = resolve_known_place(entity)
    except Exception:
        rows = []
    for row in rows if isinstance(rows, list) else []:
        catalog = row.get("catalog") if isinstance(row, dict) else None
        catalog = catalog if isinstance(catalog, dict) else row
        lat, lon = catalog.get("lat"), catalog.get("lon")
        if isinstance(lat, (int, float)) and isinstance(lon, (int, float)):
            return float(lat), float(lon), "COVERAGE_REGISTRY"
        parent = row.get("parent_destination") if isinstance(row, dict) else None
        if parent:
            for place in DESTINATIONS:
                if _norm_place(place.get("name")) == _norm_place(parent):
                    lat, lon = place.get("lat"), place.get("lon")
                    if isinstance(lat, (int, float)) and isinstance(lon, (int, float)):
                        return float(lat), float(lon), "PARENT_DESTINATION_CATALOG"
    return None



def _normalized_geocode_name(value: Any) -> str:
    raw = unicodedata.normalize("NFKD", str(value or ""))
    plain = "".join(ch for ch in raw if not unicodedata.combining(ch)).casefold()
    plain = plain.replace("đ", "d")
    import re
    return " ".join(re.findall(r"[a-z0-9]+", plain))


def _resolve_coordinates(entity: str, task: Dict[str, Any]):
    lat, lon = task.get("lat"), task.get("lon")
    if isinstance(lat, (int, float)) and isinstance(lon, (int, float)):
        return float(lat), float(lon), "TASK_CONTEXT"
    found = _catalog_coordinates(entity)
    restricted=task.get("review_lane") is True or "review_source_allowlist" in task
    if found and (not restricted or found[2]!="PARENT_DESTINATION_CATALOG"):
        return found
    # A supervised coordinate lookup cannot implicitly call an unlisted
    # geocoder or substitute an approximate parent for the exact subject.
    if restricted:
        allowed=task.get("review_source_allowlist")
        if not isinstance(allowed,list) or "open_meteo_geocoding" not in allowed:
            return None
    # External geocoding is a fallback only. Accept only one exact normalized
    # Vietnam match; never select the first plausible coordinate result.
    try:
        result = geocode(entity, count=5, language="vi")
        from geo_temporal_intelligence import exact_vietnam_geocode
        coords=exact_vietnam_geocode(entity,result)
        if coords is not None:
            return coords[0], coords[1], "OPEN_METEO_GEOCODING"
    except Exception:
        pass
    return None


class SourceResearchEngine:
    def __init__(self, *, timeout_note: str = "bounded", qa_official_fixtures=None):
        self.timeout_note = timeout_note
        # Explicit test injection only. Runtime never selects this from task
        # content, and the adapter checks exact disposable CI scope again.
        self._qa_official_fixtures = qa_official_fixtures
        self.connector_manager = UniversalConnectorManager(self)

    def registry_source_ids(self):
        return list(__import__("source_registry", fromlist=["SOURCES"]).SOURCES.keys())

    def review_catalog_reference(self, task):
        """Resolve retained Wikipedia pointers to one exact, non-disambiguation revision."""
        from public_apis import PublicProvider
        from source_registry import free_reference_access, get_source

        if free_reference_access("wikipedia") != "FREE_REFERENCE_CANDIDATE":
            return {"status":"SOURCE_POLICY_HOLD"}
        ids = list(dict.fromkeys(
            value for row in task.get("catalog_reference_receipts", []) if row.get("source") == "wikipedia"
            for value in row.get("reference_ids", []) if type(value) is int and 0 < value < 10**16
        ))[:5]
        if not ids:
            return {"status":"NO_RETAINED_REFERENCE"}
        source = get_source("wikipedia")
        provider = PublicProvider("wikipedia",source["base_url"].removesuffix("/w/api.php"),source["attribution"])
        response = provider.get("/w/api.php", {"action":"query","pageids":"|".join(map(str, ids)),
            "prop":"info|pageprops","format":"json"},timeout=5,max_attempts=1,follow_redirects=False)
        receipt = {"status":"REFERENCE_UNAVAILABLE","http_status":response.get("status_code")}
        data = response.get("data")
        if response.get("ok") is not True or not isinstance(data,dict) or data.get("error"):
            return receipt
        query = data.get("query")
        pages = query.get("pages") if isinstance(query,dict) else None
        if not isinstance(pages,dict):
            return receipt
        match = [row for row in pages.values() if isinstance(row,dict) and row.get("pageid") in ids
                 and "missing" not in row and isinstance(row.get("pageprops",{}),dict)
                 and "disambiguation" not in row.get("pageprops",{})
                 and _norm_place(row.get("title")) == _norm_place(task["entity"])]
        if len(match) != 1:
            return {**receipt,"status":"IDENTITY_REVIEW_REQUIRED"}
        page = match[0]
        revision = page.get("lastrevid")
        if type(revision) is not int or not 0 < revision < 10**16:
            return receipt
        return {**receipt,"status":"EXACT_TITLE_REVIEW_REQUIRED","title":page["title"],
                "page_id":page["pageid"],"revision":revision,"reference_only":True,
                "claim_verified":False,"publication_authorized":False}

    def _collect_alternate_reference(self, task: Dict[str, Any]) -> Dict[str, Any]:
        """One bounded public reference search, never a factual observation."""
        import os
        import re
        from public_apis import PublicProvider
        from source_registry import SOURCES
        from hdvia_automation_control import require
        from qa.security_shield import screen_reference_payload
        review=task.get("research_reference_review")
        if review is not None:
            require(isinstance(review,dict) and set(review)=={"source_id","reference_id"}
                    and task.get("research_alternate_source") is None,
                    "invalid reference review plan")
        source=review["source_id"] if review is not None else task["research_alternate_source"]
        domain=task.get("domain")
        allowed={"wikipedia","wikidata","wikivoyage"}
        require(os.getenv("HDVIA_RESEARCH_ADVISORY_SHADOW")=="1"
                and os.getenv("HDVIA_RESEARCH_ALTERNATE_ENABLED")=="1"
                and task.get("curator_approved_for_publication") is False
                and re.fullmatch(r"gap:[0-9a-f]{24}",str(task.get("candidate_id","")))
                and re.fullmatch(r"r:[0-9a-f]{20}",str(task.get("task_id","")))
                and str(task.get("recognition_gap_key","")).startswith(task["candidate_id"]+":")
                and domain in {"GENERAL","HISTORY","CULTURE","TOURISM","FOOD"}
                and source in allowed and self.connector_manager.can_collect(source)
                and source in source_keys_for("HISTORY" if domain=="GENERAL" else domain)
                and SOURCES[source]["policy"]=="ALLOWED_AUTO"
                and not SOURCES[source].get("requires_key"),"unauthorized alternate reference search")
        name=str(task.get("entity") or "").strip()
        locality=str(task.get("province") or "").strip()
        require(0<len(name)<=180 and 0<len(locality)<=120
                and all(not any(ord(ch)<32 for ch in s) for s in (name,locality)),
                "invalid public catalog identity")
        # Fixed endpoints, scoped catalog query; no arbitrary URLs, geocoding,
        # redirects, retries, model calls or promotion.
        query=name+" "+locality
        provider=PublicProvider(source,SOURCES[source]["base_url"].removesuffix("/w/api.php"),SOURCES[source]["attribution"])
        if review is not None:
            import hashlib
            import json
            ref=review["reference_id"]
            require(isinstance(ref,str) and re.fullmatch(r"Q[1-9][0-9]{0,15}" if source=="wikidata" else r"page:[1-9][0-9]{0,15}",ref),
                    "invalid source-specific reference ID")
            if source=="wikidata":
                params={"action":"wbgetentities","ids":ref,"props":"labels|descriptions|aliases|info",
                        "languages":"vi","format":"json"}
            else:
                params={"action":"query","pageids":ref.split(":")[1],"prop":"info|pageprops|extracts",
                        "explaintext":1,"exintro":1,"exchars":1500,"format":"json"}
            fetched=provider.get("/w/api.php",params,timeout=8,max_attempts=1,follow_redirects=False)
            raw,security_review=screen_reference_payload(source,fetched)
            record=None
            if fetched.get("ok") is True and isinstance(raw,dict) and not raw.get("error"):
                if source=="wikidata" and isinstance(raw.get("entities"),dict):
                    record=raw["entities"].get(ref)
                elif source!="wikidata" and isinstance(raw.get("query"),dict) and isinstance(raw["query"].get("pages"),dict):
                    record=raw["query"]["pages"].get(ref.split(":")[1])
            valid=isinstance(record,dict) and "missing" not in record
            name_match=locality_mention=False
            revision=None
            if valid:
                if source=="wikidata":
                    valid=record.get("id")==ref
                    label=record.get("labels",{}).get("vi",{}).get("value","")
                    aliases=[x.get("value","") for x in record.get("aliases",{}).get("vi",[]) if isinstance(x,dict)]
                    scope=record.get("descriptions",{}).get("vi",{}).get("value","")
                    revision=record.get("lastrevid")
                    names=[label]+aliases
                else:
                    valid=record.get("pageid")==int(ref.split(":")[1]) and "disambiguation" not in (record.get("pageprops") or {})
                    names=[record.get("title","")]
                    scope=record.get("extract","")
                    revision=record.get("lastrevid")
                name_match=valid and any(_norm_place(x)==_norm_place(name) for x in names if isinstance(x,str))
                locality_mention=valid and bool(_norm_place(locality)) and (" "+_norm_place(locality)+" ") in (" "+_norm_place(scope)+" ")
                valid=valid and type(revision) is int and revision>0
            assessment={"reference_id":ref,"reference_only":True,
                        "review_status":"IDENTITY_CANDIDATE" if valid and name_match and locality_mention else "SCOPE_UNRESOLVED" if valid else "REFERENCE_UNAVAILABLE",
                        "name_match":bool(name_match),"locality_mention":bool(locality_mention),
                        "revision":revision if valid else None,
                        "record_sha256":hashlib.sha256(json.dumps(record,sort_keys=True,ensure_ascii=False).encode()).hexdigest() if valid else None,
                        "identity_verified":False,"claim_verified":False}
            result={"ok":valid,"provider":source,"attribution":SOURCES[source]["attribution"],
                    "data":assessment if valid else None,"fetched_at":fetched.get("fetched_at")}
            return {"ok":valid,"version":VERSION,"entity":name,"question":task.get("question"),
                    "domain":domain,"sources":[{"source":source,"ok":valid,"result":result}],
                    "observations":[],"observation_count":0,"coordinate_resolution":"NOT_REQUESTED",
                    "execution_ok":valid,"reference_only":True,"security_review":security_review}
        if source=="wikidata":
            params={"action":"wbsearchentities","search":query,"language":"vi","format":"json","limit":3}
        else:
            params={"action":"query","list":"search","srsearch":query,"srlimit":3,"format":"json"}
        fetched=provider.get("/w/api.php",params,timeout=8,max_attempts=1,follow_redirects=False)
        ids=[]
        valid=False
        raw,security_review=screen_reference_payload(source,fetched)
        if fetched.get("ok") is True and isinstance(raw,dict) and not raw.get("error"):
            values=raw.get("search") if source=="wikidata" else (raw.get("query") or {}).get("search") if isinstance(raw.get("query"),dict) else None
            if isinstance(values,list):
                valid=True
                # Prefer exact title/label matches among the bounded provider
                # results. Retain provider relevance order within each tier;
                # an exact label alone is NOT verified identity.
                def rank(row):
                    if not isinstance(row,dict):
                        return 2
                    label=row.get("label") if source=="wikidata" else row.get("title")
                    return 0 if isinstance(label,str) and _norm_place(label)==_norm_place(name) else 1
                for row in sorted(values[:3],key=rank):
                    if not isinstance(row,dict): continue
                    value=row.get("id") if source=="wikidata" else row.get("pageid")
                    if source=="wikidata":
                        if not isinstance(value,str) or not re.fullmatch(r"Q[1-9][0-9]{0,15}",value): continue
                    elif type(value) is not int or not 0<value<10**16: continue
                    if value not in ids: ids.append(value)
        result={"ok":valid,"provider":source,
                "attribution":SOURCES[source]["attribution"],
                "data":{"reference_ids":ids,"reference_only":True} if valid else None,
                "fetched_at":fetched.get("fetched_at")}
        return {"ok":valid,"version":VERSION,"entity":name,"question":task.get("question"),
                "domain":domain,"sources":[{"source":source,"ok":valid,"result":result}],
                "observations":[],"observation_count":0,"coordinate_resolution":"NOT_REQUESTED",
                "execution_ok":valid,"reference_only":True,"security_review":security_review}

    def _collect_integrated_article_review(self, task, limit):
        """Search and read a scoped article in the actual acquisition path.
        Keep only review metadata, never turn a search result into a claim.
        """
        import os
        from qa.persona_live_research import discover, THEMES, BASE
        from qa.persona_reference_handoff import build_reference_tasks
        from source_registry import free_reference_access, get_source
        from public_apis import PublicProvider
        case=task["integrated_review_case"]
        if (os.environ.get("GITHUB_ACTIONS")!="true"
                or os.environ.get("HDVIA_INTEGRATED_LIVE_QA")!="1"
                or task.get("publication_policy")!="REVIEW_REQUIRED"
                or task.get("curator_approved_for_publication") is not False
                or task.get("review_source_allowlist")!=["wikipedia"]
                or limit<2 or case.get("scope")!="PROVINCE"
                or case.get("domain") not in THEMES
                or task.get("domain")!=case["domain"]
                or task.get("question")!=case["question"]
                or task.get("entity")!=case["subject"]
                or task.get("entity_id")!="adm:"+str(case["province_code"])
                or free_reference_access("wikipedia")!="FREE_REFERENCE_CANDIDATE"):
            raise ValueError("Integrated reference scope not authorized")
        report=discover([case],PublicProvider("wikipedia",BASE,get_source("wikipedia")["attribution"]))
        row=report["cases"][0]
        # Same-case structured reference review. The outer transport enforces
        # the unchanged per-run HTTP cap; Wikimedia remains one source family.
        from qa.persona_structured_references import collect_structured_references
        structured=collect_structured_references(report)
        tasks=build_reference_tasks(row)
        reviewed=bool(row.get("read"))
        reachable=report.get("successful_requests",0)>0
        # Metadata only: no raw article, no factual observation, no
        # promotion, no second publisher access without policy review.
        review={"status":row["status"],"reference":row.get("read"),
                "structured_reference":row.get("structured_reference"),
                "structured_status":structured.get("status"),
                "reference_tasks":tasks,"article_read":reviewed,
                "network_reachable":reachable,
                "reference_only":True,"claim_verified":False}
        result={"ok":reachable,"provider":"wikipedia",
                "data":review if reachable else None}
        sources=[{"source":"wikipedia","ok":reachable,"result":result}]
        if structured.get("request_count"):
            structured_ok=bool(structured.get("successful_requests"))
            sources.append({"source":"wikidata","ok":structured_ok,"result":{
                "ok":structured_ok,"provider":"wikidata","data":row.get("structured_reference")}})
        return {"ok":reachable,"sources":sources,
                "observations":[],"reference_review":review,"coordinate_resolution":"NOT_REQUESTED"}

    def collect(self, task: Dict[str, Any], *, limit: int = 5) -> Dict[str, Any]:
        # Explicit negative permissions apply at the actual network boundary,
        # even when a legacy caller invokes collection without the scheduler.
        if (task.get("review_only") is True or task.get("execution_authorized") is False
                or task.get("source_read_authorized") is False):
            return {"ok":False,"execution_ok":False,"sources":[],"observations":[],
                    "observation_count":0,"skipped_sources":[],
                    "reference_review":{"status":"HOLD_EXPLICIT_RESEARCH_PERMISSION",
                        "reference_only":True,"network_reachable":False,"article_read":False,
                        "claim_verified":False,"publication_authorized":False,"reference_count":0}}
        if task.get("required_claim_scopes") is not None:
            if self._qa_official_fixtures is not None:
                from official_document_adapter import collect_fixture
                return collect_fixture(task,self._qa_official_fixtures,limit=limit)
            from scoped_article_research import collect
            from source_intake_contract import intake_advice
            result=collect(task, limit=limit)
            advice=intake_advice(task)
            result["source_selection"]={"policy":advice["schema"],
                "eligible_sources":advice["scoped_article_adapter_candidates"],
                "independent_scoped_document_adapters":advice["independent_scoped_document_adapters"],
                "independent_scoped_document_state":advice["independent_scoped_document_state"],
                "publication_authorized":False}
            return result
        from research_brain import claim_qualifiers
        if claim_qualifiers(task):
            # No existing ordinary adapter proves an exact requested
            # historical/measurement qualifier merely by copying the task.
            # Leave it as held work, not an observation with invented scope.
            return {"ok":False,"execution_ok":False,"sources":[],"observations":[],
                    "observation_count":0,"skipped_sources":[],
                    "reference_review":{"status":"HOLD_QUALIFIED_SOURCE_ADAPTER",
                        "reference_only":True,"network_reachable":False,"article_read":False,
                        "claim_verified":False,"publication_authorized":False,"reference_count":0}}
        if task.get("integrated_review_case") is not None:
            return self._collect_integrated_article_review(task,limit)
        if task.get("research_alternate_source") is not None or task.get("research_reference_review") is not None:
            if task.get("review_lane") is True or "review_source_allowlist" in task:
                plan = task.get("research_reference_review")
                source = plan.get("source_id") if isinstance(plan, dict) else task.get("research_alternate_source")
                allowed = task.get("review_source_allowlist")
                if (not isinstance(allowed, list) or not all(isinstance(s, str) and s for s in allowed)
                        or not isinstance(source, str) or source not in allowed):
                    return {"ok":False,"execution_ok":False,"sources":[],"observations":[],
                            "observation_count":0,"skipped_sources":[],
                            "reference_review":{"status":"HOLD_SOURCE_ALLOWLIST",
                                "reference_only":True,"network_reachable":False,"article_read":False,
                                "claim_verified":False,"publication_authorized":False,"reference_count":0}}
            return self._collect_alternate_reference(task)
        domain = str(task.get("domain") or "GENERAL").upper()
        entity = str(task.get("entity") or "").strip()
        question = str(task.get("question") or "").strip()
        observations: List[Dict[str, Any]] = []
        source_results: List[Dict[str, Any]] = []
        skipped=[]
        effective_task = dict(task)
        restricted=task.get("review_lane") is True or "review_source_allowlist" in task
        allowed=task.get("review_source_allowlist")
        review_sources=(set(allowed) if isinstance(allowed,list) and all(isinstance(s,str) for s in allowed)
                        else set()) if restricted else None
        from source_independence_engine import SourceIndependenceEngine
        from source_intake_contract import route_candidates
        family_engine = SourceIndependenceEngine()
        registered = source_keys_for(domain, configured_only=False)
        source_candidates, skipped = route_candidates(task, can_collect=self.connector_manager.can_collect)
        # Do not geocode a text/media question just because the old collector
        # has a coordinate resolver. Resolve lazily only if a selected
        # coordinate-dependent connector actually needs it.
        coordinate_sources={"open_meteo","open_meteo_air_quality","open_meteo_marine",
                            "sunrise_sunset","overpass_osm","opentripmap"}
        coordinate_resolution=None
        coordinate_source="UNRESOLVED"
        coordinate_attempted=False
        attempt_limit = max(1, int(limit))
        blocked_families=set()
        for source in source_candidates:
            if family_engine.family(source) in blocked_families:
                skipped.append({"source":source,"reason":"PROVIDER_FAMILY_REFUSED"})
                continue
            if review_sources is not None and source not in review_sources:
                continue
            if len(source_results) >= attempt_limit:
                break
            if source in coordinate_sources and not coordinate_attempted:
                coordinate_attempted=True
                coordinate_resolution=_resolve_coordinates(entity,effective_task)
                if coordinate_resolution:
                    effective_task["lat"],effective_task["lon"],coordinate_source=coordinate_resolution
                    effective_task["coordinate_source"]=coordinate_source
            if restricted and source in coordinate_sources and not coordinate_resolution:
                skipped.append({"source":source,"reason":"HOLD_EXACT_COORDINATES_OR_GEOCODER_ALLOWLIST"})
                continue
            result = self._call(source, entity, question, effective_task)
            raw=result.get("data")
            error=raw.get("error") if isinstance(raw,dict) else None
            code=result.get("provider_error_code") or (error.get("code") if isinstance(error,dict) else None)
            if result.get("status_code") in {403,429,503} or code in {"maxlag","ratelimited","readonly"}:
                blocked_families.add(family_engine.family(source))
                result={**result,"ok":False,"data":None}
            if effective_task.get("catalog_reference_review") and result.get("ok"):
                data = result.get("data")
                envelope = data if isinstance(data, dict) and not data.get("error") else {}
                query = envelope.get("query")
                media_only=source=="openverse" and effective_task.get("independent_media_reference_only") is True
                rows = envelope.get("results") if media_only else (
                    envelope.get("search") if source == "wikidata" else (
                    query.get("search") if isinstance(query, dict) else None))
                if not isinstance(rows, list):
                    result = {**result, "ok": False, "data": None, "error_type": "INVALID_REFERENCE_RESPONSE"}
                else:
                    ids = []
                    for row in rows[:5]:
                        if not isinstance(row, dict):
                            continue
                        if media_only:
                            value=row.get("id")
                            origin=str(row.get("source") or "").lower()
                            provider=str(row.get("provider") or "").lower()
                            if (not origin or not provider or any(k in origin+" "+provider for k in ("wiki","commons"))
                                    or row.get("mature") is not False
                                    or row.get("license") not in {"by","by-sa","by-nd","cc0","pdm"}
                                    or not isinstance(value,str)
                                    or not re.fullmatch(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}",value)):
                                continue
                            ids.append(value)
                            continue
                        value = row.get("id") if source == "wikidata" else row.get("pageid")
                        if source == "wikidata":
                            if not isinstance(value, str) or not re.fullmatch(r"Q[1-9][0-9]{0,15}", value):
                                continue
                        elif type(value) is not int or not 0 < value < 10**16:
                            continue
                        ids.append(value)
                    result = {**result, "data": {"reference_only": True, "reference_ids": ids}}
            source_results.append({"source": source, "ok": bool(result.get("ok")), "result": result})
            if result.get("ok") and not effective_task.get("catalog_reference_review"):
                observations.append(self._observation(source, entity, question, result, domain=domain))
        execution_ok = bool(source_results) and any(bool(x.get("ok")) for x in source_results)
        # Attach candidate identity and minimal source lineage to every observation.
        # Candidate research is evidence gathering only; publication is gated downstream.
        from source_registry import get_source
        for observation in observations:
            source_id = str(observation.get("source") or "")
            try:
                source_meta = get_source(source_id)
            except KeyError:
                source_meta = {}
            observation["entity_id"] = effective_task.get("entity_id")
            observation["candidate_id"] = effective_task.get("candidate_id")
            for scope_field in ("topic_id", "related_entity_id", "valid_from",
                                "valid_to", "as_of", "time_scope"):
                if scope_field in effective_task:
                    observation[scope_field] = effective_task[scope_field]
            observation["identity_resolution_status"] = effective_task.get("identity_resolution_status")
            observation["domain"] = domain
            observation["source_url"] = source_meta.get("base_url")
            observation["source_family"] = family_engine.family(source_id, observation)
            observation["accessed_at"] = next(
                (x.get("result", {}).get("fetched_at") for x in source_results
                 if x.get("source") == source_id and isinstance(x.get("result"), dict)),
                None,
            )
        return {
            "ok": execution_ok,
            **({"reference_review": {
                "status": "REFERENCE_SEARCHED" if execution_ok else "REFERENCE_UNAVAILABLE",
                "network_reachable": execution_ok,
                "reference_only": True,
                "claim_verified": False,
                "article_read": False,
                "reference_count": sum(len((row["result"].get("data") or {}).get("reference_ids") or [])
                    for row in source_results if row["ok"]),
            }} if effective_task.get("catalog_reference_review") else {}),
            "version": VERSION,
            "entity": entity,
            "coordinate_resolution": coordinate_source,
            "coordinates": {"lat": effective_task.get("lat"), "lon": effective_task.get("lon")} if coordinate_resolution else None,
            "question": question,
            "domain": domain,
            "sources": source_results,
            "skipped_sources": skipped,
            "blocked_source_families": sorted(blocked_families),
            "source_selection": {
                "policy":"CURRENT_REGISTRY_FAMILY_AWARE_V1",
                "registered_candidates":len(registered),
                "eligible_sources":list(source_candidates),
                "eligible_families":sorted({family_engine.family(s) for s in source_candidates}),
                "attempted_families":sorted({family_engine.family(r["source"]) for r in source_results}),
                "retained_plan_differs":isinstance(task.get("sources"),list)
                    and set(s for s in task["sources"] if isinstance(s,str))!=set(registered),
                "coordinate_resolution_attempted":coordinate_attempted,
                "publication_authorized":False,
            },
            "connector_capabilities": self.connector_manager.capabilities(),
            "observations": observations,
            "observation_count": len(observations),
            "execution_ok": execution_ok,
            "source_registry": registry_status(),
        }

    def _call(self, source: str, entity: str, question: str, task: Dict[str, Any]) -> Dict[str, Any]:
        try:
            transport = ({"timeout": 5, "max_attempts": 1, "follow_redirects": False}
                         if task.get("catalog_reference_review") else {})
            if source == "open_meteo_geocoding":
                return geocode(entity or question, count=5, language="vi")
            if source == "open_meteo":
                lat, lon = task.get("lat"), task.get("lon")
                if lat is None or lon is None: return {"ok": False, "error": "missing_coordinates"}
                return weather(float(lat), float(lon), 7)
            if source == "open_meteo_air_quality":
                lat, lon = task.get("lat"), task.get("lon")
                if lat is None or lon is None: return {"ok": False, "error": "missing_coordinates"}
                return air_quality(float(lat), float(lon))
            if source == "open_meteo_marine":
                lat, lon = task.get("lat"), task.get("lon")
                if lat is None or lon is None: return {"ok": False, "error": "missing_coordinates"}
                return marine(float(lat), float(lon))
            if source == "openstreetmap": return search_place(entity or question, limit=5)
            if source == "osrm":
                coords = task.get("route_coords") or task.get("coords")
                if not coords: return {"ok": False, "error": "missing_route_coords"}
                return route(str(coords), profile=str(task.get("profile") or "driving"))
            search = entity or question
            if transport and task.get("depth_level") and task.get("parent_task_id"):
                facet = {"ARCHITECTURE":"kiến trúc","HISTORY":"lịch sử","CULTURE":"văn hóa",
                         "RELIGION":"tín ngưỡng","FOOD":"ẩm thực","GEOGRAPHY":"địa lý",
                         "TOURISM":"du lịch","NATURE":"thiên nhiên"}.get(task.get("domain"))
                if facet:
                    search += " " + facet
            if source == "wikidata": return wikidata_search(search, limit=5, **transport)
            if source == "wikipedia": return wikipedia_search(search, lang="vi", limit=5, **transport)
            if source == "wikimedia_commons": return wikimedia_image_search(entity, limit=5)
            if source == "openverse":
                if task.get("independent_media_reference_only") is True:
                    if (not task.get("catalog_reference_review") or not task.get("review_lane")
                            or task.get("review_source_allowlist")!=["openverse"]
                            or task.get("domain")!="MEDIA"
                            or task.get("publication_policy")!="REVIEW_REQUIRED"
                            or task.get("curator_approved_for_publication") is not False):
                        return {"ok":False,"error":"invalid_media_reference_scope"}
                    return openverse_image_search(entity,limit=5,independent_reference_only=True)
                return openverse_image_search(entity, limit=5)
            if source == "sunrise_sunset":
                lat, lon = task.get("lat"), task.get("lon")
                if lat is None or lon is None: return {"ok": False, "error": "missing_coordinates"}
                return sun_times(float(lat), float(lon), task.get("date"))
            if source == "wikivoyage": return wikivoyage_search(search, lang="vi", limit=5, **transport)
            if source == "overpass_osm":
                lat, lon = task.get("lat"), task.get("lon")
                if lat is None or lon is None: return {"ok": False, "error": "missing_coordinates"}
                return overpass_tourism(float(lat), float(lon), radius_m=int(task.get("radius_m", 5000)))
            if source == "rest_countries": return rest_countries(entity or question)
            if source == "opentripmap":
                lat, lon = task.get("lat"), task.get("lon")
                if lat is None or lon is None: return {"ok": False, "error": "missing_coordinates"}
                return opentripmap_places(float(lat), float(lon), radius=5000)
            if source == "geonames": return {"ok": False, "disabled": True, "error": "GEONAMES_USERNAME_NOT_CONFIGURED"}
            return {"ok": False, "disabled": True, "error": "no_connector"}
        except Exception as exc:
            return {"ok": False, "error": str(exc)[:300]}

    @staticmethod
    def _normalized_claim(source: str, data: Any, domain: str, *, fetched_at=None,
                          legacy_snapshot=False) -> str | None:
        """Normalize only provider fields that directly answer the same claim."""
        import json
        if not isinstance(data, dict) or data.get("error"):
            return None
        domain = str(domain or "").upper()
        if source == "open_meteo" and domain == "WEATHER":
            from datetime import datetime
            from weather_tour_analysis import LOCAL, daily_rows

            daily = data.get("daily")
            if (not isinstance(daily, dict) or data.get("timezone") not in (LOCAL.key, "Asia/Saigon")
                    or data.get("utc_offset_seconds", 25200) != 25200):
                return None
            dates = daily.get("time")
            if (not isinstance(dates, list) or not 1 <= len(dates) <= 16
                    or any(not isinstance(day, str) for day in dates)):
                return None
            fields = {"weather_code": "wmo code", "temperature_2m_max": "°C",
                      "temperature_2m_min": "°C", "precipitation_probability_max": "%",
                      "wind_speed_10m_max": "km/h"}
            # Legacy snapshots may omit units. Explicit units must match the
            # units requested by public_apis.weather before V1 drops metadata.
            if "daily_units" in data:
                units = data["daily_units"]
                if (not isinstance(units, dict) or units.get("time") != "iso8601"
                        or any(units.get(k) != v for k, v in fields.items())):
                    return None
            forecast = {}
            for key in fields:
                values = daily.get(key)
                if not isinstance(values, list) or len(values) != len(dates):
                    return None
                forecast[key] = values
            # Journey analysis can use a partial row. A comparable forecast
            # must cover every day and every V1 field without interpolation.
            try:
                start = dates[0]
                if fetched_at is not None:
                    if not isinstance(fetched_at, str):
                        return None
                    fetched = datetime.fromisoformat(fetched_at.replace("Z", "+00:00"))
                    if fetched.tzinfo is None:
                        return None
                    start = fetched.astimezone(LOCAL).date()
                rows = daily_rows(daily, start, days=len(dates))
            except (TypeError, ValueError, OverflowError):
                return None
            required = {"code", "tmin", "tmax", "rain", "wind"}
            if len(rows) != len(dates) or any(not required.issubset(row) for row in rows):
                return None
            normalized = {
                "timezone": data.get("timezone"),
                "forecast_days": len(dates),
                "daily": {"time": dates, **forecast},
            }
            return json.dumps(normalized, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        if source == "osrm" and domain == "ROUTE":
            import math
            routes = data.get("routes")
            # Old offline snapshots retained only the successful outer
            # envelope. They have no fetch time and cannot satisfy live QA.
            code_ok = data.get("code") == "Ok" or (
                legacy_snapshot and fetched_at is None and "code" not in data)
            if (not code_ok or not isinstance(routes, list)
                    or not routes or not isinstance(routes[0], dict)):
                return None
            route_data = routes[0]
            distance, duration = route_data.get("distance"), route_data.get("duration")
            try:
                if any(type(v) not in (int, float) or not math.isfinite(v) or v <= 0
                       for v in (distance, duration)):
                    return None
            except OverflowError:
                return None
            return json.dumps(
                {"distance_m": distance, "duration_seconds": duration},
                sort_keys=True, separators=(",", ":"),
            )
        return None

    @staticmethod
    def _observation(source: str, entity: str, question: str, result: Dict[str, Any],
                     *, domain: str = "GENERAL") -> Dict[str, Any]:
        data = result.get("data")
        claim_value = None
        if (result.get("ok") is True and result.get("provider", source) == source
                and result.get("status_code", 200) == 200 and not result.get("error")):
            claim_value = SourceResearchEngine._normalized_claim(
                source, data, domain, fetched_at=result.get("fetched_at"),
                legacy_snapshot=set(result) == {"ok", "data"})
        confidence = 0.85 if claim_value is not None else (
            0.65 if source in {"wikipedia", "wikidata", "openstreetmap"} else 0.55
        )
        observation = {
            "claim_key": f"{entity}|{question}",
            "entity": entity,
            "question": question,
            "source": source,
            "value": data,
            "confidence": confidence,
            "attribution": result.get("attribution", ""),
            "raw_provider": source,
        }
        if claim_value is not None:
            observation["claim_value"] = claim_value
            observation["normalization"] = (
                "OPEN_METEO_DAILY_FORECAST_V1" if source == "open_meteo"
                else "OSRM_ROUTE_METRICS_V1"
            )
        return observation
