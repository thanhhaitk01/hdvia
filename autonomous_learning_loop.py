"""HDVIA BETA 2.1 scheduled autonomous learning loop.

Reads known entities from the warehouse, generates bounded questions and
research tasks, and persists the queue. Collection/validation remains handled
by the existing acquisition and warehouse pipeline.
"""
from __future__ import annotations
import json
from pathlib import Path
from intelligence_orchestrator import IntelligenceOrchestrator
BASE=Path(__file__).resolve().parent

def load(p, default):
    try:return json.loads(p.read_text(encoding='utf8'))
    except Exception:return default

def discover_entities():
    out=[]
    for p in [BASE/'data'/'warehouse'/'entity_registry.json', BASE/'data'/'warehouse'/'seed_v2.json', BASE/'data'/'warehouse'/'auto_seed.json', BASE/'data'/'warehouse'/'smart_knowledge_cache.json']:
        d=load(p,{})
        rows=d.get('entities',[]) if isinstance(d,dict) else []
        if not rows and isinstance(d,dict): rows=d.get('records',[])
        if isinstance(d,dict) and isinstance(d.get('profiles'),dict): rows=list(d['profiles'].values())
        for r in rows:
            if isinstance(r,dict) and (r.get('name') or r.get('place') or r.get('target')):
                out.append({'entity_id':r.get('entity_id'),'name':r.get('name') or r.get('place') or r.get('target'),'province':r.get('province',''),'lat':r.get('lat'),'lon':r.get('lon')})
    seen=set(); result=[]
    for e in out:
        k=str(e['name']).strip().lower()
        if k and k not in seen: seen.add(k); result.append(e)
    return result

def main():
    entities=discover_entities()
    orch=IntelligenceOrchestrator(BASE)
    result=orch.build_cycle(entities,limit_per_entity=40,max_tasks=300)
    execution=orch.execute_research_cycle(result, max_tasks=int(__import__("os").environ.get("HDVIA_RESEARCH_EXECUTION_CAP","12")), source_limit=int(__import__("os").environ.get("HDVIA_RESEARCH_SOURCE_LIMIT","5")))
    result["execution"]=execution
    path=BASE/'data'/'acquisition'/'autonomous_learning_loop.json'; path.parent.mkdir(parents=True,exist_ok=True); path.write_text(json.dumps({**result,'entities_scanned':len(entities)},ensure_ascii=False,indent=2)+'\n',encoding='utf8')
    print(json.dumps({k:result[k] for k in ('ok','version','loop','questions','research') if k in result},ensure_ascii=False,indent=2))
if __name__=='__main__':main()
