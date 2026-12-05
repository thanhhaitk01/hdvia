from __future__ import annotations
import os,sys,json,urllib.request,urllib.parse
from workflow_resilience import call_json,save_state

def github_actions_oidc_token(audience="hdvia-weather-watch"):
    request_url=os.getenv("ACTIONS_ID_TOKEN_REQUEST_URL","").strip()
    request_token=os.getenv("ACTIONS_ID_TOKEN_REQUEST_TOKEN","").strip()
    if not request_url or not request_token:
        return ""
    separator="&" if "?" in request_url else "?"
    url=request_url+separator+urllib.parse.urlencode({"audience":audience})
    req=urllib.request.Request(url,headers={"Authorization":"Bearer "+request_token,"User-Agent":"HDVIA-Workflow/1.0"})
    with urllib.request.urlopen(req,timeout=10) as response:
        payload=json.loads(response.read(100000).decode("utf-8"))
    return str(payload.get("value") or "")

if len(sys.argv)<4: raise SystemExit('usage: workflow_remote_refresh.py <name> <path> <limit>')
name,path,limit=sys.argv[1],sys.argv[2],int(sys.argv[3])
base_url=os.getenv('HDVIA_SELF_UPDATE_URL','')
if name=='weather-watch':
    try:
        token=github_actions_oidc_token()
    except Exception as exc:
        token=''
        oidc_error=type(exc).__name__
    else:
        oidc_error=None
    result=call_json(base_url,token,path,{'limit':limit},timeout=20,retries=2)
    if oidc_error and result.get('status')=='DEGRADED':
        result['reason']='OIDC_TOKEN_REQUEST_FAILED'
        result['error_type']=oidc_error
else:
    token=os.getenv('HDVIA_SELF_UPDATE_CRON_TOKEN','')
    result=call_json(base_url,token,path,{'limit':limit},timeout=20,retries=2)
status=result.get('status','DEGRADED')
save_state(name,status,endpoint=path,remote=result,mode='GITHUB_OIDC_REMOTE_REFRESH' if name=='weather-watch' else 'RESILIENT_REMOTE_REFRESH')
print(json.dumps(result,ensure_ascii=False))
if status=='DEGRADED':
    raise SystemExit(1)
raise SystemExit(0)
