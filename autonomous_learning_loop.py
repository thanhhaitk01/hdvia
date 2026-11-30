"""HDVIA BETA 2.1/2.4 scheduled autonomous learning loop."""
from __future__ import annotations
import json
from pathlib import Path
from intelligence_orchestrator import IntelligenceOrchestrator
BASE=Path(__file__).resolve().parent

def load(p, default):
    try:
        return json.loads(p.read_text(encoding="utf8"))
    except Exception:
        return default

def discover_entities():
    candidates=[]
    roots=[BASE/"data"/"warehouse",BASE/"data"/"acquisition"]
    preferred={"entity_registry.json","seed_v2.json","auto_seed.json","smart_knowledge_cache.json","candidates.json","continuous_learning_candidates.json"}
    files=[]
    for root in roots:
        if root.exists():
            files.extend([p for p in root.rglob("*.json") if p.name in preferred or "entity" in p.name.lower() or "seed" in p.name.lower()])
    for p in files:
        d=load(p,{})
        rows=[]
        if isinstance(d,dict):
            for key in ("entities","records","items"):
                if isinstance(d.get(key),list): rows.extend(d[key])
            if isinstance(d.get("profiles"),dict): rows.extend(d["profiles"].values())
        elif isinstance(d,list):
            rows=d
        for r in rows:
            if not isinstance(r,dict): continue
            name=r.get("name") or r.get("place") or r.get("target") or r.get("entity")
            if not name: continue
            candidates.append({
                "entity_id":r.get("entity_id") or r.get("id"),
                "name":str(name).strip(),
                "province":r.get("province",""),
                "lat":r.get("lat") or r.get("latitude"),
                "lon":r.get("lon") or r.get("lng") or r.get("longitude"),
                "entity_type":r.get("entity_type") or r.get("type"),
                "description":r.get("description") or r.get("summary") or "",
            })
    seen=set(); result=[]
    for e in candidates:
        key=e["name"].casefold()
        if key and key not in seen:
            seen.add(key); result.append(e)
    return result

def main():
    entities=discover_entities()
    orch=IntelligenceOrchestrator(BASE)
    result=orch.build_cycle(entities,limit_per_entity=40,max_tasks=300)
    result["execution"]=orch.execute_research_cycle(
        result,
        max_tasks=int(__import__("os").environ.get("HDVIA_RESEARCH_EXECUTION_CAP","12")),
        source_limit=int(__import__("os").environ.get("HDVIA_RESEARCH_SOURCE_LIMIT","5"))
    )
    result["entities_scanned"]=len(entities)
    path=BASE/"data"/"acquisition"/"autonomous_learning_loop.json"
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
    print(json.dumps({k:result[k] for k in ("ok","version","loop","questions","research","execution","entities_scanned") if k in result},ensure_ascii=False,indent=2))

if __name__=="__main__":
    main()
