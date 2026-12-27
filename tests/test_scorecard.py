"""A single score must agree across aggregate, export, and release checks."""
from datetime import datetime, timezone

import pytest

from qa import scorecard
from qa.score_policy import summary, RUBRIC_VERSION
from qa.selfqa_quality_gate import evaluation_identity
from selfqa_catalog import catalog, reference_catalog


@pytest.mark.parametrize("technical,passed,refs,ok", [
    (300, 209, 15, False), (300, 210, 15, True), (299, 210, 15, False),
    (300, 300, 14, False), (300, 300, 15, True), (300, 0, 0, False)])
def test_no_substitution_between_conditions(technical, passed, refs, ok):
    s = summary(technical, passed, refs)
    assert s["meets_quality"] is ok
    assert s["unpassed"] == 300 - passed
    assert s["shortfall"] == max(0, 210 - passed)
    assert s["missing_references"] == 15 - refs


@pytest.mark.parametrize("values", [(300, True, 0), (301, 0, 0), (300, 301, 15),
                                    (300, 99, -1), (300, 210, 16), (None, 0, 0)])
def test_impossible_counts(values):
    with pytest.raises(ValueError):
        summary(*values)


def test_summary_cannot_turn_technical_success_into_content_credit():
    s = summary(300, 85, 7)
    assert s["pct"] == "28,33%"
    assert s["shortfall"] == 125 and s["unpassed"] == 215
    assert not s["meets_quality"]


def test_render_only_uses_public_questions_and_checked_totals(monkeypatch):
    # Isolate the presentation layer. Tests of the actual receipts run separately.
    marker = "</script><script>alert(1)</script>"
    checks = [{"domain": "CULTURE", "query": q, "ok": n < 85}
              for n, q in enumerate(catalog())]
    refs = [{"case_id": key, "status": "PASS" if i < 7 else "EVIDENCE_GAP"}
            for i, (key, *_rest) in enumerate(reference_catalog())]
    inputs = {"answers": [{"answer": marker, "data_status": "UNKNOWN"} for _ in checks]}
    report = dict(generated_at=datetime.now(timezone.utc).isoformat(), review_version=RUBRIC_VERSION,
                  quality_checks=checks, passed=85, quality_score=0.2833, pass_rate=0.2833,
                  reference_checks={"evaluation": evaluation_identity(), "cases": refs[:3],
                                    "independent": {"cases": refs[3:]}})
    monkeypatch.setattr(scorecard, "execution_receipt", lambda *_: {"errors": [], "executed": 300})
    monkeypatch.setattr(scorecard, "content_receipt", lambda *_: {"content_sha256": "d" * 64})
    monkeypatch.setattr(scorecard, "release_gate_failures", lambda *_: ["QUESTION_GATE"])
    result = scorecard.build(report, inputs, "a"*40)
    assert result["score"] == summary(300, 85, 7)
    assert len(result["rows"]) == 315
    assert marker not in str(result) and not result["release_authorized"]
    assert "85/300" in scorecard.markdown(result)
    result["rows"][0][3] = marker
    page = scorecard.html(result)
    assert marker not in page and "@@" not in page and page.count("</script>") == 1
    with pytest.raises(ValueError, match="current evaluator"):
        scorecard.build({k: v for k, v in report.items() if k != "review_version"}, inputs, "a"*40)
    with pytest.raises(ValueError, match="Different reference or source policy"):
        stale = dict(report["reference_checks"], evaluation={**evaluation_identity(), "rubric_version": "obsolete"})
        scorecard.build(dict(report, reference_checks=stale), inputs, "a"*40)
    for changes in (dict(quality_score=0.75), dict(passed=210), dict(review_version="obsolete"),
                    dict(generated_at="2025-01-01"), dict(generated_at="2099-01-01T00:00:00Z")):
        with pytest.raises(ValueError):
            scorecard.build(dict(report, **changes), inputs, "a"*40)
