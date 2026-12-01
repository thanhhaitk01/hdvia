from __future__ import annotations
import os,sys,json
from workflow_resilience import call_json,save_state
if len(sys.argv)<4: raise SystemExit('usage: workflow_remote_refresh.py <name> <path> <limit>')
name,path,limit=sys.argv[1],sys.argv[2],int(sys.argv[3])
token=os.getenv('HDVIA_SELF_UPDATE_CRON_TOKEN' if name=='self-update' else 'HDVIA_WEATHER_WATCH_TOKEN','')
result=call_json(os.getenv('HDVIA_SELF_UPDATE_URL',''),token,path,{'limit':limit},timeout=20,retries=2)
status=result.get('status','DEGRADED')
save_state(name,status,endpoint=path,remote=result,mode='RESILIENT_REMOTE_REFRESH')
print(json.dumps(result,ensure_ascii=False))
if status == 'DEGRADED':
    raise SystemExit(1)
raise SystemExit(0)
