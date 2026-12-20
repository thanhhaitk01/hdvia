"""HDVIA 1.0.0 release contract checks.

Fast, deterministic checks for the release bundle. Network calls are intentionally
not made here; provider connectivity is covered by the existing smoke test.
"""
from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VERSION = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
EXPECTED = "1.0.0"


def fail(msg: str) -> None:
    raise SystemExit(f"RELEASE_QA_FAIL: {msg}")


def main() -> None:
    if VERSION != EXPECTED:
        fail(f"VERSION={VERSION!r}, expected {EXPECTED!r}")

    # The verifier must not produce an artifact that its own scan then rejects.
    was_disabled = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        from qa.foundation_version_contract import inspect
        inspect(ROOT)
    finally:
        sys.dont_write_bytecode = was_disabled

    required_new_modules = [
        ROOT / "intelligence_core.py", ROOT / "reasoning_engine.py", ROOT / "planning_engine.py", ROOT / "decision_engine.py", ROOT / "self_evaluation_engine.py", ROOT / "memory_engine.py",
        ROOT / "travel_ontology.py", ROOT / "travel_story_graph.py", ROOT / "hdv_experience_brief.py",
        ROOT / "guide_decision_engine.py", ROOT / "source_freshness.py", ROOT / "hdv_experience_memory.py", ROOT / "guide_route_decision.py", ROOT / "source_conflict_resolution.py", ROOT / "hdvia2_intelligence.py", ROOT / "entity_registry.py", ROOT / "knowledge_graph_engine.py", ROOT / "source_trust_engine.py", ROOT / "source_independence_engine.py", ROOT / "verification_policy_engine.py", ROOT / "knowledge_event_bus.py", ROOT / "autonomous_learning_memory.py", ROOT / "universal_connector_manager.py", ROOT / "autonomous_self_evaluator.py", ROOT / "conflict_resolution_engine.py", ROOT / "knowledge_memory_engine.py", ROOT / "media_intelligence_engine.py", ROOT / "entity_capability_engine.py", ROOT / "data_applicability_engine.py", ROOT / "source_expansion_engine.py", ROOT / "journey_reasoning_engine.py", ROOT / "self_qa_engine.py", ROOT / "knowledge_coverage_engine.py",
    ]
    for path in required_new_modules:
        if not path.exists():
            fail(f"missing required module: {path.name}")

    # Verify the actual single-source version contract, not a duplicate literal.
    # Parse without importing Flask or starting any runtime/network services.
    tree = ast.parse((ROOT / "app.py").read_text(encoding="utf-8"))
    assignments = [n for n in ast.walk(tree) if isinstance(n, ast.Assign)
                   and any(isinstance(t, ast.Name) and t.id == "HDVIA_RELEASE_VERSION"
                           for t in n.targets)]
    canonical = ast.parse('Path(BASE,"VERSION").read_text(encoding="utf-8").strip()', mode="eval").body
    if len(assignments) != 1 or ast.dump(assignments[0].value) != ast.dump(canonical):
        fail("runtime version must be loaded exclusively from VERSION")
    for function_name in ("health", "build_info"):
        functions = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == function_name]
        if len(functions) != 1 or not any(isinstance(n, ast.Name) and n.id == "HDVIA_RELEASE_VERSION" for n in ast.walk(functions[0])):
            fail(f"runtime version not exposed by {function_name}")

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
    print("forbidden_artifacts=PASS")
    print("bundled_secret_scan=PASS")


if __name__ == "__main__":
    main()
