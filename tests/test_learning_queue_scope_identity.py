"""Targeted offline regression for stable queue identity."""
from continuous_learning_worker import _task_key

BASE = {"task_type": "KNOWLEDGE_GAP", "entity_id": "poi:1", "entity": "A",
        "domain": "HISTORY", "question": "Q?", "publication_policy": "REVIEW_REQUIRED"}


def test_legacy_key_stable():
    import hashlib, json
    identity = ["poi:1", "Q?", "HISTORY", "", "", False,
                "REVIEW_REQUIRED", "", "REVIEW_REQUIRED", ""]
    assert _task_key(BASE) == "gap:" + hashlib.sha256(json.dumps(identity, ensure_ascii=False).encode("utf8")).hexdigest()[:24]


def test_repeat_same_scope():
    a = dict(BASE, topic_id="topic:09", question_id="q:1", related_entity_id="poi:2")
    assert _task_key(a) == _task_key(dict(a, score=.9, updated_at="later"))


def test_different_topic():
    assert _task_key(dict(BASE, topic_id="topic:09")) != _task_key(dict(BASE, topic_id="topic:12"))


def test_different_related_entity():
    assert _task_key(dict(BASE, related_entity_id="poi:2")) != _task_key(dict(BASE, related_entity_id="poi:3"))


def test_different_question_id_without_parent():
    assert _task_key(dict(BASE, question_id="q:1")) != _task_key(dict(BASE, question_id="q:2"))


def test_scope_does_not_collide_with_legacy():
    assert _task_key(BASE) != _task_key(dict(BASE, topic_id="topic:09"))


def test_parent_identity_preserved():
    assert _task_key(dict(BASE, parent_task_id="r:1", question_id="q:1")) != _task_key(dict(BASE, parent_task_id="r:2", question_id="q:1"))


def test_same_parent_different_topic():
    a = dict(BASE, parent_task_id="r:1", question_id="q:1")
    assert _task_key(dict(a, topic_id="topic:09")) != _task_key(dict(a, topic_id="topic:12"))


def test_different_review_state():
    assert _task_key(BASE) != _task_key(dict(BASE, publication_policy="", curator_approved_for_publication=True))


def test_different_entity_and_domain():
    assert _task_key(BASE) != _task_key(dict(BASE, entity_id="poi:2"))
    assert _task_key(BASE) != _task_key(dict(BASE, domain="CULTURE"))


def test_refresh_unchanged():
    assert _task_key({"task_type":"KNOWLEDGE_REFRESH", "knowledge_key":"smart:A"}) == "refresh:smart:A"


def test_existing_queue_rekey_and_replay():
    a = dict(BASE, topic_id="topic:09", question_id="q:1", task_key="gap:old")
    b = dict(BASE, topic_id="topic:12", question_id="q:2", task_key="gap:old")
    items = {_task_key(item): dict(item, task_key=_task_key(item)) for item in [a,b,a]}
    assert len(items) == 2
    assert all(key == _task_key(item) for key,item in items.items())


def test_national_refresh_keys_distinguish_scope_and_topic():
    a = {"task_type":"KNOWLEDGE_REFRESH","knowledge_key":"fixture:shared",
         "national_scope_id":"national:a","entity_id":"adm:48","topic_id":"topic:09"}
    assert _task_key(a) != _task_key(dict(a, national_scope_id="national:b"))
    assert _task_key(a) != _task_key(dict(a, topic_id="topic:12"))
    assert _task_key(a) != _task_key({"task_type":"KNOWLEDGE_REFRESH","knowledge_key":"fixture:shared"})
    assert _task_key(a) == _task_key(dict(a, review_only=True, execution_authorized=False))
