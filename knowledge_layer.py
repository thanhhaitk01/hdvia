"""HDVIA Knowledge Layer V1.

A deterministic, reviewable knowledge retrieval layer for the Beta 1.8.4
assistant. This is retrieval from curated source data, not model training.
"""
import json
import os
import re
from functools import lru_cache

from destination_catalog import DESTINATIONS
from province_data import PROVINCES_CURRENT

BASE = os.path.dirname(__file__)
KNOWLEDGE_FILE = os.path.join(BASE, "data", "knowledge_base.json")
WAREHOUSE_KPD_FILE = os.path.join(BASE, "data", "warehouse", "khamphadisan_seed_2026.json")
VERIFIED_KNOWLEDGE_FILE = os.path.join(BASE, "data", "warehouse", "validated_knowledge.jsonl")

TYPED_SEED_FILE = os.path.join(BASE, "data", "warehouse", "typed_knowledge_seed_v3.json")
# Port candidate only: the old typed seed is deliberately not installed before evidence review.


def _file_revision(path):
    """Metadata check only; no full-file read on a cache hit."""
    try:
        st=os.stat(path)
        return (str(path),st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns,st.st_ctime_ns)
    except OSError:
        return (str(path),None)

def load_typed_claims():
    # Owner-authorized isolated evaluation only. No staging publication or
    # production fallback; all three gates must be present.
    seed = TYPED_SEED_FILE
    if (os.environ.get("VERCEL_ENV") == "preview"
            and os.environ.get("HDVIA_BETA3_COGNITION_PREVIEW") == "1"
            and os.environ.get("HDVIA_PREVIEW_TYPED_SEED") == "1"):
        seed = os.path.join(BASE, "data", "staging", "beta3", "typed_knowledge_seed_v3.json")
    return _load_typed_claims_revision(_file_revision(seed),_file_revision(VERIFIED_KNOWLEDGE_FILE))

@lru_cache(maxsize=1)
def _load_typed_claims_revision(seed_revision,ledger_revision):
    """Latest explicitly typed claims only; never infer topic IDs from text.

    Older ledger entries remain available through the legacy reader. This
    reader is the strict path for the 3.0 cognition planner.
    """
    latest={}
    # Reviewed source-backed claims are shipped as a separate versioned seed.
    # Later ledger revisions can replace/revoke the same ID; no fallback to
    # an earlier verified revision if the latest record is revoked.
    try:
        with open(seed_revision[0], encoding="utf-8") as stream:
            seed=json.load(stream)
        for row in seed.get("records",[]):
            if isinstance(row,dict) and row.get("knowledge_id"):
                latest[row["knowledge_id"]]=row
    except (OSError,ValueError,TypeError):
        pass
    try:
        with open(ledger_revision[0], encoding="utf-8") as stream:
            for line in stream:
                try: row=json.loads(line)
                except (ValueError, TypeError): continue
                if isinstance(row,dict) and row.get("knowledge_id"):
                    latest[row["knowledge_id"]]=row
    except OSError:
        pass
    return tuple(row for row in latest.values() if row.get("entity_id") and row.get("topic_id") and row.get("status")=="VERIFIED")

# Preserve the existing test/admin cache-clear interface.
load_typed_claims.cache_clear = _load_typed_claims_revision.cache_clear
load_typed_claims.cache_info = _load_typed_claims_revision.cache_info



@lru_cache(maxsize=1)
def load_reference_warehouse():
    """Load compact, source-attributed reference records for destination QA.

    These are not model-training data and are not treated as verified facts merely
    because they came from an editorial travel source.
    """
    try:
        with open(WAREHOUSE_KPD_FILE, "r", encoding="utf-8") as f:
            return json.load(f).get("records", [])
    except (FileNotFoundError, json.JSONDecodeError):
        return []


def _tokens(text):
    return set(re.findall(r"[\wÀ-ỹĐđ]+", (text or "").lower(), flags=re.UNICODE))


@lru_cache(maxsize=1)
def load_knowledge():
    with open(KNOWLEDGE_FILE, "r", encoding="utf-8") as f:
        data = json.load(f)
    return data


@lru_cache(maxsize=1)
def load_verified_knowledge():
    """Load only source-backed claims explicitly promoted as VERIFIED.

    The append-only promotion ledger is the bridge from validated research
    into visitor-facing retrieval. Candidates and editorial references remain
    excluded from this index.
    """
    rows = []
    try:
        with open(VERIFIED_KNOWLEDGE_FILE, "r", encoding="utf-8") as stream:
            for line in stream:
                if not line.strip():
                    continue
                try:
                    record = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if not isinstance(record, dict) or str(record.get("status") or "").upper() != "VERIFIED":
                    continue
                value = str(record.get("value") or "").strip()
                entity = str(record.get("entity") or record.get("place") or "").strip()
                if not value or not entity:
                    continue
                question = str(record.get("question") or "").strip()
                domain = str(record.get("domain") or "").strip()
                rows.append({
                    "id": record.get("knowledge_id") or record.get("record_id") or "",
                    "destination": entity,
                    "place": entity,
                    "title": question or f"{entity} – {domain or 'tri thức đã xác minh'}",
                    "category": domain,
                    "topic": domain,
                    "summary": value[:4000],
                    "content": value[:12000],
                    "keywords": [entity, domain, question],
                    "source": "HDVIA Verified Knowledge Warehouse",
                    "source_type": "verified_knowledge",
                    "status": "VERIFIED",
                    "updated_at": record.get("updated_at"),
                    "provenance": record.get("provenance") or [],
                    "sources": record.get("sources") or [],
                })
    except OSError:
        return []
    return rows


@lru_cache(maxsize=1)
def _knowledge_index():
    """Pre-tokenize curated entries so repeated HDV questions stay fast.

    The index is deterministic and read-only; it changes retrieval performance,
    not the underlying knowledge or ranking semantics.
    """
    rows=[]
    for item in list(load_knowledge().get("entries", [])) + load_reference_warehouse() + load_verified_knowledge():
        hay = " ".join([
            item.get("title", ""), item.get("destination", ""),
            item.get("category", ""), item.get("summary", ""),
            " ".join(item.get("keywords", [])), item.get("content", "")
        ]).lower()
        if not item.get("summary"):
            item = {**item, "summary": item.get("content", "")[:600], "id": item.get("id") or item.get("knowledge_id", "")}
        rows.append((item, _tokens(hay)))
    return tuple(rows)


@lru_cache(maxsize=4096)
def _search_knowledge_cached(query_norm: str, limit: int, intent: str = ""): 
    """Rank evidence by semantic signals instead of raw token count.

    Signals: exact phrase, place/topic overlap, curated-source priority and
    freshness/status. This is deterministic retrieval, not model training.
    """
    q = _tokens(query_norm)
    if not q:
        return ()
    intent_map = {
        "HISTORY": {"lịch sử", "di sản", "triều đại", "vua", "chiến tranh"},
        "CULTURE": {"văn hóa", "phong tục", "truyền thống", "di sản"},
        "FOOD": {"ẩm thực", "món ăn", "đặc sản", "ăn gì", "nhà hàng"},
        "GUIDE_SCRIPT": {"thuyết minh", "giới thiệu", "kịch bản", "nói với khách"},
        "DESTINATION": {"điểm đến", "tham quan", "nổi tiếng", "có gì", "check-in"},
        "EXPERIENCE": {"kinh nghiệm", "trải nghiệm", "mẹo", "lưu ý"},
        "FESTIVAL": {"lễ hội", "sự kiện", "ngày hội"},
        "CURRENT_EVENTS": {"hôm nay", "ngày mai", "đang diễn ra", "sự kiện"},
        "ITINERARY": {"lịch trình", "hành trình", "3 ngày", "4 ngày", "5 ngày"},
    }
    wanted = intent_map.get(intent, set())
    scored = []
    for item, t in _knowledge_index():
        title = (item.get("title") or "").lower()
        dest = (item.get("destination") or item.get("place") or "").lower()
        topic = (item.get("category") or item.get("topic") or "").lower()
        keywords = " ".join(item.get("keywords", [])).lower()
        hay = " ".join([title, dest, topic, keywords, item.get("summary", ""), item.get("content", "")]).lower()
        overlap = len(q & t)
        if not overlap:
            continue
        score = overlap * 1.0
        # Exact phrase is a much stronger signal than isolated words.
        if query_norm in hay:
            score += 4.0
        for phrase in wanted:
            if phrase in hay:
                score += 1.5
        if dest and dest in query_norm:
            score += 3.0
        if topic and any(tok in topic for tok in q):
            score += 1.0
        status = str(item.get("status", "VERIFIED")).upper()
        source = str(item.get("source", ""))
        if source == "HDVIA Destination Catalog":
            score += 2.0
        elif status == "REFERENCE":
            score += 0.5
        elif status == "DISCOVERY_SOURCE":
            score -= 0.25
        scored.append((score, item))
    scored.sort(key=lambda x: (-x[0], x[1].get("id", x[1].get("knowledge_id", ""))))
    return tuple(item for _, item in scored[:limit])



def _norm(s):
    return " ".join(re.findall(r"[\wÀ-ỹĐđ]+", (s or "").lower(), flags=re.UNICODE))


@lru_cache(maxsize=4096)
def catalog_entries(query=""):
    """Return structured catalog knowledge when curated KB has no direct hit.

    This is intentionally limited to fields already present in the destination/province
    catalog. It never fabricates historical or cultural facts for a place that lacks
    curated fields.
    """
    q=_norm(query)
    out=[]
    for d in DESTINATIONS:
        # Only an exact destination identity may load its destination catalog.
        # A landmark highlight must never inherit the parent city's full profile.
        names=[d.get("name", ""), d.get("slug", "")]
        if q and any(_norm(n) == q for n in names if _norm(n)):
            out.append({"id":"catalog-"+d["slug"],"destination":d["name"],"category":"Destination Catalog",
                        "title":d["name"]+" – hồ sơ điểm đến",
                        "summary":d.get("overview", ""), "content":d.get("overview", ""),
                        "keywords":names, "catalog":d, "source":"HDVIA Destination Catalog"})
    for p in PROVINCES_CURRENT:
        # Tourism hubs are recognized as related places elsewhere; they are not
        # interchangeable with the province's own catalog record.
        names=[p.get("name", ""), *(p.get("aliases") or [])]
        if q and any(_norm(n) == q for n in names if _norm(n)):
            out.append({"id":"province-"+p["slug"],"destination":p["name"],"category":"Vietnam Tourism Coverage",
                        "title":p["name"]+" – phạm vi du lịch",
                        "summary":f"{p.get('name','')} thuộc {p.get('region','')}. Các trung tâm/địa danh du lịch được registry nhận diện gồm: {', '.join(p.get('tourism_hubs') or [])}.",
                        "content":"Đây là dữ liệu nhận diện và phạm vi coverage; chưa phải bộ thuyết minh đã kiểm duyệt cho từng địa danh.",
                        "keywords":names, "catalog":p, "source":"HDVIA Vietnam Coverage Registry"})
    return out

@lru_cache(maxsize=1024)
def _exact_place_claims(names):
    """Return curated/verified claims for exact entities, independent of global top-k."""
    accepted = set(names)
    return tuple(item for item, _ in _knowledge_index()
                 if _norm(item.get("destination") or item.get("place") or "") in accepted
                 and str(item.get("status", "VERIFIED")).upper() == "VERIFIED"
                 and item.get("source_type") != "editorial_reference")


def exact_place_claims(names):
    normalized = tuple(sorted({_norm(str(name)) for name in names if name}))
    return list(_exact_place_claims(normalized)) if normalized else []


def search_knowledge(query, limit=5, intent=None):
    """Return relevant curated entries with deterministic cached retrieval."""
    query_norm = _norm(query)
    if not query_norm:
        return []
    result = list(_search_knowledge_cached(query_norm, limit, intent or ""))
    # Always retain a catalog/province identity hit when the place is known;
    # editorial references must not crowd out the authoritative coverage registry.
    catalog_hits = catalog_entries(query)
    if catalog_hits and not any((h.get("source") in ("HDVIA Vietnam Coverage Registry", "HDVIA Destination Catalog") or str(h.get("id","")).startswith(("catalog-","province-"))) for h in result):
        if len(result) >= limit:
            result = result[:max(0, limit-1)] + catalog_hits[:1]
        else:
            result.append(catalog_hits[0])

    if len(result) < limit:
        seen={item.get("id") for item in result}
        for item in load_reference_warehouse():
            hay = _tokens(" ".join([item.get("title",""), item.get("place",""), item.get("topic",""), item.get("content",""), " ".join(item.get("keywords",[]))]))
            if query_norm and len(_tokens(query_norm) & hay) > 0 and item.get("knowledge_id") not in seen:
                result.append({**item, "id": item.get("knowledge_id"), "category": item.get("topic"), "summary": item.get("content",""), "destination": item.get("place",""), "status": item.get("status"), "source_type":"editorial_reference"})
                seen.add(item.get("knowledge_id"))
                if len(result)>=limit: break
        for item in catalog_hits:
            if item.get("id") not in seen:
                result.append(item); seen.add(item.get("id"))
                if len(result)>=limit: break
    return result


def answer_from_knowledge(query, limit=3):
    """Build reader-facing prose only from curated/verified knowledge.

    Editorial references remain attached to the returned evidence for internal
    review, but their titles, publisher names and raw excerpts are never rendered.
    """
    hits = search_knowledge(query, limit=limit)
    if not hits:
        return None, []
    approved = [
        item for item in hits
        if str(item.get("status", "VERIFIED")).upper() == "VERIFIED"
        and item.get("source_type") != "editorial_reference"
    ]
    if not approved:
        return "HDVIA hiện chưa có đủ thông tin đã được thẩm định để trình bày nội dung này.", hits
    lines = []
    for item in approved:
        catalog = item.get("catalog") or {}
        title = str(catalog.get("name") or item.get("destination") or "").strip()
        detail = str(item.get("summary") or item.get("content") or "").strip()
        if detail:
            lines.append(f"{title}: {detail}" if title else detail)
    return ("\n".join(lines) if lines else "HDVIA hiện chưa có đủ thông tin đã được thẩm định để trình bày nội dung này."), hits
