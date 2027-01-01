from __future__ import annotations
import os,sys,json,urllib.request,urllib.parse,urllib.error
from workflow_resilience import NoRedirect,call_json,save_state,valid_weather_refresh
from capacity_control import LIMITS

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
tracked_weather=name=="weather-watch" and os.getenv("HDVIA_REQUIRE_EXACT_VERSION")=="1"
payload=None
if name=='weather-watch' and (base_url != 'https://hdvia.vn' or path != '/api/v1/weather-watch/refresh'):
    result={'ok':False,'status':'DEGRADED','reason':'INVALID_WEATHER_TARGET'}
elif tracked_weather and not 1<=limit<=LIMITS["weather"]:
    result={'ok':False,'status':'DEGRADED','reason':'WEATHER_CAPACITY_HOLD'}
elif name=='weather-watch':
    try:
        token=github_actions_oidc_token()
    except Exception as exc:
        token=''
        oidc_error=type(exc).__name__
    else:
        oidc_error=None
    result=call_json(base_url,token,path,{'limit':limit,**({'expected_sha':os.environ['GITHUB_SHA']} if os.getenv('HDVIA_REQUIRE_EXACT_VERSION')=='1' else {})},timeout=20,validate=valid_weather_refresh)
    # The public workflow needs counters only, never tracked place names.
    payload = result.pop("response", None)
    if result.get("ok") is True:
        count = payload.get("count") if isinstance(payload, dict) else None
        if type(count) is not int or not 0 <= count <= limit:
            result = {"ok": False, "status": "DEGRADED", "reason": "INVALID_WEATHER_COUNT"}
        else:
            result["count"] = count
    if result.get('status') == 'DEGRADED':
        if oidc_error:
            result.update(reason='OIDC_TOKEN_REQUEST_FAILED', error_type=oidc_error)
        phase = 'OIDC_TOKEN' if not token else 'WEATHER_REFRESH_REQUEST'
        action = ('HOLD_AUTH_REVIEW' if not token or result.get('http_status') in (401, 403)
                  else 'REVIEW_REMOTE_RESULT_BEFORE_RETRY')
        result.update(phase=phase, recovery_action=action)
elif name=='self-update':
    # Bind the credential to the production host and this one endpoint.
    # No fallback to a long-lived secret, redirects, or alternate hosts.
    if base_url != 'https://hdvia.vn' or path != '/api/v1/self-update/run':
        result={'ok':False,'status':'DEGRADED','reason':'INVALID_SELF_UPDATE_TARGET'}
    else:
        phase='OIDC_TOKEN'
        try:
            token=github_actions_oidc_token('hdvia-self-update')
            if not token:
                raise ValueError('missing_oidc_identity')
            phase='SELF_UPDATE_REQUEST'
            opener=urllib.request.build_opener(NoRedirect())
            req=urllib.request.Request(base_url+path,data=json.dumps({'limit':limit,**({'expected_sha':os.environ['GITHUB_SHA']} if os.getenv('HDVIA_REQUIRE_EXACT_VERSION')=='1' else {})}).encode('utf-8'),method='POST',headers={'Authorization':'Bearer '+token,'Content-Type':'application/json','User-Agent':'HDVIA-Workflow/1.0'})
            with opener.open(req,timeout=40) as response:
                payload=json.loads(response.read(100000).decode('utf-8'))
                if not isinstance(payload, dict):
                    payload = {}
                count=payload.get('count')
                processed=payload.get('processed')
                held=payload.get('held',0)
                valid=(response.status==200 and payload.get('ok') is True and type(held) is int and held==0 and isinstance(count,int) and not isinstance(count,bool) and 0<=count<=limit and isinstance(processed,list) and len(processed)==count and all(isinstance(row,dict) and row.get('status')=='CANDIDATE' and row.get('candidate_stored') is True for row in processed))
                result={'ok':valid,'status':'SUCCESS' if valid else 'DEGRADED','http_status':response.status,'count':count if type(count) is int and 0 <= count <= limit else None,
                        'reason':'NONE' if valid else 'SELF_UPDATE_RESULT_NOT_VERIFIED'}
                if not valid:
                    result.update(phase=phase, recovery_action='REVIEW_REMOTE_RESULT_BEFORE_RETRY')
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
elif name in ('online-review','adaptive-review','campaign-review'):
    adaptive=name=='adaptive-review'
    campaign=name=='campaign-review'
    if campaign:
        from online_training_campaign import valid_receipt, MAX_CASES
    elif adaptive:
        from online_adaptive_review import valid_receipt, MAX_CASES
    else:
        from online_learning_review import valid_receipt, MAX_CASES
    # The old production handler would not understand this read-only mode.
    # Never send the POST unless /__version matches this exact reviewed SHA.
    sha=os.getenv("GITHUB_SHA","").lower()
    phase="VERSION_PREFLIGHT"
    try:
        if base_url != "https://hdvia.vn" or path != "/api/v1/self-update/run" or not 1 <= limit <= MAX_CASES:
            raise ValueError("invalid target")
        import re
        if not re.fullmatch(r"[0-9a-f]{40}",sha):
            raise ValueError("invalid commit")
        opener=urllib.request.build_opener(NoRedirect())
        with opener.open(base_url+"/__version",timeout=10) as reply:
            version=json.loads(reply.read(4096).decode("utf-8"))
        if not isinstance(version,dict) or version.get("commit") != sha:
            raise ValueError("deployed commit mismatch")
        if campaign:
            with opener.open(base_url+"/health?learning=1",timeout=10) as reply:
                health=json.loads(reply.read(65536).decode("utf-8"))
            learning=health.get("learning",health)
            if not all(learning.get(k) is True for k in ("enabled","model_ready","national_ready","language_ready","probe")):
                raise ValueError("learning health not ready")
        phase="OIDC_TOKEN"
        token=github_actions_oidc_token("hdvia-self-update")
        if not token:
            raise ValueError("missing OIDC identity")
        phase="LIVE_ENGINE_REVIEW"
        result=call_json(base_url,token,path,{"mode":"campaign_review" if campaign else "adaptive_review" if adaptive else "online_review",
                         "limit":limit,"expected_sha":sha},timeout=40,retries=0,
                         validate=lambda payload: valid_receipt(payload,sha,limit))
        payload=result.pop("response",None)
        if result.get("ok") is True:
            if campaign:
                phase="VERSION_POSTFLIGHT"
                with opener.open(base_url+"/__version",timeout=10) as reply:
                    if json.loads(reply.read(4096).decode("utf-8")).get("commit")!=sha:
                        raise ValueError("deployed commit changed")
                result["receipt"]={key:payload[key] for key in
                    ("status","program","target","sha","slot","snapshot_sha256","pool_size",
                     "eligible_claims","source_host_count","province_codes_with_claims","province_codes_missing",
                     "cases","evaluated","totals","by_split","receipt_id","release_authorized",
                     "publication_authorized","model_weights_updated","next_stage_authorized")}
            elif adaptive:
                # Only aggregate observations leave the authenticated server.
                # Never print claim/entity IDs, question/answer text, or sources.
                result["receipt"]={key:payload[key] for key in
                  ("status","sha","slot","snapshot_sha256","receipt_id","evaluated",
                   "totals","by_split","release_authorized","publication_authorized")}
                result["receipt"]["development_worklist_count"]=len(payload["development_worklist"])
            else:
                result["receipt"]={key:payload[key] for key in
                    ("status","sha","evidence_mode","evaluated","cases","release_authorized","publication_authorized")}
        else:
            result.update(phase=phase,recovery_action="REVIEW_REMOTE_RESULT_BEFORE_RETRY")
    except Exception as exc:
        result={"ok":False,"status":"DEGRADED","phase":phase,"error_type":type(exc).__name__,
                "recovery_action":"HOLD_VERSION_OR_AUTH_REVIEW"}
else:
    token=os.getenv('HDVIA_SELF_UPDATE_CRON_TOKEN','')
    result=call_json(base_url,token,path,{'limit':limit},timeout=20,retries=2)
if tracked_weather:
    from operational_cycle import emit, weather_observations
    from production_version_gate import verify
    sha=os.environ["GITHUB_SHA"]
    if result.get("ok") is True:
        try:
            verify(sha)
        except Exception:
            result={"ok":False,"status":"DEGRADED","reason":"HOLD_WEATHER_VERSION",
                    "recovery_action":"REVIEW_REMOTE_RESULT_BEFORE_RETRY"}
    observations=weather_observations(payload,limit,verified=result.get("ok"))
    if observations["09"]["status"]=="HOLD_MISSING_IMPACT":
        result={"ok":False,"status":"DEGRADED","reason":"HOLD_MISSING_IMPACT",
                "recovery_action":"REVIEW_REMOTE_RESULT_BEFORE_RETRY"}
    emit(sha,int(os.environ["GITHUB_RUN_ID"]),"weather-watch",observations)
status=result.get('status','DEGRADED')
save_state(name,status,endpoint=path,remote=result,mode='GITHUB_OIDC_REMOTE_REFRESH' if name in ('weather-watch','self-update','online-review','adaptive-review','campaign-review') else 'RESILIENT_REMOTE_REFRESH')
print(json.dumps(result,ensure_ascii=False))
summary=os.getenv('GITHUB_STEP_SUMMARY')
if summary and name in ('weather-watch','self-update','online-review','adaptive-review','campaign-review'):
    with open(summary, 'a', encoding='utf8') as stream:
        stream.write(f"`{name}` → `{status}`")
        if result.get('recovery_action'):
            stream.write(f" · `{result['recovery_action']}`")
        if type(result.get('count')) is int:
            stream.write(f" · {result['count']} completed")
        stream.write("\n\n")
if status=='DEGRADED':
    raise SystemExit(1)
raise SystemExit(0)
