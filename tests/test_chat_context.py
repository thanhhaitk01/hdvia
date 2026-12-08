from chat_context import contextualize, issue_context, read_context, relevant_suggestions

HOI_AN = {"subjects": ["Hội An"], "intent": "HISTORY"}
def test_followup_history_and_script():
    q, scoped, clarification = contextualize("Nơi này hình thành từ bao giờ?", HOI_AN)
    assert "Hội An" in q and "Lịch sử" in q and not scoped and not clarification
    q, _, _ = contextualize("Viết thành bài thuyết minh 5 phút", HOI_AN)
    assert "lịch sử của Hội An" in q
    assert contextualize("Ẩm thực thì sao?", HOI_AN)[0].endswith("Hội An")

def test_new_subject_not_inherited_and_ambiguity():
    assert contextualize("Lịch sử Huế", HOI_AN, True)[0] == "Lịch sử Huế"
    assert contextualize("Chùa mới tên gì?", HOI_AN)[0] == "Chùa mới tên gì?"
    assert contextualize("Nơi này có gì?", {"subjects":["Huế","Hội An"]})[2]
    assert contextualize("Nơi này có gì?", {})[2]

def test_token_signature_account_and_session_isolation():
    token = issue_context("test-secret", 1, 2, {"places":[{"name":"Hội An"}], "intent":"HISTORY"})
    assert read_context("test-secret", token, 1, 2)["subjects"] == ["Hội An"]
    assert read_context("test-secret", token, 2, 2) == {}
    assert read_context("test-secret", token, 1, 3) == {}
    assert read_context("wrong", token, 1, 2) == {}
    assert read_context("test-secret", token + "tampered", 1, 2) == {}

def test_scoped_journey_and_no_generic_suggestions():
    ctx = {"journey_id": 5, "subjects":["Huế","Hội An"]}
    assert contextualize("Đổi ngày 2 sang Đà Nẵng", ctx, True)[1]
    assert contextualize("Ngày 2 mưa thì làm sao?", ctx)[1]
    assert relevant_suggestions({"answer":"Chưa có đủ thông tin", "places":[{"name":"Huế"}]}, "Huế") == []
    assert relevant_suggestions({"answer":"Thông tin về nhân vật", "intent":"PEOPLE"}, "Nhân vật") == []

def test_suggestions_match_answer_subject_and_available_facet():
    result = {"answer":"Hội An là thương cảng cổ.", "intent":"HISTORY", "data_status":"VERIFIED",
              "places":[{"name":"Hội An"}],
              "knowledge_evidence":[{"subject":"Hội An","claim_key":"HISTORY","fact":"Thương cảng cổ"}],
              "destination_context":[{"name":"Huế","food":"Bún bò"}]}
    assert relevant_suggestions(result, "Lịch sử Hội An") == ["Viết bài thuyết minh về lịch sử của Hội An"]
