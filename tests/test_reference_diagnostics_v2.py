"""Synthetic observations. None of these test results award content points."""
from copy import deepcopy
import unicodedata

import pytest

from qa.reference_diagnostics_v2 import ARCHIPELAGO_SOURCE, VERSION, evaluate_shadow
from qa.release_reference_cases import CASES, FESTIVAL_SOURCE, evaluate

CAT = "cat-ba-location"
HUE = "hue-festival-culture"
SUBJECT = "Quần đảo Cát Bà"
LOCATION = "Quần đảo Cát Bà thuộc Hải Phòng."
FIRST = "Lễ hội Điện Huệ Nam là một lễ hội văn hóa tại Huế."
SECOND = "Lễ hội Cầu ngư được thực hành ở làng Thai Dương tại Huế."


def location(answer=LOCATION, name=SUBJECT):
    return dict(answer=answer, intent="GEOGRAPHY", names=[name], ok=True,
                data_status="REFERENCE",
                evidence=[dict(fact=LOCATION, subject=SUBJECT, status="VERIFIED",
                               source_urls=[ARCHIPELAGO_SOURCE])])


def proof(fact):
    return dict(fact=fact, subject="Huế", status="VERIFIED",
                source_urls=[FESTIVAL_SOURCE], valid_to=None)


def hue(*facts):
    return dict(answer=FIRST + " " + SECOND, intent="FESTIVAL", names=["Huế"],
                ok=True, data_status="VERIFIED", evidence=[proof(f) for f in facts])


def verdict(case_id, observation):
    before = deepcopy(observation)
    status = evaluate(case_id, observation)
    result = evaluate_shadow(case_id, observation)
    assert observation == before
    assert result["version"] == VERSION and result["v1"] == status == evaluate(case_id, observation)
    assert result["release_authorized"] is False
    assert result["formal_acceptance"] == "LOCKED"
    return result["diagnostic"]


@pytest.mark.parametrize("name", ["Đảo Cát Bà", SUBJECT])
@pytest.mark.parametrize("negative", [False, True])
def test_name_and_polarity_are_independent(name, negative):
    answer = LOCATION.replace("thuộc", "không thuộc") if negative else LOCATION
    observed = location(answer, name)
    assert CASES[CAT].names == ("Đảo Cát Bà",)
    assert evaluate(CAT, observed) == ("PASS" if name != SUBJECT else "FACT_MISMATCH")
    assert (verdict(CAT, observed) == "PASS") == (name == SUBJECT and not negative)


@pytest.mark.parametrize("text", [
    "Đảo Cát Bà thuộc Hải Phòng.",
    "Quần đảo Cát Bà thuộc Huế, cách Hải Phòng một chuyến tàu.",
    "Quần đảo Cát Bà thuộc Hải Phòng hay Huế?",
    "Quần đảo Cát Bà không nằm ở thành phố Hải Phòng.",
    LOCATION + " Quần đảo Cát Bà thuộc Huế.",
    LOCATION + " Thông tin trên không đúng.",
    "Quần đảo Cát Bà có lẽ ở Hải Phòng.",
    "Hải Phòng.",
])
def test_location_rejects_keyword_only_or_disputed_answers(text):
    assert verdict(CAT, location(text)) != "PASS"


def test_explicit_location_with_unicode_and_city_title():
    text = unicodedata.normalize("NFD", "Quần đảo Cát Bà nằm ở thành phố Hải Phòng.")
    assert verdict(CAT, location(text)) == "PASS"


def test_no_credit_for_abstention_or_unsourced_verified_status():
    assert verdict(CAT, dict(location(), data_status="UNKNOWN")) != "PASS"
    for state in ("REFERENCE", "VERIFIED"):
        assert verdict(CAT, dict(location(), data_status=state, evidence=[])) == "EVIDENCE_GAP"
    assert verdict(CAT, dict(location(), ok=False)) != "PASS"
    assert verdict(CAT, dict(location(), names=[])) != "PASS"


@pytest.mark.parametrize("change", [
    {"subject": "Đảo Cát Bà"}, {"status": "UNVERIFIED"}, {"valid_to": "2021-01-01"},
    {"fact": "Quần đảo Cát Bà không thuộc Hải Phòng."},
    {"source_urls": ["https://example.org/"]}, {"publication_authorized": False},
])
def test_location_evidence_is_checked_and_not_copied_into_scores(change):
    observed = location()
    observed["evidence"][0].update(change)
    assert verdict(CAT, observed) == "EVIDENCE_GAP"
    report = evaluate_shadow(CAT, observed)
    assert "evidence" not in report and "answer" not in report
    assert ARCHIPELAGO_SOURCE not in str(report)


def test_split_evidence_and_combined_evidence_are_equivalent_in_shadow_only():
    split = hue(FIRST, SECOND)
    assert evaluate(HUE, split) == "EVIDENCE_GAP"
    assert verdict(HUE, split) == verdict(HUE, hue(FIRST + " " + SECOND)) == "PASS"
    assert verdict(HUE, hue(SECOND, FIRST)) == "PASS"
    assert verdict(HUE, hue(FIRST, FIRST)) == "EVIDENCE_GAP"
    assert verdict(HUE, hue()) == "EVIDENCE_GAP"


@pytest.mark.parametrize("change", [
    {"subject": "Hà Nội"}, {"status": "REVOKED"},
    {"source_urls": ["https://example.org/"]}, {"source_urls": FESTIVAL_SOURCE},
    {"source_urls": [FESTIVAL_SOURCE, "not a source"]},
    {"valid_to": "2020-01-01"}, {"valid_from": "2099-01-01"},
    {"publication_authorized": False}, {"publication_status": "REVIEW_REQUIRED"},
    {"fact": "Không có lễ hội Cầu ngư làng Thai Dương ở Huế."},
    {"fact": "Lễ hội Cầu ngư làng Thai Dương ở Hà Nội."},
    {"fact": "Lễ hội Cầu ngư làng Thai Dươngx."}, {"fact": [SECOND]},
])
def test_each_festival_must_have_eligible_evidence(change):
    observed = hue(FIRST, SECOND)
    observed["evidence"][1].update(change)
    assert verdict(HUE, observed) != "PASS"


def test_contradictions_in_answer_or_evidence_block_credit():
    denial = "Không có lễ hội Cầu ngư làng Thai Dương ở Huế."
    assert verdict(HUE, hue(FIRST, SECOND, denial)) != "PASS"
    assert verdict(HUE, dict(hue(FIRST, SECOND), answer=FIRST + " " + denial)) != "PASS"
    assert verdict(HUE, dict(hue(FIRST, SECOND), answer=FIRST)) != "PASS"
    assert verdict(HUE, dict(hue(FIRST, SECOND), data_status="CONFLICT")) != "PASS"


def test_unsupported_ids_are_not_silently_rescored():
    with pytest.raises(ValueError):
        evaluate_shadow("bridge-overview", location())


@pytest.mark.parametrize("phrase", [
    "Quần đảo Cát Bà nằm trong địa phận thành phố Hải Phòng, Việt Nam.",
    "Quần đảo Cát Bà là một quần đảo thuộc TP. Hải Phòng.",
    "Quần đảo Cát Bà thuộc vùng biển của Hải Phòng.",
])
def test_contextual_location_phrasing(phrase):
    assert evaluate(CAT, location(phrase), review_version=VERSION) == "PASS"


def test_revocation_by_id_without_restating_fact():
    observed = hue(FIRST, SECOND)
    observed["evidence"][0].update(claim_ids=["one"])
    observed["evidence"].append(dict(status="REVOKED", claim_ids=["one"]))
    assert evaluate(HUE, observed, review_version=VERSION) == "EVIDENCE_GAP"


def test_review_propagates_holds_and_checks_validity_at_a_single_instant():
    from datetime import datetime, timezone
    from qa.release_reference_cases import _observe_answer

    instant = datetime(2026, 12, 26, 16, 59, tzinfo=timezone.utc)
    obs = hue(FIRST, SECOND)
    result = dict(obs, subjects=[{"name": "Huế"}], knowledge_evidence=obs["evidence"])
    result["knowledge_evidence"][0]["valid_from"] = "2026-12-27"
    legacy = _observe_answer(result)
    assert "valid_from" not in legacy["evidence"][0]
    current = _observe_answer(result, review=True)
    assert evaluate(HUE, current, review_version=VERSION, now=instant) == "EVIDENCE_GAP"
    assert evaluate(HUE, current, review_version=VERSION, now=instant.replace(hour=17)) == "PASS"
    result["knowledge_evidence"][0].update(publication_authorized=False)
    assert evaluate(HUE, _observe_answer(result, review=True),
                    review_version=VERSION, now=instant.replace(hour=17)) == "EVIDENCE_GAP"
    assert evaluate(HUE, dict(obs, answer=FIRST + SECOND + " " * 1200),
                    review_version=VERSION) == "INSUFFICIENT_DATA"
    with pytest.raises(ValueError):
        evaluate(HUE, obs, review_version=VERSION, now=instant.replace(tzinfo=None))


def test_explicit_review_regrades_the_original_15_and_never_returns_a_gate_receipt():
    from datetime import datetime, timezone
    from qa.reference_diagnostics_v2 import compare_reference_checks
    from qa.selfqa_quality_gate import evaluation_identity as original_identity
    from self_qa_loop import SelfQALoop, release_gate_failures
    from selfqa_feedback_loop import offline

    instant = datetime(2026, 12, 26, tzinfo=timezone.utc)
    with offline():
        loop = SelfQALoop()
        original = loop.run_reference_checks()
        prior = deepcopy(original)
        comparison = compare_reference_checks(original, now=instant)
        review = loop.run_reference_checks(review_version=VERSION, review_time=instant)
        assert original == prior
        assert review["reference_count"] == len(review["comparison"]) == 15
        assert review["comparison"] == comparison["comparison"]
        assert review["review_version"] == VERSION
        assert review["evaluation"]["source_policy_sha"] != original_identity()["source_policy_sha"]
        assert review["evaluation"]["reference_catalog_sha"] == original_identity()["reference_catalog_sha"]
        assert review["formal_acceptance"] == "LOCKED" and not review["release_authorized"]
        assert "cases" not in review and "independent" not in review
        assert "REFERENCE_SET_INVALID" in release_gate_failures(
            dict(target_sha="trial", passed=300, questions_evaluated=300, reference_checks=review), "trial")
        with pytest.raises(ValueError):
            loop.run_reference_checks(review_version="unknown")
        original["independent"]["cases"].pop()
        with pytest.raises(ValueError):
            compare_reference_checks(original)
