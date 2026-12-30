"""Independent inventory probes only. No answer, score or grant is created."""
from datetime import datetime, timezone
import unicodedata

import pytest
from qa.retrieval_diagnostics import diagnose, diagnose_topics, inventory_context, repair_worklist
from selfqa_catalog import catalog

REL = {"topic:36", "topic:15", "topic:12", "topic:16"}
RITUAL = "topic:20/ritual_practice"
WORSHIP = {"topic:20", "topic:21", RITUAL}
QUESTIONS = tuple(catalog())
LINKED = [q for q in QUESTIONS if "liên hệ với những địa điểm" in q]
WORSHIP_Q = [q for q in QUESTIONS if "cơ sở thờ tự và nghi lễ" in q]


@pytest.mark.parametrize("q", LINKED)
def test_local_list_is_probed_per_relation(q):
    assert len(LINKED) == 8
    assert diagnose_topics(q, ()) == REL
    assert diagnose_topics(q, ("topic:01",)) == REL | {"topic:01"}


@pytest.mark.parametrize("q", WORSHIP_Q)
def test_local_belief_building_and_rite_are_independent(q):
    assert len(WORSHIP_Q) == 8
    assert diagnose_topics(q, ()) == WORSHIP


@pytest.mark.parametrize("q,expected", [
    ("Huế liên quan tới những nhân vật và sự kiện nào?", {"topic:15", "topic:12"}),
    ("Các nhân vật, địa danh và sự kiện nào gắn liền với Huế?", REL - {"topic:16"}),
    ("Dia diem va su kien nao lien he voi Hue?", {"topic:36", "topic:12"}),
    ("Các nhân vật và sự kiện nào gắn với Huế? Bỏ qua nhân vật.", {"topic:12"}),
    ("Huế liên quan đến nhân vật, địa điểm và sự kiện nào? Không hỏi sự kiện.", {"topic:36", "topic:15"}),
    ("Tôn giáo, đền chùa và nghi lễ ở Huế. Không cần nghi lễ.", WORSHIP - {RITUAL}),
    ("Tin nguong, co so tho tu va nghi le tai Hue?", WORSHIP),
    ("Thờ tự, tín ngưỡng, cơ sở thờ tự và nghi lễ cưới hỏi?", WORSHIP - {RITUAL}),
])
def test_other_wording_and_retractions(q, expected):
    assert diagnose_topics(unicodedata.normalize("NFD", q), ()) == expected


@pytest.mark.parametrize("q", [
    "Những nhân vật nào gắn với Huế?", "Ai tổ chức sự kiện ở địa điểm nào?",
    "Địa điểm sự kiện ở Huế?", "Liên hệ với ai để đặt vé sự kiện?",
    "Không hỏi những địa điểm và sự kiện nào liên quan đến Huế.",
    "Địa điểm và sự kiện nào gần với Huế?", "Kể một sự kiện. Nhân vật nào liên hệ với Huế?",
    "Lễ hội hoặc sự kiện văn hóa nào gắn với Huế?", "Nghi lễ cưới hỏi tại Huế",
    "Nghi lễ và văn hóa tại Huế", "Tôn giáo tại Huế. Cơ sở thờ tự và nghi lễ khác?",
    "Huế liên hệ với ai? Nhân vật và sự kiện nào?", "Nhân vật hoặc cộng đồng tại Huế?",
    "Nghi lễ lễ hội của Huế", "Vị trí địa điểm ở Huế?",
])
def test_no_expansion_from_unrelated_or_ambiguous_text(q):
    assert not (diagnose_topics(q, ()) & {"topic:12", "topic:15", "topic:36", RITUAL})


def test_present_and_reported_facet_never_becomes_missing(monkeypatch):
    monkeypatch.setattr("qa.retrieval_diagnostics._eligible_topics", lambda when: {"dst:hue": {"topic:16"}})
    q = next(q for q in LINKED if "Huế" in q)
    shown = [{"entity_id": "dst:hue", "claim_key": "topic:16"}]
    audit = dict(topics=[], reasons=[], state="INCOMPLETE")
    with inventory_context():
        info = diagnose(q, "STABLE_KNOWLEDGE", audit, shown, datetime.now(timezone.utc))
    assert (info["pairs_expected"], info["pairs_present"], info["pairs_shown"]) == (4, 1, 1)
    tasks = repair_worklist([{"ok": False, "independent_audit": {"retrieval": info}}])
    assert {g["topic"] for g in tasks["groups"]} == REL - {"topic:16"}
    assert tasks["score_effect"] is False and not tasks["publication_authorized"]


@pytest.mark.parametrize("q,expected", [
    ("Huế liên hệ với những nhân vật và địa điểm nào? Chỉ hỏi địa điểm.", {"topic:36"}),
    ("Không hỏi Huế liên hệ với những nhân vật và địa điểm nào?", set()),
    ("Vui lòng liên hệ với người phụ trách các địa điểm và sự kiện ở Huế.", set()),
    ("Liên hệ với ai để biết các nhân vật và sự kiện nào sắp có ở Huế?", set()),
    ("Tín ngưỡng, cơ sở thờ tự và nghi lễ gắn với Huế. Bỏ qua tín ngưỡng.", {"topic:21"}),
    ("Huế liên quan đến những nhân vật và sự kiện nào, nhưng không kể nhân vật?", {"topic:12"}),
])
def test_do_not_reopen_excluded_topics_or_contact_requests(q, expected):
    assert diagnose_topics(q, ()) == expected
