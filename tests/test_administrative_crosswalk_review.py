from collections import defaultdict
from administrative_crosswalk_review import load_crosswalk, suggest_historical_code

def test_crosswalk_reference_integrity():
    rows = load_crosswalk()
    assert len(rows) == 10618
    assert len({r["new_code"] for r in rows}) == 3321
    assert len({r["new_province_code"] for r in rows}) == 34
    assert sum(not r["old_code"] for r in rows) == 32

def test_split_units_never_auto_assign():
    groups = defaultdict(list)
    for row in load_crosswalk():
        if row["old_code"]:
            groups[row["old_code"]].append(row)
    split = [k for k,v in groups.items() if len({r["new_code"] for r in v}) > 1]
    assert len(split) == 463
    result = suggest_historical_code(split[0])
    assert result["status"] == "AMBIGUOUS_OR_PARTIAL_REVIEW"
    assert result["auto_assign"] is False
    whole = next(k for k,v in groups.items() if len(v)==1 and v[0]["scope"]=="whole")
    result = suggest_historical_code(whole)
    assert result["status"] == "UNVERIFIED_REFERENCE_MATCH"
    assert result["auto_assign"] is False
    assert suggest_historical_code("")["candidates"] == []
