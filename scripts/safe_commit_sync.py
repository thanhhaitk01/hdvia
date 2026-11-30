from __future__ import annotations
import subprocess,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
existing=[p for p in sys.argv[1:] if (ROOT/p).exists()]
if existing: subprocess.run(['git','add',*existing],cwd=ROOT,check=True)
if subprocess.run(['git','diff','--cached','--quiet'],cwd=ROOT).returncode==0:
    print('No changes to commit.'); raise SystemExit(0)
subprocess.run(['git','commit','-m','chore(hdvia): resilient autonomous learning sync'],cwd=ROOT,check=True)
subprocess.run(['git','push'],cwd=ROOT,check=True)
