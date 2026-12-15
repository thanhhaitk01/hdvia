"""Regression coverage for legacy/keyed synthesis compatibility."""
import pytest
from knowledge_synthesis import collect_facet


def _row(text, year, slot=None):
    row={"value":text,"event_year":year}
    if slot is not None:
        row["claim_slot"]=slot
    return row


@pytest.mark.parametrize("legacy,keyed", [
    (_row("Mốc hình thành",1900),_row("Mốc hình thành",1901,"milestone:first")),
    (_row("Mốc hình thành",None),_row("Mốc hình thành",1900,"milestone:first")),
    (_row("Khoảng 1,5 km",1900),_row("Khoảng 1.5 km",1900,"milestone:first")),
    (_row("Tên gọi A",1900),_row("Tên gọi B",1900,"milestone:first")),
])
def test_mixed_formats_do_not_imply_agreement(legacy,keyed):
    assert collect_facet([legacy,keyed],lambda row:row["value"],"topic:09")==([], ["__unreconciled__"])


def test_mixed_formats_allow_exact_agreement_with_whitespace():
    rows=[_row("Mốc  hình thành",1900),_row("Mốc hình thành",1900,"milestone:first")]
    facts,conflicts=collect_facet(rows,lambda row:row["value"],"topic:09")
    assert facts and not conflicts and all(f["event_year"]==1900 for f in facts)


def test_separate_reviewed_slots_preserve_chronology():
    rows=[_row("Mốc hình thành",1901,"milestone:second"),_row("Mốc hình thành",1900,"milestone:first")]
    facts,conflicts=collect_facet(rows,lambda row:row["value"],"topic:09")
    assert not conflicts and [f["event_year"] for f in facts]==[1900,1901]


def test_same_reviewed_slot_still_conflicts():
    rows=[_row("Mốc hình thành",1900,"milestone:first"),_row("Mốc hình thành",1901,"milestone:first")]
    assert collect_facet(rows,lambda row:row["value"],"topic:09")==([], ["milestone:first"])


def test_exact_legacy_duplicate_does_not_block_other_reviewed_facts():
    a={**_row("Mốc hình thành",1900),"knowledge_id":"qa:legacy","revision":1}
    b={**_row("Mốc hình thành",1900,"milestone:first"),"knowledge_id":"qa:first","revision":2}
    c={**_row("Mốc mở rộng",1910,"milestone:second"),"knowledge_id":"qa:second","revision":1}
    facts,conflicts=collect_facet([a,b,c],lambda row:row["value"],"topic:09")
    assert not conflicts and len(facts)==2
    assert set(facts[0]["claim_ids"])=={"qa:legacy","qa:first"}
    assert facts[1]["claim_ids"]==["qa:second"]
    ambiguous={**b,"claim_slot":"milestone:other"}
    assert collect_facet([a,b,ambiguous,c],lambda row:row["value"],"topic:09")==([],["__unreconciled__"])
