"""Synthetic QA follow-up comparison, never an assessment receipt."""
from datetime import datetime, timezone
from qa.implicit_food_crosscheck import compare
from qa.release_reference_cases import CASES, _observe_answer, reference_followup, evaluate
from test_reviewed_answer_scopes import answer_frozen,claim
from selfqa_feedback_loop import offline
import pytest
CODE='implicit-followup'
CASE=CASES[CODE]
DISH=claim("mock:food","dst:ninh-binh","Ninh Bình","topic:26","FOOD","Ninh Bình có cơm cháy trong hồ sơ thử nghiệm.")
LOCATION=claim("mock:location","dst:ninh-binh","Ninh Bình","topic:01","GEOGRAPHY","Ninh Bình là địa danh trong mô phỏng.")
ALT=claim("mock:other","dst:da-nang","Đà Nẵng","topic:26","FOOD","Đà Nẵng có món thử nghiệm.")


def pair(answer_frozen,rows,code=CODE):
    case=CASES[code]
    with offline():
        prev=_observe_answer(answer_frozen(case.context_question,rows))
        text=reference_followup(case.question,prev)
        answer=answer_frozen(text,rows)
        observed=_observe_answer(answer)
    return prev,text,observed,evaluate(code,observed)


@pytest.mark.parametrize("rows",[[DISH],[DISH,LOCATION],[DISH,LOCATION,ALT]])
def test_implicit(answer_frozen,rows):
    prev,text,ans,status=pair(answer_frozen,rows)
    assert prev['names']==["Ninh Bình"]
    assert ans["data_status"]=="VERIFIED" and ans["names"]==["Ninh Bình"] and status=="PASS",(text,ans,status)
    assert [i['claim_ids'] for i in ans["evidence"]]==[['mock:food']]


@pytest.mark.parametrize('rows',[[],[LOCATION],[LOCATION,ALT],[LOCATION,dict(DISH,status="REVOKED")],[LOCATION,dict(DISH,publication_authorized=False)],[LOCATION,dict(DISH,sources=[])]])
def test_absent(answer_frozen,rows):
    prev,text,ans,status=pair(answer_frozen,rows)
    assert status!='PASS' and 'cơm cháy' not in ans['answer'].casefold(),(text,ans,status)


def test_switch(answer_frozen):
    prev,text,ans,status=pair(answer_frozen,[LOCATION,DISH,ALT],"explicit-topic-switch")
    assert text==CASES["explicit-topic-switch"].question and ans['names']==["Đà Nẵng"]
    assert 'cơm cháy' not in ans['answer'].casefold() and 'Ninh Bình' not in ans['answer']


def test_alone(answer_frozen):
    with offline():
        ans=_observe_answer(answer_frozen(CASE.question,[LOCATION,DISH]))
    assert not ans['names'] and 'Ninh Bình' not in ans['answer']


NOW=datetime(2026,12,28,tzinfo=timezone.utc)

def report(answer_frozen):
    prev,text,ans,status=pair(answer_frozen,[DISH,LOCATION])
    return dict(case_id=CODE,context_observed=prev,context_question=CASE.context_question,
                question=CASE.question,effective_question=text,observed=ans,status=status)

def test_supported(answer_frozen):
    row=report(answer_frozen)
    result=compare(row,[LOCATION,DISH],instant=NOW)
    assert result["finding"]=="CURRENT_TEXT_LINKED", (result,row)
    assert result["score_effect"] is False and result["release_authorized"] is False



@pytest.mark.parametrize("state,expected",[("UNKNOWN","ANSWER_REVIEW"),("VERIFIED","EVIDENCE_REVIEW")])
def test_unsupported_evidence(answer_frozen,state,expected):
    from qa.selfqa_technical import _valid_answer
    row=report(answer_frozen)
    observed=dict(answer=DISH['value'],intent='FOOD',names=['Ninh Bình'],ok=True,data_status=state,evidence=[])
    assert _valid_answer(observed,standard=True)
    # This comparison remains protective even if the rubric later changes.
    result=compare(dict(row,observed=observed,status="PASS"),[DISH],instant=NOW)
    assert result["finding"]==expected and result["score_effect"] is False



@pytest.mark.parametrize("rows",[[dict(DISH,status="REVOKED")],[dict(DISH,review_only=True)],
    [dict(DISH,topic_id="topic:40")],[dict(DISH,entity_id="dst:da-nang")],
    [dict(DISH,value="Nội dung khác.")],[dict(DISH,sources=[])],[],[DISH,DISH]])
def test_snapshot_mismatch(answer_frozen,rows):
    row=report(answer_frozen)
    assert compare(row,rows,instant=NOW)["finding"]=="EVIDENCE_REVIEW"

def test_separate_inputs(answer_frozen):
    row=report(answer_frozen)
    assert compare(row,None,instant=NOW)["finding"]=="NO_SUPPLIED_SNAPSHOT"
    assert compare(dict(row,status="INSUFFICIENT_DATA"),[DISH],instant=NOW)["finding"]=="NO_PASS_TO_CHECK"
    assert compare(dict(row,effective_question=CASE.question),[DISH],instant=NOW)["finding"]=="CONTEXT_REVIEW"
    neg=dict(row["observed"],answer="Ninh Bình không có cơm cháy trong hồ sơ thử nghiệm.")
    assert compare(dict(row,observed=neg),[DISH],instant=NOW)["finding"]=="ANSWER_REVIEW"
