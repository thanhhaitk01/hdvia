from tests.test_conversation_issue59 import chat


def test_home_leads_to_one_conversation_per_workspace(chat):
    hd, user = chat
    uid, _ = user("home")
    client = hd.app.test_client()
    guest = client.get("/").get_data(as_text=True)
    assert "hdvia-path-card" not in guest and "Đăng nhập để trò chuyện" in guest
    with client.session_transaction() as session:
        session["uid"], session["session_version"] = uid, 1
    root = client.get("/")
    assert root.status_code == 200 and root.cache_control.no_store
    assert 'id="query"' not in root.text and 'id="journey-chat-form"' not in root.text
    assert 'href="/hanh-trinh"' in root.text and 'href="/kham-pha"' in root.text
    assert 'name="password"' not in root.text and "Đăng nhập để trò chuyện" not in root.text
    bookmark = client.get("/?q=Hue&tag=a&tag=b")
    assert bookmark.status_code == 302 and bookmark.location == hd.ASSISTANT_PATH + "?q=Hue&tag=a&tag=b"
    for path in ["/hanh-trinh", "/kham-pha", hd.ASSISTANT_PATH]:
        response = client.get(path)
        html = response.get_data(as_text=True)
        assert response.status_code == 200 and response.cache_control.no_store
        assert html.count('id="journey-chat-form"') == html.count('id="query"') == 1
        assert "hdvia-path-card" not in html and "hdvia-workspace-a.css" in html
        assert "journey-voice" in html and "Lịch sử hành trình" in html


def test_topics_and_edits(chat):
    _, user = chat
    _, post = user("guide")
    token = None
    for question, facts in [
        ("Giới thiệu lịch sử và văn hóa Đà Nẵng", ["1858", "bả trạo"]),
        ("Viết thành bài thuyết minh trên xe", ["quý khách", "1858", "bả trạo"]),
        ("Rút gọn lại", ["1858", "bả trạo"]),
        ("Còn ẩm thực thì sao?", ["mì Quảng"]),
        ("Thanh Hoá", ["Pù Luông"]),
        ("Còn lịch sử?", ["1397"]),
        ("Viết thành lời thuyết minh tại điểm", ["quý khách", "1397"]),
    ]:
        r = post(question, token)
        assert all(f in r["answer"] for f in facts), (question, r["answer"])
        if question.startswith("Rút"):
            assert len(r["answer"]) < 200
        token = r["context_token"]
    _, other = user("other")
    assert "1397" not in other("Rút gọn lại", token)["answer"]


def test_mixed_dynamic_questions_are_left_to_specialists():
    from guide_reference import reference_reply
    for message in ["Lịch sử và giá vé Đà Nẵng", "Thuyết minh Thanh Hóa ngày mai có mưa không?",
                    "Đà Nẵng và Huế", "Đà Nẵng đến Hội An 2 ngày"]:
        assert reference_reply(message) is None
