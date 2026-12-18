"""Bounded signed context: preserve entity type and ambiguity across turns."""
import pytest
from chat_context import contextualize, issue_context, read_context


def context(*refs):
    token=issue_context("fixture-secret",1,2,{"subjects":list(refs),"intent":"HISTORY"})
    assert read_context("fixture-secret",token,2,2)=={}
    assert read_context("fixture-secret",token,1,3)=={}
    return read_context("fixture-secret",token,1,2)


def ref(name,kind,eid):
    return {"name":name,"entity_type":kind,"entity_id":eid}


def test_same_display_name_distinct_identities_requires_clarification():
    ctx=context(ref("Tên mẫu","PERSON","qa:a"),ref("Tên mẫu","LANDMARK","qa:b"))
    assert ctx["subjects"]==["Tên mẫu"]
    effective, scoped, clarification=contextualize("Lịch sử thì sao?",ctx)
    assert effective=="Lịch sử thì sao?" and not scoped and clarification


@pytest.mark.parametrize("kind,question",[
    ("PERSON","Món này có nguồn gốc gì?"),
    ("FOOD","Nhân vật đó sinh năm nào?"),
    ("FOOD","Địa điểm đó có gì?"),
    ("LANDMARK","Người này sinh năm nào?"),
])
def test_incompatible_reference_does_not_inherit(kind,question):
    ctx=context(ref("Đối tượng mẫu",kind,"qa:a"))
    assert contextualize(question,ctx)[2]


def test_matching_reference_and_preposition_preserved():
    food=context(ref("Bún bò Huế","FOOD","qa:a"))
    person=context(ref("Nhân vật mẫu","PERSON","qa:b"))
    place=context(ref("Hội An","HERITAGE_SITE","qa:c"))
    assert contextualize("Món đó ăn kèm gì?",food)==("Bún bò Huế ăn kèm gì?",False,"")
    assert contextualize("Nhân vật đó có đóng góp gì?",person)==("Nhân vật mẫu có đóng góp gì?",False,"")
    assert contextualize("Ở đó có lễ hội gì?",place)==("ở Hội An có lễ hội gì?",False,"")


def test_legacy_context_and_explicit_new_subject_unchanged():
    assert contextualize("Món này ăn kèm gì?",{"subjects":["Bún bò Huế"]})[0]=="Bún bò Huế ăn kèm gì?"
    ctx=context(ref("Bún bò Huế","FOOD","qa:a"))
    assert contextualize("Lịch sử Huế",ctx,True)==("Lịch sử Huế",False,"")
