"""Historical administrative crosswalk: candidates only, never authoritative routing."""
from pathlib import Path
import json

ROOT = Path(__file__).resolve().parent / "data" / "warehouse"

def load_crosswalk(root=ROOT):
    root = Path(root)
    folder = root / "admin_crosswalk_candidates"
    index = json.loads((folder / "index.json").read_text(encoding="utf-8"))
    catalog = json.loads((root / "commune_catalog_2026.json").read_text(encoding="utf-8"))
    units = {r["code"]: r for r in catalog["units"]}
    rows = []
    for p in sorted(folder.glob("*.json")):
        if p.name == "index.json":
            continue
        batch = json.loads(p.read_text(encoding="utf-8"))
        if batch["record_count"] != len(batch["records"]):
            raise ValueError("Crosswalk record count mismatch")
        for row in batch["records"]:
            unit = units.get(row["new_code"])
            if not unit or unit["province_code"] != row["new_province_code"] or unit["name"] != row["new_name"] or unit["province_name"] != row["new_province_name"]:
                raise ValueError("Crosswalk target identity mismatch: " + row["new_code"])
            if row["new_province_code"] != batch["new_province_code"]:
                raise ValueError("Crosswalk partition mismatch")
            rows.append(row)
    if len(rows) != index["counts"]["rows"]:
        raise ValueError("Crosswalk index count mismatch")
    return rows

def suggest_historical_code(old_code, *, root=ROOT):
    """Return review candidates, never a resolved address or published identity."""
    code = str(old_code or "").strip()
    if len(code) != 5 or not code.isdigit():
        return {"status": "INVALID_OR_MISSING_CODE", "candidates": [], "auto_assign": False}
    rows = load_crosswalk(root)
    if not rows:
        return {"status": "HOLD_NO_REVIEWED_DATA", "candidates": [], "auto_assign": False}
    matches = [r for r in rows if r["old_code"] == code]
    targets = {r["new_code"] for r in matches}
    if not matches:
        status = "NOT_FOUND"
    elif len(targets) > 1 or any(r["scope"] != "whole" for r in matches):
        status = "AMBIGUOUS_OR_PARTIAL_REVIEW"
    else:
        status = "UNVERIFIED_REFERENCE_MATCH"
    return {"status": status, "candidates": matches, "auto_assign": False}
