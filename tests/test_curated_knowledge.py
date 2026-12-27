"""Synthetic internal QA decisions, never promoted or used as release evidence."""
from copy import deepcopy
import json

import pytest

from knowledge_claims import has_public_evidence
from qa import curated_knowledge as review
from research_evidence_ledger import ResearchEvidenceLedger


class Store:
    def __init__(self):
        self.items = {}
        self.calls = 0

    def put(self, key, payload):
        self.items[key] = dict(task_key=key, revision=1, payload=payload)

    def current_many(self, keys):
        self.calls += 1
        return deepcopy({k: self.items[k] for k in keys if k in self.items})


@pytest.fixture
def sample(monkeypatch, tmp_path):
    for name in ("VERCEL", "HDVIA_PRODUCTION_LEDGER_READ"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("VERCEL_ENV", "qa")
    monkeypatch.setenv("HDVIA_AUTOMATION_STOP", "1")
    monkeypatch.setenv("HDVIA_TASK_CHECKPOINT_BACKEND", "file")
    batch = dict(schema="hdvia-qa-curation-v1", purpose="INTERNAL_QA_ONLY",
                 evidence_base=review.BASE, publication_authorized=False, execution_authorized=False)
    ledger = ResearchEvidenceLedger(tmp_path)
    task = dict(entity_id="dst:hoi-an", entity="Hội An", question="Câu hỏi mẫu", topic_id="topic:19",
                domain="FESTIVAL", scope="Phạm vi mẫu", event_year=2025, claim_slot="test-slot")
    observations = [dict(source="manual:" + k, source_family=k, source_url=f"https://{k}.invalid/",
                         value={"description": "Ví dụ thử nghiệm."},
                         attribution=dict(publisher=k, locator="đoạn 1", review_only=True,
                                          publication_authorized=False)) for k in ("one", "two")]
    ledger.record(task, observations, status="CANDIDATE_REVIEW")
    rows = list(map(json.loads, ledger.path.read_text().splitlines()))

    def make(change=None):
        store = Store()
        copies = deepcopy(rows)
        decision = dict(id="test", subject=task["entity_id"], slot=task["claim_slot"], scope=task["scope"],
                        topic=task["topic_id"], year=2025, text="Ví dụ thử nghiệm.",
                        decision="APPROVED_FOR_QA", review_type="SUPPORT", corroboration=[])
        if change:
            change(decision, copies)
        for row in copies:
            store.put("evidence:" + row["evidence_id"], row)
        decision["source_check"] = [dict(id=r["evidence_id"], digest=review._digest(r), direct=True)
                                    for r in copies]
        payload = dict(batch, decisions=[decision])
        pin = review._digest(payload)
        monkeypatch.setattr(review, "BATCH_SHA256", pin)
        store.put("qa-curation:" + pin, payload)
        return store
    return make


def test_exact_qa_cards_are_not_public(sample):
    store = sample()
    cards = review.reviewed_cards(store)
    assert len(cards) == 1 and store.calls == 2
    assert cards[0]["claim_slot"] == "test-slot"
    assert not has_public_evidence(cards[0]) and cards[0]["publication_authorized"] is False
    assert len(cards[0]["sources"]) == 2 and cards[0]["data_status"] == "REFERENCE"
    assert review.lookup(cards, place="Hội An", topic="topic:19", year=2025) == list(cards)
    for place, topic, year in [("Hội An", "topic:19", 2026), ("Hội An", "topic:26", None),
                               ("Hội An và Huế", "topic:19", None), ("Huế", "topic:19", None),
                               ("Phố cổ Hội An", "topic:19", None), ("Không phải Hội An", "topic:19", None)]:
        assert not review.lookup(cards, place=place, topic=topic, year=year)


@pytest.mark.parametrize("name,value", [("VERCEL_ENV", "preview"), ("VERCEL_ENV", "production"),
                                       ("HDVIA_AUTOMATION_STOP", "0"), ("VERCEL", "1"),
                                       ("HDVIA_PRODUCTION_LEDGER_READ", "1")])
def test_no_out_of_scope_read(sample, monkeypatch, name, value):
    store = sample()
    monkeypatch.setenv(name, value)
    with pytest.raises(review.ReviewUnavailable):
        review.reviewed_cards(store)
    assert store.calls == 0


@pytest.mark.parametrize("mutation", [
    lambda d, rows: d.update(text="Khác chứng cứ"),
    lambda d, rows: d.update(subject="wrong"),
    lambda d, rows: d.update(year=2026),
    lambda d, rows: d.update(slot="other"),
    lambda d, rows: d.update(decision="CANDIDATE"),
    lambda d, rows: rows[0].update(source_family="two"),
    lambda d, rows: rows[0].update(publication_status="PUBLISHED"),
    lambda d, rows: rows[0].update(content_sha256="0" * 64),
    lambda d, rows: rows.pop(),
])
def test_bad_binding_even_if_batch_was_pinned(sample, mutation):
    with pytest.raises(review.ReviewUnavailable):
        review.reviewed_cards(sample(mutation))


def test_unresolved_entity_never_served(sample):
    store = sample(lambda d, _: d.update(decision="HOLD_IDENTITY", text=None))
    assert review.reviewed_cards(store) == ()


@pytest.mark.parametrize("fault", ["source", "missing", "revision", "batch", "race"])
def test_atomic_inventory_read(sample, fault):
    store = sample()
    first = next(iter(store.items))
    if fault == "source":
        store.items[first]["payload"]["attribution"]["publisher"] = "another"
    if fault == "missing":
        del store.items[first]
    if fault == "revision":
        store.items[first]["revision"] = 2
    pin_key = "qa-curation:" + review.BATCH_SHA256
    if fault == "batch":
        store.items[pin_key]["payload"]["decisions"][0]["text"] = "other"
    if fault == "race":
        original = store.current_many

        def changed(keys):
            result = original(keys)
            store.items[pin_key]["revision"] = 2
            return result
        store.current_many = changed
    with pytest.raises(review.ReviewUnavailable):
        review.reviewed_cards(store)


@pytest.fixture
def note(monkeypatch):
    """In-memory card projections for retrieval only, without any ledger."""
    from knowledge_recognition import recognize

    monkeypatch.setenv("VERCEL_ENV", "qa")
    monkeypatch.setenv("HDVIA_AUTOMATION_STOP", "1")
    monkeypatch.setenv("HDVIA_PRODUCTION_LEDGER_READ", "0")
    monkeypatch.delenv("VERCEL", raising=False)

    def create(place="Hội An", topic="topic:40", **fields):
        owner, = recognize(place)["entities"]
        return {**dict(entity=place, entity_id=owner["entity_id"], topic_id=topic,
                       question="Khi tham quan Chùa Cầu ở Hội An, du khách có thể quan sát điều gì?",
                       answer="Chùa Cầu ở Hội An có chi tiết minh họa.", event_year=None,
                       review_only=True, publication_authorized=False, publication_status="NOT_PUBLISHED",
                       data_status="REFERENCE", claim_slot="sample:one"), **fields}
    return create


def test_subject_narrows_the_original_scope_without_relabelling(note):
    card = note()
    cards = [card, note(question="Hội An có đặc điểm gì?", answer="Hội An có ví dụ.", claim_slot="sample:two")]
    original = deepcopy(cards)
    key = dict(place="Hội An", topic="topic:40")
    assert review.lookup(cards, **key) == cards
    assert review.lookup(cards, **key, subject="Chùa Cầu") == [card]
    assert review.lookup(cards, **key, subject="Hội An") == [cards[1]]
    assert not review.lookup(cards, place="Chùa Cầu", topic="topic:40", subject="Chùa Cầu")
    assert not review.lookup(cards, **key, subject="Chùa Cầu", slot="sample:two")
    assert not review.lookup(cards, **key, subject="Chùa Cầu và Hội An")
    assert not review.lookup(cards, **key, subject="Chua Cau")
    assert cards == original and not has_public_evidence(card)


def test_subject_requires_one_exact_scope_and_supplementary_filters_do_not_widen_it(note):
    cards = [note(topic="topic:19", event_year=year, claim_slot="sample:" + str(year))
             for year in (2024, 2025)]
    key = dict(place="Hội An", topic="topic:19", subject="Chùa Cầu")
    assert not review.lookup(cards, **key)
    assert review.lookup(cards, **key, year=2024) == cards[:1]
    assert review.lookup(cards, **key, slot="sample:2025") == cards[1:]
    assert not review.lookup(cards, **key, year=2024, slot="sample:2025")
    assert not review.lookup(cards, **key, slot="")
    assert not review.lookup(cards, **key, slot="sample:")
    assert not review.lookup(cards, **key, slot="SAMPLE:2025")
    assert not review.lookup(cards + cards, **key, slot="sample:2024")
    assert not review.lookup(cards, place="Hội An", topic="topic:40", slot="sample:2024")


def test_subject_requires_mention_in_question_and_note_plus_compatible_locality(note):
    for card in (note(answer="Chỉ nhắc tới Hội An."), note(question="Thông tin nào về Hội An?"),
                 note(place="Huế"), note(question="So sánh Chùa Cầu và Cầu Rồng"),
                 note(answer="Chùa Cầu và Cầu Rồng có điểm chung."),
                 note(question="Chùa Cầu và chùa Linh Ứng có điểm chung nào?")):
        assert review.reviewed_subject(card) is None
        assert not review.lookup([card], place=card["entity"], topic="topic:40", subject="Chùa Cầu")


def test_admin_child_and_observation_are_facets_not_new_owner_ids(note):
    locality = note("Thành phố Hồ Chí Minh", "topic:17",
                    question="Cần Giờ có nghề nào?", answer="Ví dụ về cộng đồng Cần Giờ.")
    observation = note("Đà Nẵng",
                       question="Khi tham quan Cầu Rồng ở Đà Nẵng, du khách có thể quan sát điều gì?",
                       answer="Cầu Rồng ở Đà Nẵng có chi tiết minh họa.")
    for card, subject in [(locality, "Cần Giờ"), (observation, "Cầu Rồng")]:
        assert review.reviewed_subject(card) == subject
        assert review.lookup([card], place=card["entity"], topic=card["topic_id"], subject=subject) == [card]
    wrong_place = {**observation, "question": "Khi tham quan Cầu Rồng ở Huế, du khách có thể quan sát điều gì?"}
    assert review.reviewed_subject(wrong_place) is None
    assert review.reviewed_subject(note("Huế",
                                        question="Khi tham quan Điểm Thử Mẫu ở Huế, du khách có thể quan sát điều gì?",
                                        answer="Ở Huế có Điểm Thử Mẫu.")) is None
    assert review.reviewed_subject(note("Tỉnh Quảng Ngãi", "topic:19", question="Lý Sơn ở Quảng Ngãi có gì?",
                                        answer="Ví dụ ở Lý Sơn và Quảng Ngãi.")) is None


def test_subject_filter_cannot_disclose_notes_outside_stopped_qa(note, monkeypatch):
    card = note()
    monkeypatch.setenv("VERCEL_ENV", "preview")
    with pytest.raises(review.ReviewUnavailable):
        review.reviewed_subject(card)
    with pytest.raises(review.ReviewUnavailable):
        review.lookup([card], place="Hội An", topic="topic:40", subject="Chùa Cầu", slot="sample:one")
