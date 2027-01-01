"""Read an exact public article for an explicitly approved stable research task.

The existing orchestrator/ledger consumes bounded source excerpts as candidates.
A title match and an excerpt are not proof of identity, claim truth, or reuse
permission. No external model, arbitrary URL, promotion, or extra provider call.
"""
from __future__ import annotations
import re
from research_brain import requested_claim_scopes, task_identity
from source_registry import free_reference_access, source_keys_for
from provider_budget import provider_budget, can_wait
from public_apis import PublicProvider

BASE = "https://vi.wikipedia.org"
ARTICLE_ADAPTERS = {
    "wikipedia": (BASE, "Wikimedia / Wikipedia contributors"),
    "wikivoyage": ("https://vi.wikivoyage.org", "Wikivoyage contributors"),
}


def adapter_candidates(task, source_domain):
    """Fixed compatible adapters, current registry policy and explicit bounds.

    A legacy generic scoped grant retains its Wikipedia-only meaning. An
    explicit review allowlist can select the already registered compatible
    Wikivoyage adapter, never an arbitrary endpoint or new publisher grant.
    Both are Wikimedia family; this is not independent corroboration.
    """
    from source_registry import SOURCES
    from research_brain import claim_qualifiers
    if claim_qualifiers(task) or task.get("related_entity_id"):
        return []
    explicit=task.get("review_lane") is True or "review_source_allowlist" in task
    allow=task.get("review_source_allowlist")
    if explicit:
        if not isinstance(allow,list) or not all(isinstance(x,str) for x in allow):
            return []
    else:
        allow=["wikipedia"]
    return [key for key,(base,_) in ARTICLE_ADAPTERS.items()
            if key in allow and key in source_keys_for(source_domain)
            and free_reference_access(key)=="FREE_REFERENCE_CANDIDATE"
            and SOURCES[key]["base_url"]==base+"/w/api.php"]

SUPPORTED = {"HISTORY", "CULTURE", "FOOD", "GEOGRAPHY", "ARCHITECTURE",
             "RELIGION", "NATURE", "PEOPLE", "TOURISM", "DESTINATION", "GUIDE"}
# Section selection is deliberately conservative. The exact requested facets
# remain attached to each review task; the text is never a normalized claim.
FACET_TERMS = {
    "overview": ("tổng quan", "giới thiệu"),
    "topic:31/migration": ("di cư", "dân cư", "dân số"),
    "topic:09": ("lịch sử","hình thành","thời kỳ"),
    "topic:12": ("lịch sử","sự kiện"),
    "topic:15": ("danh nhân","nhân vật","người nổi tiếng"),
    "topic:18": ("văn hóa","phong tục"),
    "topic:18/customs": ("phong tục","tập quán","phong tục tập quán"),
    "topic:25": ("làng nghề","nghề truyền thống","nghề thủ công","thủ công truyền thống"),
    "topic:26": ("ẩm thực","đặc sản","món ăn"),
    "topic:26/origin": ("ẩm thực","đặc sản","nguồn gốc"),
    "topic:26/serving": ("ẩm thực","đặc sản","cách thưởng thức"),
    "topic:01": ("địa lý","vị trí"),
    "topic:02": ("địa hình","địa chất"),
    "topic:16": ("di tích","di sản"),
    "topic:20": ("tôn giáo","tín ngưỡng"),
    "topic:27": ("kiến trúc","di tích"),
    "topic:36": ("du lịch","thắng cảnh","tham quan"),
    "topic:08": ("thiên nhiên","hệ sinh thái"),
}


def _result(state, sources=(), observations=()):
    sources, observations = list(sources), list(observations)
    return {"ok": any(row["ok"] for row in sources), "sources": sources,
            "observations": observations, "observation_count": len(observations),
            "coordinate_resolution": "NOT_REQUESTED",
            "execution_ok": any(row["ok"] for row in sources),
            "reference_review": {"status": state, "reference_only": True,
                "network_reachable": any(row["ok"] for row in sources),
                "article_read": state in {"HOLD_CLAIM_REVIEW","HOLD_TOPIC_SECTION_MISSING"},
                "claim_verified": False, "publication_authorized": False,
                "reference_count": len(observations)}}


def _spans(text, scopes):
    """Select at most one short contiguous source excerpt per exact facet."""
    if not isinstance(text, str) or len(text) > 500000:
        return []
    from knowledge_recognition import normalize
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    # Every heading ends the preceding excerpt, even an unrecognized
    # subheading. Never borrow a child section to fill a short parent.
    boundaries = list(re.finditer(r"(?m)^[ \t]*=[^\n]*", text))
    sections = []
    for i, boundary in enumerate(boundaries):
        heading = re.fullmatch(r"[ \t]*(={2,6})([^=\n]+)\1[ \t]*", boundary[0])
        if not heading:
            continue
        label = heading[2].strip()
        end = boundaries[i+1].start() if i+1 < len(boundaries) else len(text)
        sections.append((normalize(label), label, boundary.end(), end))

    def excerpt(start, end):
        words = text[start:end].split(None, 18)
        value = " ".join(words[:18])
        return value if len(words) >= 8 and len(value) <= 300 else None

    out = []
    for scope in scopes[:4]:
        topic = scope["topic_id"]
        if topic == "overview":
            if lead := excerpt(0, boundaries[0].start() if boundaries else len(text)):
                out.append((topic, "Tổng quan", lead))
            continue
        terms = {normalize(t) for t in FACET_TERMS.get(topic, ())}
        choice = None
        for title, label, start, end in sections:
            # Prefer a dedicated heading over a mention in another heading.
            if title not in terms and (choice or not any(
                    " " + t + " " in " " + title + " " for t in terms)):
                continue
            if span := excerpt(start, end):
                choice = (topic, label[:100], span)
                if title in terms:
                    break
        if choice:
            out.append(choice)
    return out


def collect(task, *, limit=5, provider_factory=PublicProvider):
    from research_brain import claim_qualifiers
    # The article section adapter cannot resolve qualified periods or units.
    # Keep the task for a compatible reviewed adapter rather than read the
    # generic article and lose the requested constraint.
    if claim_qualifiers(task) or task.get("related_entity_id"):
        # This adapter does not bind an assertion to a second subject.
        return _result("HOLD_APPROVED_SCOPED_RESEARCH")
    scopes = requested_claim_scopes(task)
    # Craft is an economic intent in the current answer engine but its
    # reference acquisition is a cultural-heritage facet. Do not broaden
    # the legacy economy domain to arbitrary historical/statistical reads.
    craft_economy=(task.get("domain")=="ECONOMY" and bool(scopes)
                   and all(s["topic_id"]=="topic:25" for s in scopes))
    source_domain="CULTURE" if craft_economy else task.get("domain")
    if (not scopes or source_domain not in SUPPORTED
            or task.get("task_id") != task_identity(task)
            or task.get("review_only") is True
            or task.get("execution_authorized") is not True
            or task.get("source_read_authorized") is not True
            or task.get("publication_policy") != "REVIEW_REQUIRED"
            or task.get("curator_approved_for_publication") is not False
            or task.get("national_scope_id")
            or str(task.get("question_id") or "").startswith("national:")
            or str(task.get("parent_question_id") or "").startswith("national:")
            or type(limit) is not int or not 2 <= limit <= 10):
        return _result("HOLD_APPROVED_SCOPED_RESEARCH")
    candidates=adapter_candidates(task,source_domain)
    if not candidates:
        return _result("HOLD_SOURCE_ALLOWLIST" if task.get("review_lane") is True
                       or "review_source_allowlist" in task else "HOLD_APPROVED_SCOPED_RESEARCH")
    from knowledge_recognition import recognize, normalize
    name = task.get("entity")
    if not isinstance(name,str) or not 0 < len(name) <= 120:
        return _result("HOLD_IDENTITY")
    recognition = recognize(name)
    entities = recognition.get("entities") or []
    if (len(entities) != 1 or recognition.get("ambiguities") or recognition.get("unresolved_specific")
            or entities[0].get("entity_id") != task.get("entity_id")
            or entities[0].get("name") != name or not entities[0].get("is_geographic")
            or entities[0].get("recognition_status") == "PENDING_OFFICIAL_RECONCILIATION"):
        return _result("HOLD_IDENTITY")
    terms = list(dict.fromkeys(t for s in scopes if s["topic_id"] != "overview" for t in FACET_TERMS.get(s["topic_id"], ())[:1]))
    if not terms and not any(s["topic_id"] == "overview" for s in scopes):
        return _result("HOLD_UNSUPPORTED_FACET")
    # One publisher-family attempt per bounded task. An unavailable
    # Wikimedia family is not retried through an alias of the same family.
    source=candidates[0]
    base,attribution=ARTICLE_ADAPTERS[source]
    provider = provider_factory(source,base,attribution)
    sources=[]
    def get(params):
        result = provider.get("/w/api.php",{**params,"format":"json","maxlag":5},
                              timeout=5,max_attempts=1,follow_redirects=False)
        raw=result.get("data")
        ok=result.get("ok") is True and isinstance(raw,dict) and not raw.get("error")
        # Store transport receipt, not the response body or untrusted search HTML.
        receipt={k:result.get(k) for k in ("status_code","fetched_at","attempts","failure_class")}
        sources.append({"source":source,"ok":ok,"result":{**receipt,"ok":ok,
                           "data":{"reference_only":True} if ok else None}})
        return raw if ok else {}
    with provider_budget(12):
        raw=get({"action":"query","list":"search","srsearch":name if any(s["topic_id"] == "overview" for s in scopes) else name+" "+" ".join(terms[:2]),
                 "srlimit":3,"srprop":""})
        query=raw.get("query")
        hits=query.get("search") if isinstance(query,dict) else []
        exact=[h for h in hits[:3] if isinstance(h,dict) and type(h.get("pageid")) is int
               and 0<h["pageid"]<10**16 and isinstance(h.get("title"),str)
               and normalize(h["title"])==normalize(name)] if isinstance(hits,list) else []
        if len({h["pageid"] for h in exact})!=1:
            return _result("HOLD_REFERENCE_IDENTITY",sources)
        if not can_wait(1.0):
            return _result("HOLD_TIME_BUDGET",sources)
        pid=exact[0]["pageid"]
        raw=get({"action":"query","pageids":pid,"prop":"info|pageprops|extracts",
                 "explaintext":1,"exsectionformat":"wiki"})
        query=raw.get("query")
        pages=query.get("pages") if isinstance(query,dict) else {}
        page=pages.get(str(pid)) if isinstance(pages,dict) else None
        if (not isinstance(page,dict) or page.get("pageid")!=pid or "missing" in page
                or "disambiguation" in (page.get("pageprops") or {})
                or not isinstance(page.get("title"),str)
                or normalize(page["title"])!=normalize(name)
                or type(page.get("lastrevid")) is not int or page["lastrevid"]<=0):
            return _result("HOLD_ARTICLE_SCOPE",sources)
        revision=page["lastrevid"]
        url=base+"/w/index.php?oldid="+str(revision)
        observations=[]
        for topic, heading, excerpt in _spans(page.get("extract"),scopes):
            observations.append({"source":source,"source_family":"wikimedia",
                "source_url":url,"revision_id":revision,"entity_id":task["entity_id"],
                "entity":name,"domain":task["domain"],"topic_id":topic,
                "question":task["question"],"claim_key":task["question"],
                "confidence":0.0,"attribution":attribution+"; CC BY-SA; source review required",
                "accessed_at":sources[-1]["result"].get("fetched_at"),
                "value":{"reference_only":True,"title":heading,"extract":excerpt,
                         "page_id":pid,"revision":revision}})
        return _result("HOLD_CLAIM_REVIEW" if observations else "HOLD_TOPIC_SECTION_MISSING",sources,observations)
