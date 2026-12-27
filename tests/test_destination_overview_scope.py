"""Exercise short destination turns with an offline Production reader."""
import json

import pytest

from chat_context import contextualize, issue_context, read_context
from selfqa_feedback_loop import offline
from test_reviewed_answer_scopes import claim


@pytest.fixture
def chat(monkeypatch):
    import app
    import production_knowledge_reader as reader

    rows = []
    context = {}
    monkeypatch.setenv("HDVIA_AUTOMATION_STOP", "1")
    monkeypatch.setenv("VERCEL_ENV", "production")
    monkeypatch.setenv("HDVIA_PRODUCTION_LEDGER_READ", "1")
    monkeypatch.setenv("HDVIA_PUBLISHED_COGNITION", "1")
    monkeypatch.setattr(reader, "production_snapshot", lambda: tuple(json.dumps(r).encode() for r in rows))

    def ask(message):
        nonlocal context
        with offline(), app.app.test_request_context("/api/v1/conversation"):
            entities = app.conversation_engine.recognition(message)["entities"]
            effective, scoped, clarification = contextualize(
                message, context, bool(entities), explicit_places=[e["name"] for e in entities])
            assert effective == message and not scoped and not clarification
            result, error = app._ai_query_analyze(effective, chat_context={})
            assert not error
            token = issue_context("test", 1, 1, result, message=message)
            context = read_context("test", token, 1, 1)
            assert context
            return app._conversation_reply(message, result, None, token, False).get_json()

    return rows, ask


def narrow():
    return claim("qa:site", "dst:da-nang", "Đà Nẵng", "overview", "DESTINATION",
                 "Ở Đà Nẵng, Ngũ Hành Sơn có đá cẩm thạch.",
                 "https://csdl.vietnamtourism.gov.vn/dest/?item=16")


@pytest.mark.parametrize("with_site", [False, True])
def test_short_alias_then_new_city(chat, with_site):
    rows, ask = chat
    if with_site:
        rows.append(narrow())
    hill = ask("Bà Nà")
    city = ask("Đà Nẵng")
    assert "Bà Nà Hills" in hill["answer"] and "Cầu Vàng" in hill["answer"]
    assert "Đà Nẵng" in city["answer"] and "Bà Nà" not in city["answer"]
    assert "Ngũ Hành Sơn" not in city["answer"]
    for reply in (hill, city):
        assert reply["answer_basis"]["data_status"] == "REFERENCE"
        assert not reply["answer_basis"].get("verified_sources")
        assert not reply["result"].get("knowledge_evidence")


def test_correct_city_overview_keeps_its_own_sources(chat):
    rows, ask = chat
    broad = claim("qa:city", "dst:da-nang", "Đà Nẵng", "overview", "DESTINATION",
                  "Đà Nẵng là một thành phố ven biển miền Trung.")
    rows.extend([narrow(), broad])
    city = ask("Đà Nẵng")
    assert broad["value"] in city["answer"]
    assert "Ngũ Hành Sơn" not in city["answer"]
    assert city["answer_basis"]["data_status"] == "VERIFIED"
    assert city["answer_basis"]["verified_sources"] == broad["sources"]


@pytest.mark.parametrize("message", ["Giá vé Bà Nà hôm nay?", "Bà Nà có an toàn không?", "Bà Nà và Đà Nẵng"])
def test_alias_does_not_turn_a_different_request_into_an_introduction(message):
    from guide_vietnam import reference
    assert reference(message) is None
