"""Regression cases for review-time eligibility. No network or data store."""
from copy import deepcopy
from datetime import datetime

import pytest

from qa.reference_diagnostics_v2 import score_row
from qa.release_reference_cases import CASES, _observe_answer
from self_qa_loop import UNESCO_INSCRIPTION_CASES

AT = datetime.fromisoformat("2026-12-26T17:00:00+00:00")
JUST_BEFORE = datetime.fromisoformat("2026-12-26T23:59:59+07:00")
BRIDGE = "bridge-overview"


def sample(key, changes):
    if key in UNESCO_INSCRIPTION_CASES:
        subject, year, url, _ = UNESCO_INSCRIPTION_CASES[key]
        fact = f"{subject} được UNESCO ghi danh Di sản thế giới năm {year}."
        evidence = dict(subject=subject, fact=fact, status="VERIFIED", source_urls=[url])
        evidence.update(changes)
        return dict(case_id=key, observed_answer=fact, observed_evidence=[evidence],
                    observed_data_status="VERIFIED")
    case = CASES[key]
    fact = "Cầu ngói Thanh Toàn là cầu gỗ lợp ngói theo lối thượng gia hạ kiều."
    evidence = dict(subject=case.names[0], fact=fact, status="VERIFIED", source_urls=[case.source])
    evidence.update(changes)
    raw = dict(answer=fact, intent=case.intent, subjects=[{"name": case.names[0]}],
               data_status="VERIFIED", knowledge_evidence=[evidence])
    obs = _observe_answer(raw, review=True)
    return dict(case_id=key, observed=obs)


@pytest.mark.parametrize("key", [*UNESCO_INSCRIPTION_CASES, BRIDGE, "bridge-locality-architecture"])
def test_effective_day_begins_at_midnight_vietnam(key):
    row = sample(key, dict(valid_from="2026-12-27"))
    orig = deepcopy(row)
    assert score_row(row, now=JUST_BEFORE) == "EVIDENCE_GAP"
    assert score_row(row, now=AT) == "PASS"
    assert row == orig


@pytest.mark.parametrize("change", [
    {"valid_from": "not-a-date"}, {"valid_from": "2026-12-27T00:00:00"},
    {"valid_from": "2026-12-27T00:00:01+07:00"}, {"valid_to": "2026-12-25"},
    {"valid_to": "2030-01-01"}, {"publication_authorized": False}, {"review_only": True},
    {"source_urls": ["https://example.org"]}, {"status": "REVOKED"},
])
@pytest.mark.parametrize("key", ["unesco-948", BRIDGE])
def test_temporal_rules_do_not_override_withdrawal_or_reviewer_holds(key, change):
    assert score_row(sample(key, change), now=AT) != "PASS"


def test_recheck_cannot_hide_source_or_entity_mismatch():
    row = sample(BRIDGE, {"subject": "Huế"})
    assert score_row(row, now=AT) != "PASS"
    row = sample(BRIDGE, {"valid_from": "2030-01-01"})
    row["observed"]["evidence"].append(dict(row["observed"]["evidence"][0],
                                            valid_from=None, source_urls=["https://example.org"]))
    assert score_row(row, now=AT) == "EVIDENCE_GAP"


def test_bad_clock_is_not_an_implicit_utc_clock():
    with pytest.raises(ValueError):
        score_row(sample(BRIDGE, {}), now=datetime(2026, 12, 26))


def test_reference_contract_requires_a_review_instant():
    from qa.release_reference_cases import _evaluate_contract
    with pytest.raises(ValueError, match="instant"):
        _evaluate_contract(BRIDGE, sample(BRIDGE, {})["observed"], instant=None)
