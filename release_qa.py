"""HDVIA 2.4.2.3 release contract checks.

Fast, deterministic checks for the release bundle. Network calls are intentionally
not made here; provider connectivity is covered by the existing smoke test.
"""
from __future__ import annotations

import json
import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VERSION = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
EXPECTED = "2.4.2.3"


def fail(msg: str) -> None:
    raise SystemExit(f"RELEASE_QA_FAIL: {msg}")


def main() -> None:
    if VERSION != EXPECTED:
        fail(f"VERSION={VERSION!r}, expected {EXPECTED!r}")

    # Package/build metadata must describe the same release as the runtime.
    package = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    package_version = package.get("version")
    python_version = project.get("project", {}).get("version")
    if package_version != EXPECTED:
        fail(f"package.json version={package_version!r}, expected {EXPECTED!r}")
    if python_version != EXPECTED:
        fail(f"pyproject.toml version={python_version!r}, expected {EXPECTED!r}")

    runtime_files = [
        ROOT / "VERSION",
        ROOT / "app.py",
    ]
    required_new_modules = [
        ROOT / "intelligence_core.py", ROOT / "reasoning_engine.py", ROOT / "planning_engine.py", ROOT / "decision_engine.py", ROOT / "self_evaluation_engine.py", ROOT / "memory_engine.py",
        ROOT / "travel_ontology.py", ROOT / "travel_story_graph.py", ROOT / "hdv_experience_brief.py",
        ROOT / "guide_decision_engine.py", ROOT / "source_freshness.py", ROOT / "hdv_experience_memory.py", ROOT / "guide_route_decision.py", ROOT / "source_conflict_resolution.py", ROOT / "hdvia2_intelligence.py", ROOT / "entity_registry.py", ROOT / "knowledge_graph_engine.py", ROOT / "source_trust_engine.py", ROOT / "source_independence_engine.py", ROOT / "verification_policy_engine.py", ROOT / "knowledge_event_bus.py", ROOT / "autonomous_learning_memory.py", ROOT / "universal_connector_manager.py", ROOT / "autonomous_self_evaluator.py", ROOT / "conflict_resolution_engine.py", ROOT / "knowledge_memory_engine.py", ROOT / "media_intelligence_engine.py", ROOT / "entity_capability_engine.py", ROOT / "data_applicability_engine.py", ROOT / "source_expansion_engine.py", ROOT / "journey_reasoning_engine.py", ROOT / "self_qa_engine.py", ROOT / "knowledge_coverage_engine.py",
    ]
    for path in required_new_modules:
        if not path.exists():
            fail(f"missing required module: {path.name}")

    for path in runtime_files:
        text = path.read_text(encoding="utf-8", errors="ignore")
        if EXPECTED not in text:
            fail(f"runtime version missing from {path.name}")

    forbidden_artifacts = {".pyc", ".pyo", ".DS_Store"}
    forbidden_dirs = {"__pycache__", ".pytest_cache"}
    for path in ROOT.rglob("*"):
        if path.is_file() and path.suffix in forbidden_artifacts:
            fail(f"forbidden artifact: {path.relative_to(ROOT)}")
        if path.is_dir() and path.name in forbidden_dirs:
            fail(f"forbidden directory: {path.relative_to(ROOT)}")

    secret_patterns = [
        re.compile(r'(?i)\b(?:GOOGLE|FACEBOOK|ZALO|GEMINI|OPENAI)[A-Z0-9_]*_SECRET\s*=\s*[^$\s][^\n#]*'),
        re.compile(r'(?i)\b(?:API_KEY|ACCESS_TOKEN|SECRET_KEY)\s*=\s*["\']?(?!\s*$)[A-Za-z0-9_\-]{20,}'),
    ]
    scan_ext = {".py", ".js", ".ts", ".tsx", ".jsx", ".json", ".yml", ".yaml", ".env", ".md"}
    for path in ROOT.rglob("*"):
        if not path.is_file() or path.suffix not in scan_ext:
            continue
        if path.name in {".env.example"}:
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        for pattern in secret_patterns:
            if pattern.search(text):
                fail(f"possible bundled secret in {path.relative_to(ROOT)}")

    print(f"RELEASE_QA_PASS: {EXPECTED}")
    print("runtime_version_sync=PASS")
    print("package_metadata_sync=PASS")
    print("forbidden_artifacts=PASS")
    print("bundled_secret_scan=PASS")


if __name__ == "__main__":
    main()
