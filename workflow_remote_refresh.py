from __future__ import annotations
import os,sys,json,urllib.request,urllib.parse,urllib.error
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
elif name=='self-update':
    # Bind the credential to the production host and this one endpoint.
    # No fallback to a long-lived secret, redirects, or alternate hosts.
    if base_url != 'https://www.hdvia.vn' or path != '/api/v1/self-update/run':
        result={'ok':False,'status':'DEGRADED','reason':'INVALID_SELF_UPDATE_TARGET'}
    else:
        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, req, fp, code, msg, headers, newurl):
                return None
        phase='OIDC_TOKEN'
        try:
            token=github_actions_oidc_token('hdvia-self-update')
            if not token:
                raise ValueError('missing_oidc_identity')
            phase='SELF_UPDATE_REQUEST'
            opener=urllib.request.build_opener(NoRedirect())
            req=urllib.request.Request(base_url+path,data=json.dumps({'limit':limit}).encode('utf-8'),method='POST',headers={'Authorization':'Bearer '+token,'Content-Type':'application/json','User-Agent':'HDVIA-Workflow/1.0'})
            with opener.open(req,timeout=40) as response:
                payload=json.loads(response.read(100000).decode('utf-8'))
                count=payload.get('count')
                processed=payload.get('processed')
                valid=(response.status==200 and payload.get('ok') is True and isinstance(count,int) and not isinstance(count,bool) and 0<=count<=limit and isinstance(processed,list) and len(processed)==count and all(isinstance(row,dict) and row.get('status')=='CANDIDATE' and row.get('candidate_stored') is True for row in processed))
                result={'ok':valid,'status':'SUCCESS' if valid else 'DEGRADED','http_status':response.status,'count':count if isinstance(count,int) else None,'reason':'NONE' if valid else 'SELF_UPDATE_RESULT_NOT_VERIFIED'}
        except Exception as exc:
            # Keep only non-sensitive diagnostic fields. A failed POST may
            # have changed remote state; never retry it blindly or use another
            # credential/host to bypass a failure.
            code=exc.code if isinstance(exc,urllib.error.HTTPError) else None
            code=code if type(code) is int and 100<=code<=599 else None
            action=('HOLD_AUTH_REVIEW' if phase=='OIDC_TOKEN' or code in (401,403)
                    else 'HOLD_REDIRECT_REVIEW' if code is not None and 300<=code<400
                    else 'REVIEW_REMOTE_RESULT_BEFORE_RETRY')
            result={'ok':False,'status':'DEGRADED','reason':'OIDC_OR_REMOTE_CALL_FAILED',
                    'error_type':type(exc).__name__,'phase':phase,
                    'http_status':code,'recovery_action':action}
else:
    token=os.getenv('HDVIA_SELF_UPDATE_CRON_TOKEN','')
    result=call_json(base_url,token,path,{'limit':limit},timeout=20,retries=2)
status=result.get('status','DEGRADED')
save_state(name,status,endpoint=path,remote=result,mode='GITHUB_OIDC_REMOTE_REFRESH' if name in ('weather-watch','self-update') else 'RESILIENT_REMOTE_REFRESH')
print(json.dumps(result,ensure_ascii=False))
if status=='DEGRADED':
    raise SystemExit(1)
raise SystemExit(0)
