from __future__ import annotations
import json, time, urllib.error, urllib.request
from datetime import datetime, timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parent
STATE_DIR=ROOT/'data'/'system'/'workflow_state'
def now(): return datetime.now(timezone.utc).isoformat(timespec='seconds').replace('+00:00','Z')
def save_state(name,status,**extra):
    STATE_DIR.mkdir(parents=True,exist_ok=True); p=STATE_DIR/(name+'.json')
    payload={'workflow':name,'status':status,'updated_at':now(),**extra}
    tmp=p.with_suffix('.tmp'); tmp.write_text(json.dumps(payload,ensure_ascii=False,indent=2)+'\n',encoding='utf8'); tmp.replace(p); return payload
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def call_json(url, token, path, body, timeout=20, retries=2, *, idempotent=False, validate=None):
    def degraded(reason, **details):
        return {"ok": False, "status": "DEGRADED", "reason": reason, "path": path, **details}

    if not url or not token:
        return degraded("MISSING_SECRET")
    req = urllib.request.Request(
        url.rstrip("/") + path, data=json.dumps(body).encode("utf-8"), method="POST",
        headers={"Authorization": "Bearer " + token, "Content-Type": "application/json",
                 "User-Agent": "HDVIA-Workflow/1.0"},
    )
    opener = urllib.request.build_opener(NoRedirect())
    attempts = max(0, retries) + 1 if idempotent else 1
    for attempt in range(attempts):
        try:
            with opener.open(req, timeout=timeout) as response:
                code = response.status
                raw = response.read(2_000_001)
            if not 200 <= code < 300:
                return degraded("HTTP_ERROR", http_status=code)
            try:
                if len(raw) > 2_000_000:
                    return degraded("INVALID_JSON", http_status=code)
                payload = json.loads(raw.decode("utf-8"))
            except (ValueError, UnicodeError):
                return degraded("INVALID_JSON", http_status=code)
            if not isinstance(payload, dict) or payload.get("ok") is not True or (validate and not validate(payload)):
                return degraded("REMOTE_RESULT_NOT_VERIFIED", http_status=code)
            return {"ok": True, "status": "SUCCESS", "http_status": code, "response": payload}
        except urllib.error.HTTPError as exc:
            code = exc.code
            retry_after_present = bool(exc.headers and exc.headers.get("Retry-After"))
            exc.close()
            failure = degraded("HTTP_ERROR", http_status=code, retry_after_present=retry_after_present)
            if code not in (429, 502, 503, 504) or retry_after_present:
                return failure
        except (OSError, TimeoutError) as exc:
            failure = degraded("REMOTE_CALL_FAILED", error_type=type(exc).__name__)
        if attempt + 1 < attempts:
            time.sleep(2 ** attempt)
    return failure


def valid_weather_refresh(payload):
    rows = payload.get("updated")
    count, failed = payload.get("count"), payload.get("failed")
    return (type(count) is int and isinstance(rows, list) and len(rows) == count
            and type(failed) is int and failed == 0 and payload.get("stopped", False) is False
            and all(isinstance(row, dict) and "error" not in row and row.get("days") == 7
                    for row in rows))
