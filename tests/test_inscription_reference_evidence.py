"""Synthetic, in-memory checks of the three stopped QA heritage references."""
import json
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

import knowledge_layer
from conversation_engine import ConversationIntelligenceEngine
from qa.frozen_answer_scope import stopped_review_scope
from qa.reference_diagnostics_v2 import score_row
from qa.release_reference_cases import REVIEW_FIELDS
from self_qa_loop import UNESCO_INSCRIPTION_CASES, evaluate_inscription
from selfqa_feedback_loop import offline


# Deliberately use locality labels for Huế and Mỹ Sơn. A certificate must
# nevertheless name the full property, not the city or a component of it.
SITES = {
    "unesco-948": ("rec:a88e364283ff0feb5bd6", "Phố cổ Hội An"),
    "unesco-678": ("dst:hue", "Huế"),
    "unesco-949": ("dst:my-son", "Mỹ Sơn"),
}
NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)


def _sample(case_id):
    subject, year, url, question = UNESCO_INSCRIPTION_CASES[case_id]
    entity_id, entity = SITES[case_id]
    return dict(
        knowledge_id=f"whc:{case_id}:inscription", entity_id=entity_id, entity=entity,
        domain="HERITAGE_INSCRIPTION", topic_id="topic:16/inscription",
        heritage_subject=subject, question=question,
        value=f"{subject} được UNESCO ghi danh vào Danh sách Di sản thế giới năm {year}.",
        status="VERIFIED", revision=3, publication_status="APPROVED_FOR_PUBLICATION",
        publication_authorized=True, sources=[url],
        provenance=[dict(source="Synthetic fixture", url=url, locator="Date of Inscription")],
    )


@pytest.fixture
def ask(monkeypatch):
    monkeypatch.setenv("VERCEL_ENV", "qa")
    monkeypatch.setenv("HDVIA_AUTOMATION_STOP", "1")
    monkeypatch.setenv("HDVIA_PRODUCTION_LEDGER_READ", "0")
    monkeypatch.setenv("HDVIA_PUBLISHED_COGNITION", "1")
    monkeypatch.setattr(knowledge_layer, "postgres_enabled", lambda: True)
    store = SimpleNamespace(current_many=lambda keys: {})

    def answer(case_id, claims):
        ledger = SimpleNamespace(snapshot=lambda: tuple(map(json.dumps, claims)))
        monkeypatch.setattr(knowledge_layer, "configured_postgres", lambda: ledger)
        question = UNESCO_INSCRIPTION_CASES[case_id][3]
        with offline(), stopped_review_scope(ledger, store):
            return ConversationIntelligenceEngine().answer(question, allow_inline_research=False)

    return answer


def _check(case_id, response, expected):
    subject, year, url, _ = UNESCO_INSCRIPTION_CASES[case_id]
    assert evaluate_inscription(response, subject, year, url, now=NOW) == expected
    # Replay the observation as projected by run_reference_checks.
    fields = ("subject", "status", "fact", "source_urls", "valid_to") + REVIEW_FIELDS
    observed = [{key: row[key] for key in fields if key in row}
                for row in response["knowledge_evidence"]]
    row = dict(case_id=case_id, observed_answer=response["answer"][:600],
               observed_data_status=response["data_status"], observed_evidence=observed)
    assert score_row(row, now=NOW) == expected


@pytest.mark.parametrize("case_id", SITES)
def test_inscription_requires_the_specific_property_and_event(ask, case_id):
    claims = {key: _sample(key) for key in SITES}
    expected = claims[case_id]
    result = ask(case_id, claims.values())
    assert result["answer"] == expected["value"]
    evidence, = result["knowledge_evidence"]
    assert evidence["subject"] == expected["heritage_subject"]
    assert evidence["fact"] == result["answer"]
    assert evidence["claim_ids"] == [expected["knowledge_id"]]
    assert evidence["source_urls"] == expected["sources"]
    _check(case_id, result, "PASS")

    # A verified date alone does not identify the World Heritage event.
    short = expected["value"].replace(" vào Danh sách Di sản thế giới", "")
    _check(case_id, ask(case_id, [dict(expected, value=short)]), "INSUFFICIENT_DATA")

    # A correct-looking answer cannot borrow evidence from a different site,
    # including one with the same inscription year.
    other = _sample("unesco-949" if case_id == "unesco-948" else "unesco-948")
    for change in ({"source_urls": other["sources"]}, {"fact": other["value"]},
                   {"subject": other["heritage_subject"]}, {"review_only": True}):
        _check(case_id, dict(result, knowledge_evidence=[dict(evidence, **change)]), "EVIDENCE_GAP")
    _check(case_id, dict(result, knowledge_evidence=[]), "EVIDENCE_GAP")
    _, year, _, _ = UNESCO_INSCRIPTION_CASES[case_id]
    _check(case_id, dict(result, answer=result["answer"].replace(year, "2001")), "FACT_MISMATCH")


@pytest.mark.parametrize("case_id", SITES)
def test_missing_or_out_of_scope_inscription_is_withheld(ask, case_id):
    sample = _sample(case_id)
    other = _sample("unesco-949" if case_id == "unesco-948" else "unesco-948")
    for changes in (
        {"topic_id": "topic:16"}, {"entity_id": other["entity_id"]},
        {"heritage_subject": other["heritage_subject"]},
        {"sources": sample["sources"] + other["sources"],
         "provenance": sample["provenance"] + other["provenance"]},
        {"provenance": []}, {"review_only": True}, {"publication_authorized": False},
        {"status": "REVOKED"},
    ):
        result = ask(case_id, [dict(sample, **changes)])
        assert result["data_status"] == "UNKNOWN" and not result["knowledge_evidence"], changes
        _check(case_id, result, "INSUFFICIENT_DATA")
    _check(case_id, ask(case_id, [other]), "INSUFFICIENT_DATA")
