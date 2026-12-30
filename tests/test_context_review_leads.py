"""Match leads only after a failed reference and unambiguous prior subject."""
from dataclasses import replace
import pytest
from qa.curated_gap_review import _context_leads
from qa.release_reference_cases import CASES
from selfqa_catalog import fingerprint


def ref(case_id="implicit-followup"):
    case=CASES[case_id]
    return dict(case_id=case_id,content_diagnostic="INSUFFICIENT_DATA",
                question_sha256=fingerprint(case.question),context_sha256=fingerprint(case.context_question))


@pytest.fixture
def lead(monkeypatch):
    monkeypatch.setenv('HDVIA_AUTOMATION_STOP','1')
    monkeypatch.setenv('VERCEL_ENV','qa')
    monkeypatch.delenv('VERCEL',raising=False)
    return dict(review_id="test", topic_id="topic:26", domain="FOOD", entity_id="dst:ninh-binh",
                entity="Ninh Bình",event_year=None, question="Ẩm thực Ninh Bình có món nào đặc trưng?",
                answer="Ninh Bình có một món được ghi trong phiếu thử.")


def test_review_only(lead):
    assert _context_leads([lead],[ref()])=={"test":"implicit-followup"}
    assert not _context_leads([lead,dict(lead,review_id="other")],[ref()])
    assert not _context_leads([lead],[ref("explicit-topic-switch")])


@pytest.mark.parametrize('changes',[dict(domain="HISTORY"),dict(entity_id="dst:da-nang"),
 dict(topic_id="topic:27"),dict(event_year=2026),dict(answer="Đà Nẵng có món ăn thử nghiệm.")])
def test_no_transfer(lead, changes):
    assert not _context_leads([dict(lead,**changes)],[ref()])


@pytest.mark.parametrize('changes',[dict(content_diagnostic="PASS"),dict(context_sha256=None),dict(question_sha256="a"*64)])
def test_missing_or_swapped_context(lead,changes):
    assert not _context_leads([lead],[dict(ref(),**changes)])


def test_subject_switched(lead,monkeypatch):
    code="implicit-followup"
    monkeypatch.setitem(CASES,code,replace(CASES[code],context_question="Huế ở đâu?"))
    assert not _context_leads([lead],[ref()])
