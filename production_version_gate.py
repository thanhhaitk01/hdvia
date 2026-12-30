"""Exact-version preflight for scheduled production operations (no credentials)."""
import json
import re
import subprocess
import sys
import urllib.request
from workflow_resilience import NoRedirect

def verify(sha, *, read_url=None, remote_head=None, require_learning=False):
    if not isinstance(sha,str) or not re.fullmatch(r"[0-9a-f]{40}",sha):
        raise ValueError("Invalid release identity")
    if remote_head is None:
        def remote_head():
            value=subprocess.run(["git","ls-remote","https://github.com/thanhhaitk01/hdvia.git","refs/heads/main"],
                                 stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True,check=True,timeout=12)
            return value.stdout.split()[0]
    if read_url is None:
        def read_url(path):
            opener=urllib.request.build_opener(NoRedirect())
            with opener.open("https://hdvia.vn"+path,timeout=10) as response:
                return json.loads(response.read(65536))
    if remote_head()!=sha or read_url("/__version").get("commit")!=sha:
        raise ValueError("Main/Production mismatch")
    if require_learning:
        health=read_url("/health?learning=1")
        if not all(health.get(k) is True for k in ("enabled","model_ready","national_ready","language_ready","probe")):
            raise ValueError("Learning not ready")
    return True

if __name__=="__main__":
    try:
        sha=subprocess.check_output(["git","rev-parse","HEAD"],text=True,timeout=5).strip()
        verify(sha,require_learning="--learning" in sys.argv)
        print("HDVIA_OPERATION_VERSION_MATCH",sha)
    except Exception:
        print("HOLD_VERSION_OR_HEALTH_MISMATCH")
        raise SystemExit(1)
