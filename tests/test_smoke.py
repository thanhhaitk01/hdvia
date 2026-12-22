import os
import sys
import tomllib
from pathlib import Path

from packaging.version import Version

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def test_required_files_exist():
    for name in ("app.py", "oauth.py", "requirements.txt", "vercel.json", "templates", "static", "journey_engine"):
        assert (ROOT / name).exists(), name


def test_requirements_include_authlib():
    requirements = dict(line.lower().split("==", 1)
                        for line in (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines()
                        if line.strip() and not line.startswith("#"))
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    project_pins = dict(line.lower().split("==", 1) for line in project["dependencies"])
    for package, minimum in (("authlib", "1.9.1"), ("flask", "3.1.3")):
        assert requirements[package] == project_pins[package]
        assert Version(requirements[package]) >= Version(minimum)
