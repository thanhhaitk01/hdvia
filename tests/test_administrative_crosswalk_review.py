from collections import defaultdict
from pathlib import Path
import json

CLEAN = (Path(__file__).resolve().parents[1] / "VERSION").read_text().strip() == "1.0.0"
from administrative_crosswalk_review import load_crosswalk, suggest_historical_code

def test_crosswalk_reference_integrity():
    rows = load_crosswalk()
    if CLEAN:
        assert rows == []
        assert suggest_historical_code("99999")["status"] == "HOLD_NO_REVIEWED_DATA"
        return
    assert len(rows) == 10618
    assert len({r["new_code"] for r in rows}) == 3321
    assert len({r["new_province_code"] for r in rows}) == 34
    assert sum(not r["old_code"] for r in rows) == 32

def test_split_units_never_auto_assign(tmp_path):
    root = tmp_path if CLEAN else None
    if CLEAN:
        # Exercise the actual loader with isolated fictional administrations.
        folder = root / "admin_crosswalk_candidates"
        folder.mkdir()
        units = [{"code": code, "province_code": "99", "name": name,
                  "province_name": "QA province"}
                 for code, name in (("99991", "QA A"), ("99992", "QA B"))]
        (root / "commune_catalog_2026.json").write_text(json.dumps({"units": units}))
        records = []
        for old, unit, scope in (("99980", units[0], "part"),
                                 ("99980", units[1], "remainder"),
                                 ("99981", units[0], "whole")):
            records.append({"old_code": old, "new_code": unit["code"],
                            "new_name": unit["name"], "new_province_code": "99",
                            "new_province_name": "QA province", "scope": scope})
        (folder / "99.json").write_text(json.dumps({
            "record_count": len(records), "new_province_code": "99", "records": records}))
        (folder / "index.json").write_text(json.dumps({"counts": {"rows": len(records)}}))
    kwargs = {"root": root} if CLEAN else {}
    groups = defaultdict(list)
    for row in load_crosswalk(**kwargs):
        if row["old_code"]:
            groups[row["old_code"]].append(row)
    split = [k for k,v in groups.items() if len({r["new_code"] for r in v}) > 1]
    assert len(split) == (1 if CLEAN else 463)
    result = suggest_historical_code(split[0], **kwargs)
    assert result["status"] == "AMBIGUOUS_OR_PARTIAL_REVIEW"
    assert result["auto_assign"] is False
    whole = next(k for k,v in groups.items() if len(v)==1 and v[0]["scope"]=="whole")
    result = suggest_historical_code(whole, **kwargs)
    assert result["status"] == "UNVERIFIED_REFERENCE_MATCH"
    assert result["auto_assign"] is False
    assert suggest_historical_code("")["candidates"] == []


def test_empty_foundation_reports_hold_not_missing_identity():
    from pathlib import Path
    if (Path(__file__).resolve().parents[1] / "VERSION").read_text().strip() == "1.0.0":
        assert load_crosswalk() == []
        assert suggest_historical_code("99999") == {
            "status": "HOLD_NO_REVIEWED_DATA", "candidates": [], "auto_assign": False}
