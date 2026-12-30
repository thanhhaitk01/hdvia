"""Venue evidence stays tied to the same performance, locality and claim."""
from itertools import permutations

import pytest

from knowledge_recognition import recognize
from qa.release_reference_cases import CASES
from selfqa_feedback_loop import offline
from test_reviewed_answer_scopes import answer_frozen, claim


_PERFORMANCE_QUESTIONS = (
    ("Hát Xoan Phú Thọ thường được biểu diễn ở không gian nào, gắn với nghi thức nào?", "nghi lễ"),
    ("Tại Phú Thọ, người dân hát Xoan ở đâu và trong dịp lễ nào?", "dịp tổ chức"),
    ("Không gian diễn xướng hát Xoan Phú Thọ gắn với nghi lễ nào?", "nghi lễ"),
)
_VENUE_FACTS = (
    "Đình Mẫu là không gian diễn xướng hát Xoan.",
    "Trong văn hóa Phú Thọ, đình và miếu là những không gian diễn xướng hát Xoan.",
    "Tại đình Mẫu, hát Xoan được diễn xướng.",
    "Hát Xoan được diễn xướng tại đình Mẫu.",
)


def _performance_claim(ident, text, *, place="Phú Thọ", name=None, **metadata):
    geography = recognize(place)["entities"][0]
    return claim("qa:" + ident, geography["entity_id"], name or geography["name"], "topic:18", "CULTURE",
                 text, "https://example.invalid/" + ident) | metadata


@pytest.mark.parametrize("question,second_facet", _PERFORMANCE_QUESTIONS)
@pytest.mark.parametrize("venue", _VENUE_FACTS)
def test_venue_evidence_can_name_the_place_before_the_art(answer_frozen, question, second_facet, venue):
    facts = {"nghi lễ": "Hát Xoan gắn với nghi lễ Mẫu.",
             "dịp tổ chức": "Hát Xoan được diễn xướng vào dịp hội Mẫu."}
    context = _performance_claim("occasion", facts[second_facet])
    venue_row = _performance_claim("venue", venue)
    with offline():
        for rows in ((venue_row, context), (context, venue_row)):
            result = answer_frozen(question, rows)
            assert result["intent"] == "CULTURE"
            assert result["data_status"] == "VERIFIED"
            assert not result["answer_scope_gaps"]
            assert venue in result["answer"] and facts[second_facet] in result["answer"]
            evidence = {item["fact"]: item for item in result["knowledge_evidence"]}
            assert evidence[venue]["performance_facets"] == ["không gian diễn xướng"]
            assert evidence[facts[second_facet]]["performance_facets"] == [second_facet]
            assert evidence[venue]["source_urls"] == venue_row["sources"]
            assert evidence[venue]["claim_revisions"] == [
                {"knowledge_id": venue_row["knowledge_id"], "revision": venue_row["revision"]},
            ]


@pytest.mark.parametrize("details", [
    "Đình Mẫu là không gian biểu diễn của múa Mẫu trước buổi hát Xoan.",
    "Tại đình Mẫu, múa Mẫu diễn xướng để giới thiệu về hát Xoan.",
    "Hát Xoan và múa Mẫu có nhiều điểm khác. Múa Mẫu diễn xướng ở đình Mẫu.",
    "Tại Huế, đình Mẫu là không gian diễn xướng hát Xoan.",
    "Đình Mẫu là không gian diễn xướng hát Xoan?",
    "Đình Mẫu không phải là không gian diễn xướng hát Xoan.",
])
def test_named_art_must_be_the_performance_at_this_venue(answer_frozen, details):
    question = _PERFORMANCE_QUESTIONS[0][0]
    ritual = _performance_claim("ritual", "Hát Xoan gắn với nghi lễ Mẫu.")
    wrong = _performance_claim("wrong", details)
    with offline():
        result = answer_frozen(question, [wrong, ritual])
    assert result["intent"] == "CULTURE"
    assert result["data_status"] == "PARTIAL"
    assert result["answer_scope_gaps"] == ["không gian diễn xướng"]
    assert result["sources"] == ritual["sources"]
    assert "đình mẫu" not in result["answer"].casefold()


def test_venue_query_distinguishes_a_place_from_a_ritual(answer_frozen):
    question = "Hát Xoan ở Phú Thọ gắn với không gian diễn xướng nào?"
    venue = _performance_claim("place-without-common-type", "Không gian diễn xướng hát Xoan tại A.")
    ritual = _performance_claim("ritual", "Hát Xoan được diễn xướng trong một nghi lễ Mẫu.")
    with offline():
        result = answer_frozen(question, [venue])
        assert result["data_status"] == "VERIFIED" and result["sources"] == venue["sources"]
        assert answer_frozen(question, [ritual])["data_status"] == "UNKNOWN"


def test_venue_deduplicates_the_same_place_and_withholds_conflicts(answer_frozen):
    question = _PERFORMANCE_QUESTIONS[0][0]
    ritual = _performance_claim("ritual", "Hát Xoan gắn với nghi lễ Mẫu.")
    left = _performance_claim("venue-left", _VENUE_FACTS[0])
    right = _performance_claim("venue-right", _VENUE_FACTS[-1])
    conflict = _performance_claim("venue-other", "Sân Mẫu là không gian diễn xướng hát Xoan.")
    retraction = _performance_claim("venue-denial", "Đình Mẫu không phải là không gian diễn xướng hát Xoan.")
    with offline():
        for rows in permutations((ritual, left, right)):
            result = answer_frozen(question, rows)
            assert result["data_status"] == "VERIFIED"
            assert set(result["sources"]) == set(ritual["sources"] + left["sources"] + right["sources"])
        for contradictory in (conflict, retraction):
            for rows in permutations((ritual, left, contradictory)):
                result = answer_frozen(question, rows)
                assert result["data_status"] == "PARTIAL"
                assert result["answer_scope_gaps"] == ["không gian diễn xướng"]
                assert result["sources"] == ritual["sources"]


def test_left_venue_does_not_import_wrong_locality_or_unreviewed_ritual(answer_frozen):
    question = _PERFORMANCE_QUESTIONS[0][0]
    venue = _performance_claim("venue", _VENUE_FACTS[0])
    wrong_ritual = _performance_claim("wrong-art", "Hò Mẫu gắn với nghi lễ Mẫu.")
    wrong_place = _performance_claim("different-locality", _VENUE_FACTS[0], place="Huế")
    not_hats_xoan = _performance_claim("court-music", "Điện Mẫu là không gian diễn xướng của Nhã nhạc.", place="Huế")
    with offline():
        for rows in ([], [wrong_place], [venue | {"status": "REVOKED"}],
                     [venue | {"publication_authorized": False, "publication_status": "REVIEW_REQUIRED"}]):
            assert answer_frozen(question, rows)["data_status"] == "UNKNOWN"
        partial = answer_frozen(question, [venue, wrong_ritual, wrong_place])
        assert partial["data_status"] == "PARTIAL"
        assert partial["answer_scope_gaps"] == ["nghi lễ"]
        assert partial["sources"] == venue["sources"]
        assert answer_frozen("Hát Xoan ở Huế gắn với không gian diễn xướng nào?",
                             [venue, not_hats_xoan])["data_status"] == "UNKNOWN"


@pytest.mark.parametrize("question", (
    "Những sự kiện hoặc lễ hội quan trọng nào từng hoặc đang gắn với Huế?",
    "Lễ hội hoặc sự kiện văn hóa nào gắn với Huế?",
    CASES["hue-festival-culture"].question,
))
def test_stable_culture_profile_and_2026_programme_are_distinct(answer_frozen, question):
    profile = claim("qa:confirmed-tradition", "dst:hue", "Huế", "topic:19", "FESTIVAL",
                    "Lễ hội Hoa Mẫu và lễ hội Sông Mẫu gắn với sinh hoạt cộng đồng Huế.",
                    "https://example.invalid/tradition") | {"festival_evidence_kind": "CULTURAL_PROFILE"}
    plan = claim("qa:2026-programme", "dst:hue", "Huế", "topic:19", "FESTIVAL",
                 "Lịch công bố năm 2026 dự kiến giới thiệu tiết mục Mẫu.",
                 "https://example.invalid/programme") | {"festival_evidence_kind": "ANNOUNCED_PROGRAMME"}
    conflict = profile | {"knowledge_id": "qa:conflict", "value": "Lễ hội Sông Mẫu không gắn với Huế."}
    candidate = profile | {"status": "CANDIDATE", "publication_authorized": False,
                           "publication_status": "REVIEW_REQUIRED"}
    revoked = profile | {"status": "REVOKED", "revision": 3}
    with offline():
        for rows in ([plan, profile], [profile, plan]):
            result = answer_frozen(question, rows)
            assert result["data_status"] == "VERIFIED"
            assert result["answer"] == profile["value"] and result["sources"] == profile["sources"]
            assert result["knowledge_evidence"][0]["claim_revisions"] == [
                {"knowledge_id": profile["knowledge_id"], "revision": profile["revision"]},
            ]
        for rows in ([], [plan], [plan, candidate], [revoked, plan], [profile, conflict], [conflict, profile]):
            result = answer_frozen(question, rows)
            assert result["data_status"] == "UNKNOWN"
            assert not result["knowledge_evidence"]
            assert "tiết mục Mẫu" not in result["answer"]
