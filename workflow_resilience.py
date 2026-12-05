from __future__ import annotations
import json, time, urllib.request
from datetime import datetime, timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parent
STATE_DIR=ROOT/'data'/'system'/'workflow_state'
def now(): return datetime.now(timezone.utc).isoformat(timespec='seconds').replace('+00:00','Z')
def save_state(name,status,**extra):
    STATE_DIR.mkdir(parents=True,exist_ok=True); p=STATE_DIR/(name+'.json')
    payload={'workflow':name,'status':status,'updated_at':now(),**extra}
    tmp=p.with_suffix('.tmp'); tmp.write_text(json.dumps(payload,ensure_ascii=False,indent=2)+'\n',encoding='utf8'); tmp.replace(p); return payload
def call_json(url,token,path,body,timeout=20,retries=2):
    if not url or not token: return {'ok':True,'status':'DEGRADED','reason':'MISSING_SECRET','path':path}
    data=json.dumps(body).encode('utf8'); target=url.rstrip('/')+path; last=''
    for attempt in range(retries+1):
        try:
            req=urllib.request.Request(target,data=data,method='POST',headers={'Authorization':'Bearer '+token,'Content-Type':'application/json','User-Agent':'HDVIA-Workflow/1.0'})
            with urllib.request.urlopen(req,timeout=timeout) as r:
                raw=r.read(2000000).decode(r.headers.get_content_charset() or 'utf8')
                try: payload=json.loads(raw)
                except Exception: payload={'raw':raw[:1000]}
                http_ok=200<=r.status<300
                remote_ok=payload.get('ok',True) if isinstance(payload,dict) else True
                remote_status=payload.get('status') if isinstance(payload,dict) else None
                healthy=http_ok and remote_ok is not False and remote_status not in ('DEGRADED','FAILED','ERROR')
                return {'ok':healthy,'status':'SUCCESS' if healthy else 'DEGRADED','http_status':r.status,'response':payload}
        except Exception as exc:
            last=str(exc)[:500]
            if attempt<retries: time.sleep(2**attempt)
    return {'ok':True,'status':'DEGRADED','reason':'REMOTE_CALL_FAILED','error':last,'path':path}
