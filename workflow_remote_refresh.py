from __future__ import annotations
import os,sys,json
from workflow_resilience import call_json,save_state
if len(sys.argv)<4: raise SystemExit('usage: workflow_remote_refresh.py <name> <path> <limit>')
name,path,limit=sys.argv[1],sys.argv[2],int(sys.argv[3])
token=os.getenv('HDVIA_SELF_UPDATE_CRON_TOKEN' if name=='self-update' else 'HDVIA_WEATHER_WATCH_TOKEN','')
result=call_json(os.getenv('HDVIA_SELF_UPDATE_URL',''),token,path,{'limit':limit},timeout=20,retries=2)
save_state(name,result.get('status','DEGRADED'),endpoint=path,remote=result,mode='RESILIENT_REMOTE_REFRESH')
print(json.dumps(result,ensure_ascii=False)); raise SystemExit(0)
