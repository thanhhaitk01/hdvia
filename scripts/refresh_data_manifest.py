from __future__ import annotations
import json
from datetime import datetime,timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]; OUT=ROOT/'data/system/manifest.json'
now=lambda:datetime.now(timezone.utc).isoformat(timespec='seconds').replace('+00:00','Z')
stores={}
for p in sorted((ROOT/'data').rglob('*.json')):
    if p==OUT: continue
    try:
        obj=json.loads(p.read_text(encoding='utf8'))
        if isinstance(obj,dict):
            val=obj.get('records',obj.get('items',obj.get('profiles',{}))); count=len(val) if isinstance(val,(list,dict)) else 0
        elif isinstance(obj,list): count=len(obj)
        else: count=0
    except Exception: count=0
    stores[str(p.relative_to(ROOT))]={'exists':True,'bytes':p.stat().st_size,'record_count':count}
OUT.parent.mkdir(parents=True,exist_ok=True)
OUT.write_text(json.dumps({'schema_version':'1.0.0','updated_at':now(),'stores':stores},ensure_ascii=False,indent=2)+'\n',encoding='utf8')
print(json.dumps({'ok':True,'stores':len(stores)}))
