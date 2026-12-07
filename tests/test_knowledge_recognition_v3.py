import pytest
from unittest.mock import Mock
from knowledge_recognition import recognize, taxonomy, build_index
from conversation_engine import ConversationIntelligenceEngine

def test_taxonomy_has_all_40_groups_and_population_detail():
    rows=taxonomy()
    assert len(rows)==len({x["id"] for x in rows})==40
    assert len(next(x for x in rows if x["id"]=="topic:31")["children"])==10
    r=recognize("Huế có bao nhiêu dân số, bao nhiêu dân tộc cùng sinh sống?")
    assert "topic:31" in r["topics"]

@pytest.mark.parametrize("query,entity,typ",[
    ("Nguyễn Du cuộc đời và sự nghiệp","Nguyễn Du","PERSON"),
    ("Nguyen Trai văn hóa Việt Nam","Nguyễn Trãi","PERSON"),
    ("Lễ hội Gióng ở Sóc Sơn","Lễ hội Gióng ở Sóc Sơn","FESTIVAL"),
    ("Đình làng Đình Bảng","Đình Đình Bảng","COMMUNAL_HOUSE"),
    ("Đền Hùng","Đền Hùng","TEMPLE"),
    ("Chùa Thiên Mụ","Chùa Thiên Mụ","PAGODA"),
    ("Văn Miếu – Quốc Tử Giám","Văn Miếu – Quốc Tử Giám","SHRINE"),
    ("Miếu Bà Chúa Xứ Núi Sam","Miếu Bà Chúa Xứ Núi Sam","SHRINE"),
    ("Địa đạo Củ Chi","Địa đạo Củ Chi","HISTORIC_SITE"),
    ("Bún bò Huế","Bún bò Huế","FOOD"),
    ("Nhà Nguyễn","Nhà Nguyễn","DYNASTY"),
    ("Sông Hương","Sông Hương","RIVER"),
    ("Đại Nội Huế","Đại Nội","HISTORIC_SITE"),
    ("Vịnh Hạ Long","Vịnh Hạ Long","BAY"),
])
def test_subject_type_and_longest_span(query,entity,typ):
    r=recognize(query)
    assert r["status"]=="RECOGNIZED",r
    assert [(x["name"],x["entity_type"]) for x in r["entities"]]==[(entity,typ)],r

def test_admin_index_keeps_staging_status_and_distinct_ids():
    r=recognize("Phường Ba Đình")
    assert any(x["entity_type"]=="COMMUNE" and x["recognition_status"]=="PENDING_OFFICIAL_RECONCILIATION" for x in r["entities"])
    assert recognize("Thành phố Hà Nội")["entities"][0]["entity_id"]=="adm:01"

def test_route_preserves_multiple_entities():
    r=recognize("Đà Nẵng - Hội An - Huế")
    assert [x["name"] for x in r["entities"]]==["Đà Nẵng","Hội An","Huế"]

def test_no_external_resolution_for_local_landmark(monkeypatch):
    import conversation_engine as m
    spy=Mock(side_effect=AssertionError("local recognition must not call provider"))
    monkeypatch.setattr(m,"EntityResolver",spy)
    e=ConversationIntelligenceEngine()
    assert e.resolve_places("Chùa Thiên Mụ")[0]["name"]=="Chùa Thiên Mụ"
    assert e.resolve_places("Nguyễn Du")==[]
    spy.assert_not_called()

def test_person_never_uses_unrelated_destination_facts(monkeypatch):
    import conversation_engine as m
    spy=Mock(return_value=[{"destination":"Hội An","title":"Hội An","category":"văn hóa","summary":"sai đối tượng","status":"VERIFIED"}])
    monkeypatch.setattr(m,"search_knowledge",spy)
    # Test the missing-claim boundary independently of shipped reviewed content.
    import knowledge_cognition
    monkeypatch.setattr(knowledge_cognition,"load_typed_claims",lambda:[])
    e=ConversationIntelligenceEngine()
    r=e.answer("Giới thiệu cuộc đời và sự nghiệp Nguyễn Du")
    assert "Nguyễn Du" in r["answer"] and "Hội An" not in r["answer"]
    assert r["data_status"]=="UNKNOWN" and r["places"]==[]
    spy.assert_not_called()

def test_unknown_subject_cannot_inherit_other_places(monkeypatch):
    import conversation_engine as m
    monkeypatch.setenv("HDVIA_AUTO_ENTITY_RESOLVE","0")
    monkeypatch.setenv("HDVIA_AI_AUTO_ENRICH","0")
    monkeypatch.setattr(m,"search_knowledge",lambda *a,**k:[{"destination":"Hội An","title":"Hội An văn hóa","category":"văn hóa","summary":"sai đối tượng","status":"VERIFIED"}])
    e=ConversationIntelligenceEngine()
    r=e.answer("Văn hóa của đối tượng QA không tồn tại",resolved_places=[],detected_intents=["CULTURE"])
    assert "Hội An" not in r["answer"] and r["data_status"]!="VERIFIED"

def test_accented_homonyms_are_not_silently_folded():
    from knowledge_recognition import normalize
    assert normalize("Tân An") != normalize("Tân Ân")
    assert normalize("Tân An",fold=True)==normalize("Tân Ân",fold=True)

def test_same_name_communes_remain_ambiguous():
    idx,_=build_index()
    names=[k for k,v in idx[False].items() if len([r for r in v.values() if r["entity_type"]=="COMMUNE"])>1]
    assert names
    r=recognize(names[0])
    assert r["status"]=="AMBIGUOUS" and not r["entities"]

def test_reviewed_aliases_share_identity_and_son_tra_stays_distinct():
    for a,b in [("Dinh Độc Lập","Dinh Thống Nhất"),("Đảo Ti Tốp","Đảo Titop")]:
        assert recognize(a)["entities"][0]["entity_id"]==recognize(b)["entities"][0]["entity_id"]
    assert recognize("Phường Sơn Trà")["entities"][0]["entity_id"]!=recognize("Bán đảo Sơn Trà")["entities"][0]["entity_id"]
    assert recognize("Sơn Trà")["status"]=="AMBIGUOUS"

def test_unknown_named_site_cannot_inherit_parent_province(monkeypatch):
    import conversation_engine as m
    spy=Mock(side_effect=AssertionError("unresolved site must not use province evidence"))
    monkeypatch.setattr(m,"search_knowledge",spy)
    e=ConversationIntelligenceEngine()
    q="Giới thiệu lịch sử chùa QA chưa xác minh Hà Nội"
    assert recognize(q)["status"]=="UNRESOLVED_SPECIFIC"
    assert e.resolve_places(q)==[]
    r=e.answer(q)
    assert r["data_status"]=="UNKNOWN" and not r["places"]
    spy.assert_not_called()

def test_generic_temple_question_keeps_province():
    assert recognize("Huế có những chùa nào")["status"]=="RECOGNIZED"

def test_pending_admin_is_not_presented_as_verified():
    e=ConversationIntelligenceEngine()
    r=e.answer("Phường Ba Đình thuộc tỉnh nào?")
    assert r["data_status"]=="UNKNOWN" and "đối chiếu" in r["answer"]


def test_religious_category_enumeration_is_not_an_unknown_landmark():
    r=recognize("Giới thiệu đình, đền, chùa, miếu, phủ, nhà thờ của Thành phố Huế.")
    assert r["status"]=="RECOGNIZED"
    assert "topic:21" in r["topics"]
    assert not r["unresolved_specific"]
    assert recognize("Đình, đền, chùa, miếu, phủ, nhà thờ; chùa QA chưa xác minh Hà Nội")["status"]=="UNRESOLVED_SPECIFIC"


@pytest.mark.parametrize("question,unwanted",[
    ("Giới thiệu lịch sử của Tỉnh Điện Biên.","topic:06"),
    ("Giới thiệu ẩm thực của Tỉnh Phú Thọ.","topic:21"),
    ("Giới thiệu văn hóa của Thành phố Hồ Chí Minh.","topic:04"),
    ("Giới thiệu lịch sử Huế, không đề cập số liệu chưa kiểm chứng.","topic:21"),
    ("Giới thiệu kinh tế và biên giới của Tỉnh Cao Bằng.","topic:06"),
])
def test_proper_names_and_accented_homographs_are_not_requested_topics(question,unwanted):
    assert unwanted not in recognize(question)["topics"]

def test_explicit_accented_and_unaccented_topics_still_recognized():
    from knowledge_recognition import classify_topics
    assert "topic:06" in classify_topics("biển đảo")
    assert "topic:06" in classify_topics("bien dao")
    assert "topic:21" in classify_topics("chùa")
    assert "topic:21" not in classify_topics("chưa kiểm chứng")

@pytest.mark.parametrize("name,province",[("Hoàng Sa","Thành phố Đà Nẵng"),("Trường Sa","Tỉnh Khánh Hòa")])
def test_special_zone_admin_lookup_is_not_replaced_by_sovereignty(name,province):
    engine=ConversationIntelligenceEngine()
    answer=engine.answer(f"Xác định đúng đơn vị hành chính Đặc khu {name}, thuộc {province}.")
    assert answer["intent"]!="SOVEREIGNTY"
    assert name in answer["answer"]
    assert engine.answer(f"Chủ quyền quần đảo {name}")["intent"]=="SOVEREIGNTY"
