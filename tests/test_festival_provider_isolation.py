"""Local cultural profiles must coexist with unrelated stopped-QA receipts."""
import pytest

from knowledge_recognition import recognize
from qa.release_reference_cases import CASES
from qa.reviewed_inputs import checked_records
from self_qa_loop import evaluate_case, evidence_layer
from selfqa_catalog import catalog
from test_dated_local_facets import measure
from test_explicit_evidence_scope import SOURCE, WHEN, isolated, provider_receipt
from test_reviewed_answer_scopes import answer_frozen, claim
from test_reviewed_inputs import WEATHER

STATIC = [(q, "EVENT") for q in catalog() if "sự kiện hoặc lễ hội quan trọng" in q]
STATIC += [(q, "FESTIVAL") for q in catalog() if "Lễ hội hoặc sự kiện văn hóa" in q]
UPCOMING = [q for q in catalog() if "sự kiện sắp tới" in q]


def profile(question):
    entity, = recognize(question)["entities"]
    text = f'Lễ hội Mẫu là một lễ hội văn hóa gắn với {entity["name"]} trong mô phỏng.'
    row = claim("mock:festival", entity["entity_id"], entity["name"], "topic:19", "FESTIVAL", text)
    return dict(row, festival_evidence_kind="CULTURAL_PROFILE")


def weather_scope(*extra):
    weather = provider_receipt(WEATHER, "scope", "Thời tiết giả lập tại Huế.")
    return checked_records(dict(provider_sources=[SOURCE], provider_receipts=[weather, *extra],
                                media_sources=[], media_receipts=[]), WHEN)


@pytest.mark.parametrize("question,domain", STATIC)
def test_other_provider_preserves_local_festival_evidence(isolated, measure, question, domain):
    assert len(STATIC) == 16 and evidence_layer(question, domain) == "STABLE_KNOWLEDGE"
    row = profile(question)
    baseline, original = measure(question, domain, [row])
    assert original["ok"] and baseline["data_status"] == "VERIFIED"
    with weather_scope():
        result, verdict = measure(question, domain, [row])
    assert verdict["ok"], verdict["failures"]
    assert result["data_status"] == "VERIFIED" and row["value"] in result["answer"]
    assert result["knowledge_evidence"] == baseline["knowledge_evidence"]
    assert not result.get("operational_evidence")


def test_hue_reference_keeps_local_profile(isolated, answer_frozen):
    # Exercise routing only. A fictional claim cannot establish reference acceptance.
    question = CASES["hue-festival-culture"].question
    row = profile(question)
    assert answer_frozen(question, [row])["data_status"] == "VERIFIED"
    assert answer_frozen(question, [dict(row, status="REVOKED")])["data_status"] == "UNKNOWN"
    with weather_scope():
        result = answer_frozen(question, [row])
        withdrawn = answer_frozen(question, [dict(row, status="REVOKED")])
    assert result["data_status"] == "VERIFIED" and row["value"] in result["answer"]
    assert withdrawn["data_status"] == "UNKNOWN" and row["value"] not in withdrawn["answer"]


@pytest.mark.parametrize("question", UPCOMING)
def test_upcoming_events_still_require_matching_observation(isolated, answer_frozen, question):
    assert len(UPCOMING) == 8 and evidence_layer(question, "FESTIVAL") == "DYNAMIC_OR_OPERATIONAL"
    row = profile(question)
    with weather_scope():
        missing = answer_frozen(question, [row])
        assert missing["data_status"] == "UNKNOWN" and row["value"] not in missing["answer"]
        assert not evaluate_case(question, "FESTIVAL", missing, review_time=WHEN)["ok"]
    event = provider_receipt(question, "scope", f'Lễ hội giả lập tại {row["entity"]} lúc 18 giờ ở sân khấu Mẫu.',
                             domain="FESTIVAL", receipt_id="mock:event")
    with weather_scope(event):
        result = answer_frozen(question, [row])
        assert result["data_status"] == "LIVE" and result["operational_evidence"] == [event]
        assert evaluate_case(question, "FESTIVAL", result, review_time=WHEN)["ok"]
