"""Research specialization does not authorize new sources or publication."""
import pytest
from adaptive_research_engine import AdaptiveResearchEngine

@pytest.mark.parametrize("domain,phrase", [
    ("ACCESSIBILITY","lối vào"),("OPENING_HOURS","giờ hoạt động"),
    ("PRICE","mức giá"),("TRANSPORT","phương tiện"),
    ("ACCOMMODATION","lưu trú"),("SERVICE","dịch vụ"),
    ("ROUTE","điểm đầu"),("ITINERARY","ngày và điểm")])
def test_operational_gap_has_domain_specific_question(domain,phrase):
    engine=AdaptiveResearchEngine()
    task={"domain":domain,"question":"Thông tin cần xác nhận"}
    assert phrase in engine.next_questions(task,{"status":"UNVERIFIED"})[0]
    assert engine.next_questions({**task,"catalog_reference_review":True},
        {"status":"UNVERIFIED"})==engine.DOMAIN_QUESTIONS["GENERAL"]
    assert engine.next_questions({**task,"review_lane":True},
        {"status":"UNVERIFIED"})==engine.DOMAIN_QUESTIONS["GENERAL"]

def test_evidence_conflict_precedes_operational_followup():
    engine=AdaptiveResearchEngine()
    qs=engine.next_questions({"domain":"PRICE"},{"status":"CONFLICT"})
    assert qs[0]==engine.DIAGNOSTIC_QUESTIONS["CONFLICTING"]
    assert "mức giá" in qs[1]
