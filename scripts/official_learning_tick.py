"""Hourly official-source rotation inside the sole acquisition workflow.

No independent writer, no extra permission, and no additional hourly discovery
budget. A checkpoint is committed with the owner's acquisition state.
"""
import json
import os
from datetime import datetime,timedelta,timezone
from pathlib import Path
import subprocess
import sys

STATE=Path("data/acquisition/official_learning_tick.json")

def due(previous,now):
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("Timezone required")
    if previous is None:
        return True
    if not isinstance(previous,str):
        raise ValueError("Invalid checkpoint")
    last=datetime.fromisoformat(previous)
    if last.tzinfo is None or last.utcoffset() is None or last>now:
        raise ValueError("Invalid checkpoint time")
    return now-last>=timedelta(hours=1)

def run(root,*,clock,runner):
    path=Path(root)/STATE
    if path.exists():
        if path.stat().st_size>4096:
            raise ValueError("Invalid tick checkpoint")
        state=json.loads(path.read_text(encoding="utf8"))
        if not isinstance(state,dict) or set(state)!={"last_completed_at"}:
            raise ValueError("Invalid tick checkpoint")
        last=state["last_completed_at"]
        if last is None:
            raise ValueError("Missing checkpoint time")
    else:
        last=None
    if not due(last,clock):
        return {"state":"NOT_DUE","executed":0}
    for module in ("official_source_discovery","official_heritage_catalogue"):
        runner(module)
    path.parent.mkdir(parents=True,exist_ok=True)
    temp=path.with_suffix(".tmp")
    temp.write_text(json.dumps({"last_completed_at":clock.isoformat()})+"\n",encoding="utf8")
    temp.replace(path)
    return {"state":"ROTATION_COMPLETE","executed":2}

def main():
    if (os.getenv("GITHUB_ACTIONS")!="true" or os.getenv("GITHUB_REPOSITORY")!="thanhhaitk01/hdvia"
            or os.getenv("GITHUB_REF")!="refs/heads/main"
            or os.getenv("GITHUB_EVENT_NAME") not in {"schedule","workflow_dispatch"}
            or os.getenv("HDVIA_AUTOMATION_STOP","0")!="0"
            or os.getenv("GITHUB_WORKFLOW")!="HDVIA Continuous Knowledge & Media Learning 24/7"):
        raise RuntimeError("Single learning owner required")
    root=Path(__file__).resolve().parents[1]
    print(json.dumps(run(root,clock=datetime.now(timezone.utc),
        runner=lambda module:subprocess.run([sys.executable,"-m",module],cwd=root,check=True,timeout=90))))

if __name__=="__main__":
    main()
