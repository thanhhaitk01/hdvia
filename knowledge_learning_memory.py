"""HDVIA adaptive knowledge memory.

The memory is deliberately *not* model training. It records reusable query
patterns, aliases, related entities and source evidence from successful
research cycles. In production it is stored in the same SQLite runtime
store as HDVIA so a warm/cold application process can recover it. A JSON
fallback remains available for local/offline runs.

External evidence is always REFERENCE/CANDIDATE; this module never publishes
it as VERIFIED knowledge.
"""
from __future__ import annotations
import hashlib, json, os, re, sqlite3
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List

BASE = Path(__file__).resolve().parent
RUNTIME_DATA = Path(os.environ.get("HDVIA_RUNTIME_ROOT") or "/tmp/hdvia") / "data"
MEMORY_FILE = Path(os.getenv("HDVIA_LEARNING_MEMORY_FILE", str(RUNTIME_DATA / "learning_memory.json")))
LEARNING_DB = Path(os.getenv("HDVIA_LEARNING_DB", str(RUNTIME_DATA / "hdvia.db")))
MAX_DESTINATIONS = int(os.getenv("HDVIA_LEARNING_MAX_DESTINATIONS", "5000"))
MAX_QUERIES = int(os.getenv("HDVIA_LEARNING_MAX_QUERIES_PER_DEST", "100"))


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def norm(value: Any) -> str:
    return " ".join(re.findall(r"[\wÀ-ỹĐđ]+", str(value or "").lower(), flags=re.UNICODE)).strip()


def tokens(value: Any) -> List[str]:
    return [x for x in norm(value).split() if len(x) >= 3]


def _db_ready() -> bool:
    try:
        LEARNING_DB.parent.mkdir(parents=True, exist_ok=True)
        c = sqlite3.connect(str(LEARNING_DB), timeout=3)
        c.execute("""CREATE TABLE IF NOT EXISTS adaptive_knowledge_memory(
            destination_key TEXT PRIMARY KEY,
            record_json TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )""")
        c.commit(); c.close()
        return True
    except Exception:
        return False


def _db_load(key: str) -> Dict[str, Any]:
    if not _db_ready():
        return {}
    try:
        c=sqlite3.connect(str(LEARNING_DB), timeout=3)
        row=c.execute("SELECT record_json FROM adaptive_knowledge_memory WHERE destination_key=?", (key,)).fetchone()
        c.close()
        if row:
            value=json.loads(row[0])
            return value if isinstance(value, dict) else {}
    except Exception:
        pass
    return {}


def _db_save(key: str, record: Dict[str, Any]) -> bool:
    if not _db_ready():
        return False
    try:
        c=sqlite3.connect(str(LEARNING_DB), timeout=3)
        c.execute("INSERT OR REPLACE INTO adaptive_knowledge_memory(destination_key,record_json,updated_at) VALUES(?,?,?)",
                  (key, json.dumps(record, ensure_ascii=False), now()))
        c.commit(); c.close()
        return True
    except Exception:
        return False


def _load_json() -> Dict[str, Any]:
    try:
        data = json.loads(MEMORY_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {"version": "1.0", "destinations": {}}


def _save_json(data: Dict[str, Any]) -> None:
    MEMORY_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = MEMORY_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(MEMORY_FILE)


def _key(name: str) -> str:
    return norm(name) or hashlib.sha256(str(name).encode("utf-8")).hexdigest()[:16]


def _extract_terms(question: str, profile: Dict[str, Any]) -> List[str]:
    counter = Counter(tokens(question))
    for block in profile.get("knowledge_blocks") or []:
        counter.update(tokens(block.get("title")))
        counter.update(tokens(block.get("extract")))
    for entity in profile.get("related_entities") or []:
        counter.update(tokens(entity.get("label") or entity.get("title")))
    stop = {"cho", "của", "đến", "với", "này", "kia", "như", "thế", "nào", "hôm", "nay", "mai", "mùa", "không", "có", "là", "theo", "đi", "khách", "thường", "thích", "tôi", "mình", "giới", "thiệu"}
    return [term for term, count in counter.most_common(80) if term not in stop and count >= 1][:40]


def _load_record(key: str) -> Dict[str, Any]:
    record=_db_load(key)
    if record:
        return record
    data=_load_json()
    return (data.get("destinations") or {}).get(key, {})


def learn(*, destination: str, question: str = "", domain: str = "GENERAL_QA", profile: Dict[str, Any] | None = None) -> Dict[str, Any]:
    """Record useful patterns from a completed acquisition/answer cycle."""
    profile = profile or {}
    key = _key(destination)
    record = _load_record(key) or {
        "name": profile.get("canonical_name") or destination,
        "aliases": [], "keywords": [], "domains": {}, "queries": [],
        "entities": [], "sources": [], "last_learned_at": None,
    }
    aliases = [profile.get("canonical_name"), destination]
    entity = profile.get("entity_resolution") or {}
    aliases.extend(entity.get("aliases") or [])
    entities=[]
    for item in profile.get("related_entities") or []:
        label=item.get("label") or item.get("title")
        if label: entities.append(label)
    record["aliases"]=_merge_unique(record.get("aliases",[]),aliases,40)
    record["keywords"]=_merge_unique(record.get("keywords",[]),_extract_terms(question,profile),80)
    record["entities"]=_merge_unique(record.get("entities",[]),entities,80)
    record["sources"]=_merge_unique(record.get("sources",[]),profile.get("sources") or [],40)
    domain_key=norm(domain) or "general_qa"
    record.setdefault("domains",{})[domain_key]=int(record.setdefault("domains",{}).get(domain_key,0))+1
    q=" ".join(str(question or "").split())[:500]
    if q:
        qid=hashlib.sha256((key+"\n"+norm(q)+"\n"+domain_key).encode("utf-8")).hexdigest()[:20]
        queries=record.setdefault("queries",[])
        if not any(x.get("id")==qid for x in queries if isinstance(x,dict)):
            queries.insert(0,{"id":qid,"text":q,"domain":domain_key,"learned_at":now()})
            record["queries"]=queries[:MAX_QUERIES]
    record["last_learned_at"]=now()
    record["research_depth"]=profile.get("research_depth") or record.get("research_depth") or "BOUNDED"
    record["memory_status"]="REFERENCE"
    record["memory_version"]="2.0"
    if not _db_save(key,record):
        data=_load_json(); data.setdefault("version","2.0"); data.setdefault("destinations",{})[key]=record
        if len(data["destinations"])>MAX_DESTINATIONS:
            ordered=sorted(data["destinations"].items(),key=lambda kv:str((kv[1] or {}).get("last_learned_at","")),reverse=True)
            data["destinations"]=dict(ordered[:MAX_DESTINATIONS])
        data["updated_at"]=now(); _save_json(data)
    return record


def recall(destination: str) -> Dict[str, Any]:
    return _load_record(_key(destination))


def expand_queries(destination: str, *, domain: str = "GENERAL_QA", limit: int = 12) -> List[str]:
    r=recall(destination); values=[]
    values.extend(r.get("aliases") or []); values.extend(r.get("entities") or []); values.extend(r.get("keywords") or [])
    for item in r.get("queries") or []:
        if norm(item.get("domain")) in {"",norm(domain),"general_qa"}: values.extend(tokens(item.get("text")))
    out=[]; seen=set()
    for value in values:
        v=" ".join(str(value).split()).strip(); k=norm(v)
        if not v or not k or k in seen or k==norm(destination): continue
        seen.add(k); out.append(v)
        if len(out)>=limit: break
    return out


def status() -> Dict[str, Any]:
    try:
        if _db_ready():
            c=sqlite3.connect(str(LEARNING_DB),timeout=3)
            n=int(c.execute("SELECT COUNT(*) FROM adaptive_knowledge_memory").fetchone()[0]); c.close()
            return {"version":"2.0","destinations":n,"updated_at":now(),"storage":"sqlite","memory_file":str(LEARNING_DB)}
    except Exception: pass
    data=_load_json(); destinations=data.get("destinations") or {}
    return {"version":"2.0","destinations":len(destinations),"updated_at":data.get("updated_at"),"storage":"json-fallback","memory_file":str(MEMORY_FILE)}


def _merge_unique(existing: Iterable[Any], incoming: Iterable[Any], limit: int) -> List[str]:
    out=[]; seen=set()
    for value in list(existing)+list(incoming):
        v=" ".join(str(value or "").split()).strip(); k=norm(v)
        if v and k and k not in seen:
            seen.add(k); out.append(v)
        if len(out)>=limit: break
    return out
