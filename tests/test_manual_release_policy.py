"""HDVIA release policy: only an independently approved external deployment."""
import json
from pathlib import Path


def test_git_pushes_do_not_trigger_vercel_deployments():
    config = json.loads((Path(__file__).resolve().parents[1] / "vercel.json").read_text(encoding="utf-8"))
    assert config["git"]["deploymentEnabled"] is False
