"""Static 1.0 release-bundle compatibility contract, not release approval."""
from __future__ import annotations
import argparse
import hashlib
import json
from importlib.metadata import version as installed_version
from pathlib import Path
import re
import sys
import tomllib

ROOT = Path(__file__).resolve().parents[1]

def require(condition, message):
    if not condition:
        raise ValueError(message)

def pins(lines):
    result = {}
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        match = re.fullmatch(r"([A-Za-z0-9_.-]+)(\[[A-Za-z0-9_,.-]+\])?==([A-Za-z0-9_.+-]+)", line)
        require(match is not None, "Runtime dependency must be an exact pin")
        name, extras, value = match.groups()
        name = re.sub(r"[-_.]+", "-", name).lower()
        require(name not in result, "Duplicate runtime dependency: " + name)
        result[name] = (extras or "", value)
    return result

# Retired operational snapshots are recoverable from Git history, never
# packaged as current runtime state. The guard applies to a clean checkout,
# not a running workspace where new receipts may legitimately be generated.
RETIRED_STATE_FILES = ["data/acquisition/poi_review_queue.json","data/acquisition/smart_sync_state.json","data/acquisition/state.json","data/system/self_qa_report.json","data/staging/beta3/review_leads_2026-12-09.json","data/staging/beta3/transport_air_evidence_2026-12-10.json","data/staging/beta3/transport_bus_evidence_2026-12-10.json","data/staging/beta3/transport_rail_evidence_2026-12-10.json","data/staging/beta3/transport_source_leads_2026-12-09.json","data/staging/beta3/transport_water_evidence_2026-12-10.json"]
RETIRED_STATE_DIRS = ["data/system/workflow_state","data/staging/phase2-legacy"]

def validate_clean_packaged_state(root):
    root = Path(root)
    found = [p for p in RETIRED_STATE_FILES if (root / p).exists()]
    for folder in RETIRED_STATE_DIRS:
        found.extend(p.relative_to(root).as_posix()
                     for p in (root / folder).rglob("*") if p.is_file())
    require(not found, "Retired operational snapshots in candidate: " + ", ".join(sorted(found)))
    manifest = json.loads((root / "data/system/manifest.json").read_text(encoding="utf8"))
    require(manifest.get("stores") == {} and manifest.get("updated_at") is None,
            "Packaged manifest contains inherited operational state")
    return True

def inspect(root=ROOT, *, installed=False):
    root = Path(root)
    release = (root / "VERSION").read_text(encoding="utf8").strip()
    project = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf8"))["project"]
    package = json.loads((root / "package.json").read_text(encoding="utf8"))
    require(release == "1.0.0" and project["version"] == package["version"] == release,
            "Release metadata mismatch")
    python = (root / ".python-version").read_text(encoding="utf8").strip()
    require(python == "3.12" and project["requires-python"] == ">=3.12,<3.13",
            "Python runtime contract mismatch")
    dependencies = pins((root / "requirements.txt").read_text(encoding="utf8").splitlines())
    require(dependencies == pins(project["dependencies"]), "Runtime dependency declarations differ")
    require(dependencies, "Missing runtime dependencies")
    if installed:
        require(sys.version_info[:2] == (3,12), "Installed Python runtime mismatch")
        for name, (_, expected) in dependencies.items():
            require(installed_version(name) == expected, "Installed dependency mismatch: " + name)
        if dependencies.get("psycopg", ("",""))[0] == "[binary]":
            require(installed_version("psycopg-binary") == dependencies["psycopg"][1],
                    "Installed psycopg binary mismatch")
    from hdvia_process_registry import (
        validate_registry, BRAIN_OWNERS, SUPPORT_OWNERS, CAPABILITIES,
        ABILITY_GROUPS, PROCESS_IDS, BRAIN_HANDOFFS,
    )
    registry = validate_registry(root)
    validate_clean_packaged_state(root)
    # Hash actual files from this checkout, not component version labels.
    # Schema and protocol versions remain local to the respective engines.
    files = set(BRAIN_OWNERS.values()) | set(SUPPORT_OWNERS.values())
    files.update(p for _, _, _, paths in CAPABILITIES for p in paths)
    files.update(("VERSION","pyproject.toml","package.json","requirements.txt",
                  ".python-version","vercel.json","hdvia_process_registry.py",
                  "cognitive_control.py","provider_budget.py","ai_gateway.py",
                  "internet_acquisition_pipeline.py","knowledge_layer.py",
                  "task_checkpoint_store.py","qa/foundation_version_contract.py",
                  ".github/workflows/hdvia-clean-foundation-1-0.yml"))
    files.update(p.relative_to(root).as_posix() for p in (root/"migrations").glob("*.sql"))
    hashes = {p: hashlib.sha256((root/p).read_bytes()).hexdigest() for p in sorted(files)}
    fingerprint = hashlib.sha256(json.dumps(hashes,sort_keys=True,separators=(",",":")).encode()).hexdigest()
    return {"release":release,"python":python,"runtime_dependencies":dependencies,
            "installed_versions_checked":installed,
            "brain_capabilities":registry["brain_capabilities"],
            "support_departments":len(SUPPORT_OWNERS),"ability_groups":len(ABILITY_GROUPS),
            "processes":len(PROCESS_IDS),"handoff_contracts":len(BRAIN_HANDOFFS),
            "files_hashed":len(hashes),"bundle_sha256":fingerprint,
            "retired_operational_state_absent":True,
            "runtime_verified":False,"release_authorized":False}

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--installed",action="store_true")
    args = parser.parse_args()
    print("HDVIA_FOUNDATION_VERSION " + json.dumps(inspect(installed=args.installed),sort_keys=True))

if __name__ == "__main__":
    main()
