from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
OUT_NAME = Path("data/system/manifest.json")


def _json_record_count(path: Path) -> int:
    try:
        obj = json.loads(path.read_text(encoding="utf8"))
    except Exception:
        return 0
    if isinstance(obj, dict):
        for key in ("records", "items", "profiles", "units"):
            value = obj.get(key)
            if isinstance(value, (list, dict)):
                return len(value)
        collection_keys = ("administrative", "destinations", "knowledge", "experiences",
                           "weather_risk", "journeys", "market", "lineage")
        counts = [len(obj[key]) for key in collection_keys if isinstance(obj.get(key), list)]
        if counts:
            return sum(counts)
        return 0
    return len(obj) if isinstance(obj, list) else 0


def _jsonl_record_count(path: Path) -> int:
    count = 0
    try:
        with path.open("r", encoding="utf8") as stream:
            for line in stream:
                if not line.strip():
                    continue
                try:
                    json.loads(line)
                except json.JSONDecodeError:
                    continue
                count += 1
    except OSError:
        return 0
    return count


def build_manifest(root: Path = ROOT) -> dict[str, Any]:
    root = Path(root)
    data_dir = root / "data"
    out = root / OUT_NAME
    stores: dict[str, dict[str, Any]] = {}
    if data_dir.exists():
        for path in sorted(data_dir.rglob("*")):
            if not path.is_file() or path == out or path.suffix.lower() not in {".json", ".jsonl"}:
                continue
            count = _jsonl_record_count(path) if path.suffix.lower() == ".jsonl" else _json_record_count(path)
            stores[str(path.relative_to(root))] = {
                "exists": True,
                "bytes": path.stat().st_size,
                "record_count": count,
            }
    updated_at = datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    return {"schema_version": "1.1.0", "updated_at": updated_at, "stores": stores}


def main() -> None:
    OUT = ROOT / OUT_NAME
    OUT.parent.mkdir(parents=True, exist_ok=True)
    manifest = build_manifest(ROOT)
    OUT.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
    print(json.dumps({"ok": True, "stores": len(manifest["stores"])}))


if __name__ == "__main__":
    main()
