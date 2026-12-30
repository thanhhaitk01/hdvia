"""Source projection only, with synthetic text. No production claim or outside calls."""
import pytest

from knowledge_recognition import recognize
from learning_recheck import introduction
from selfqa_feedback_loop import offline
from test_reviewed_answer_scopes import answer_frozen

QUESTION = "Giới thiệu về Quan họ ở Bắc Ninh?"
URL = "https://example.invalid/qa/cultural-document"


def reviewed_intro(*, raw=False):
    found = recognize(QUESTION)
    place, = found["entities"]
    assert place["name"] == "Bắc Ninh"
    row = dict(knowledge_id="qa:intro-link", entity_id=place["entity_id"],
               entity=place["name"], topic_id="topic:18", domain="CULTURE",
               value="Ví dụ thử nghiệm, chỉ để kiểm tra liên kết.",
               question=QUESTION, status="VERIFIED", revision=1,
               publication_authorized=True, publication_status="APPROVED_FOR_PUBLICATION",
               origin_candidate_ids=[1], sources=[URL],
               provenance=[dict(source="QA", locator="Mục minh họa", url=URL)])
    if raw:
        return row
    answer = introduction(QUESTION, found, [row])
    assert answer and answer["knowledge_evidence"][0]["source_urls"] == [URL]
    return dict(answer, query=QUESTION, intent="CULTURE",
                subjects=[{k: place[k] for k in ("entity_id", "entity_type", "name")}])


@pytest.mark.parametrize("mode", ["VERIFIED", "PARTIAL", "REVOKED", "ARCHIVED", "HOLD"])
def test_intro_chat_verified_sources(monkeypatch, tmp_path, mode):
    monkeypatch.setenv("HDVIA_RUNTIME_ROOT", str(tmp_path))
    monkeypatch.setenv("HDVIA_AUTOMATION_STOP", "1")
    with offline():
        import app as web
        answer = reviewed_intro()
        evidence, = answer["knowledge_evidence"]
        if mode == "REVOKED":
            evidence["status"] = "REVOKED"
        elif mode == "HOLD":
            evidence["publication_authorized"] = False
        elif mode == "PARTIAL":
            answer["data_status"] = "PARTIAL"
        with web.app.test_request_context("/api/v1/conversation", method="POST"):
            payload = web._conversation_reply(QUESTION, answer, None, "", False,
                                               archived=mode == "ARCHIVED").get_json()

    basis = payload["answer_basis"]
    if mode in {"VERIFIED", "PARTIAL"}:
        assert basis["data_status"] == mode
        assert basis.get("verified_sources") == [URL]
    else:
        assert "verified_sources" not in basis
        assert not payload["adaptive_content"].get("sources")
        if mode != "ARCHIVED":
            assert basis["data_status"] == "UNKNOWN"
            assert URL not in str(payload)


def test_stopped_intro_only_from_frozen_selection(answer_frozen, monkeypatch):
    from qa import frozen_answer_scope
    row = reviewed_intro(raw=True)
    with offline():
        result = answer_frozen(QUESTION, [row])
        assert result["data_status"] == "VERIFIED" and result["sources"] == [URL]
        assert row["value"] in result["answer"]
        for rows in ([row, dict(row, knowledge_id="qa:other")], [dict(row, review_only=True)],
                     [dict(row, status="REVOKED")], [dict(row, publication_authorized=False)]):
            assert row["value"] not in answer_frozen(QUESTION, rows)["answer"]
        monkeypatch.setattr(frozen_answer_scope, "frozen_selection", lambda *_: False)
        assert row["value"] not in answer_frozen(QUESTION, [row])["answer"]
