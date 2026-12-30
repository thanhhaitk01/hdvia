"""Stable cultural scope is independent of scheduled and actual editions."""
from itertools import permutations

import pytest

from qa.release_reference_cases import CASES
from selfqa_feedback_loop import offline
from test_reviewed_answer_scopes import answer_frozen, claim


@pytest.mark.parametrize("question", [
    "Những sự kiện hoặc lễ hội quan trọng nào từng hoặc đang gắn với Huế?",
    "Lễ hội hoặc sự kiện văn hóa nào gắn với Huế?",
    "Tại Huế, các sự kiện văn hóa nổi bật gắn với địa phương là gì?",
    CASES["hue-festival-culture"].question,
])
def test_festival_examples_bind_stable_profiles_in_either_order(answer_frozen, question):
    profile = claim("qa:stable", "dst:hue", "Huế", "topic:19", "FESTIVAL",
                    "Lễ hội Ngày Mẫu gắn với văn hóa Huế.",
                    "https://example.invalid/stable") | {"festival_evidence_kind": "CULTURAL_PROFILE"}
    plan = claim("qa:plan", "dst:hue", "Huế", "topic:19", "FESTIVAL",
                 "Ngày 14/02/2026 có chương trình Trăng Mẫu.",
                 "https://example.invalid/scheduled") | {
                     "festival_evidence_kind": "ANNOUNCED_PROGRAMME",
                     "verification_scope": "PUBLISHER_SUPPORTED_STABLE_CLAIM_ONLY",
                 }
    duplicate = profile | {"knowledge_id": "qa:second-stable", "revision": 5}
    conflict = profile | {"knowledge_id": "qa:different", "value": "Không có lễ hội Ngày Mẫu."}
    with offline():
        for rows in permutations([plan, profile, duplicate]):
            result = answer_frozen(question, rows)
            assert result["data_status"] == "VERIFIED"
            assert result["answer"] == profile["value"]
            assert result["sources"] == profile["sources"]
            assert {item["knowledge_id"] for e in result["knowledge_evidence"]
                    for item in e["claim_revisions"]} == {"qa:stable", "qa:second-stable"}
        for rows in ([plan], [profile | {"status": "REVOKED"}, plan], [profile, conflict], [conflict, profile]):
            result = answer_frozen(question, rows)
            assert result["data_status"] in {"UNKNOWN", "REFERENCE"}
            assert not set(profile["sources"] + plan["sources"]) & set(result["sources"])


def test_coastal_community_ignores_wrong_topic_and_revoked_rows(answer_frozen):
    question = CASES["coastal-community-evidence"].question
    community = claim("qa:community", "dst:da-nang", "Đà Nẵng", "topic:17", "PEOPLE",
                      "Làng chài Xóm Mẫu là cộng đồng ven biển Đà Nẵng.",
                      "https://example.invalid/community") | {"question": question}
    census = claim("qa:census", "dst:da-nang", "Đà Nẵng", "topic:31", "PEOPLE",
                   "Khu vực có 500 cư dân theo tổng điều tra.",
                   "https://example.invalid/census") | {"question": question}
    with offline():
        for rows in ([census, community], [community, census]):
            result = answer_frozen(question, rows)
            assert result["data_status"] == "VERIFIED"
            assert result["answer"] == community["value"]
            assert result["sources"] == community["sources"]
        assert answer_frozen(question, [census])["data_status"] == "UNKNOWN"
        assert answer_frozen(question, [community | {"status": "REVOKED"}, census])["data_status"] == "UNKNOWN"
