from copy import deepcopy
from datetime import date

import pytest
from chat_context import replan_departure

SOURCE = "Ngày 1: Huế\nSáng: Đại Nội.\nNgày 2: Đà Nẵng\nSáng: Nghỉ ngơi."
OLD = {"itinerary": SOURCE, "operations": {"kind": "SUPPLIED_TOUR", "start_date": "2026-12-22",
       "days": [{"day": 1, "places": ["Huế"]}, {"day": 2, "places": ["Đà Nẵng"]}]}}
NEW = {"operations": {"kind": "SUPPLIED_TOUR", "start_date": "2026-12-10",
       "days": [{"day": 1, "date": "2026-12-10", "places": ["Huế"]},
                {"day": 2, "date": "2026-12-11", "places": ["Đà Nẵng"]}]}}


def run(old, new):
    return replan_departure("Khởi hành ngày mai", old, lambda *a, **kw: (new, None), today=date(2026, 12, 9))


@pytest.mark.parametrize("case", ["stale_date", "duplicate_day", "reordered", "missing_date", "wrong_kind", "changed_stop", "boolean_day", "empty_days", "invalid_day_row", "missing_stop"])
def test_replan_rejects_unverified_day_mapping(case):
    old, new = deepcopy(OLD), deepcopy(NEW)
    days = new["operations"]["days"]
    if case == "stale_date": days[1]["date"] = "2026-12-23"
    elif case == "duplicate_day": days[1]["day"] = 1
    elif case == "reordered": days.reverse()
    elif case == "missing_date": del days[1]["date"]
    elif case == "wrong_kind": new["operations"]["kind"] = "GENERATED_TOUR"
    elif case == "changed_stop": days[0]["places"] = ["Hà Nội"]
    elif case == "boolean_day": days[0]["day"] = True
    elif case == "empty_days": old["operations"]["days"] = []; days.clear()
    elif case == "invalid_day_row": days[1] = None
    elif case == "missing_stop": del days[0]["places"]
    result, error = run(old, new)
    assert result is None and error


def test_replan_valid_dates_and_original_stops():
    old, new = deepcopy(OLD), deepcopy(NEW)
    result, error = run(old, new)
    assert not error and result["itinerary"] == SOURCE
    assert old == OLD and result["operations"]["days"] == NEW["operations"]["days"]
