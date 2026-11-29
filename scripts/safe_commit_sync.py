from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

def run_git(*args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", *args], cwd=ROOT, text=True, check=check)


existing = [p for p in sys.argv[1:] if (ROOT / p).exists()]
if existing:
    run_git("add", *existing)

if run_git("diff", "--cached", "--quiet", check=False).returncode == 0:
    print("No changes to commit.")
    raise SystemExit(0)

run_git("config", "user.name", os.getenv("HDVIA_GIT_USER_NAME", "HDVIA Automation Bot"))
run_git("config", "user.email", os.getenv("HDVIA_GIT_USER_EMAIL", "41898282+github-actions[bot]@users.noreply.github.com"))
run_git("commit", "-m", os.getenv("HDVIA_GIT_COMMIT_MESSAGE", "chore(hdvia): resilient autonomous learning sync"))

# GitHub Actions: use the workflow token explicitly. This avoids relying on a
# stale/anonymous credential when the runner performs the final push.
token = os.environ.get("GITHUB_TOKEN")
repo = os.environ.get("GITHUB_REPOSITORY")
ref = os.environ.get("GITHUB_REF_NAME") or os.environ.get("GITHUB_HEAD_REF")

if os.environ.get("GITHUB_ACTIONS") == "true" and token and repo and ref:
    # The token is supplied through the process environment, not written to
    # repository files or git config. GitHub masks it in runner logs.
    push_url = f"https://x-access-token:{token}@github.com/{repo}.git"
    run_git("push", push_url, f"HEAD:{ref}")
else:
    run_git("push")

print("HDVIA git sync: PUSH_OK")
