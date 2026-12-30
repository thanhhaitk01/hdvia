import pytest

from knowledge_cognition import plan_query
from knowledge_recognition import recognize
from selfqa_feedback_loop import offline
from test_reviewed_answer_scopes import answer_frozen, claim


LOCALITIES = [
    (6, "Đà Nẵng", "dst:da-nang"),
    (82, "Huế", "dst:hue"),
    (120, "Hà Nội", "dst:ha-noi"),
    (232, "Thành phố Hồ Chí Minh", "adm:79"),
    (269, "Quảng Ngãi", "rec:447e8be38c9a259a1644"),
]
RELATION_TOPICS = {
    "topic:36": ("TOURISM", "Điểm mẫu B nằm trong địa phương được hỏi."),
    "topic:15": ("PEOPLE", "Nhân vật mẫu C từng sống tại địa phương được hỏi."),
    "topic:12": ("HISTORICAL_EVENTS", "Sự kiện mẫu D diễn ra tại địa phương được hỏi."),
    "topic:16": ("HERITAGE", "Di tích mẫu E thuộc địa phương được hỏi."),
}
RELATION_PARAPHRASES = {
    "R0": "{name} liên hệ với những địa điểm, nhân vật, sự kiện và di sản nào?",
    "R1": "{name} gắn với những địa điểm, nhân vật, sự kiện và di sản nào?",
    "R2": "Những địa điểm, nhân vật, sự kiện và di sản nào gắn với {name}?",
    "R3": "Kể tên địa điểm, nhân vật, sự kiện và di sản liên quan tới {name}.",
    "R4": "{name} có liên hệ với địa điểm, nhân vật, sự kiện và di sản gì?",
    "R5": "{name} liên hệ với những địa điểm, nhân vật, sự kiện và di sản nào? Không cần di sản.",
    "R6": "{name} liên hệ với những địa điểm, nhân vật, sự kiện và di sản nào? Chỉ cần nhân vật.",
    "R7": "{name} liên hệ với những địa điểm, nhân vật, sự kiện và di sản nào? Bỏ qua nhân vật nhưng vẫn cần di sản.",
    "R8": "Địa điểm, nhân vật, sự kiện và di sản liên quan đến {name} là gì?",
}
RESTRICTED_TOPICS = {
    "R5": ("topic:36", "topic:15", "topic:12"),
    "R6": ("topic:15",),
    "R7": ("topic:36", "topic:12", "topic:16"),
}


def question_for(name):
    return f"{name} liên hệ với những địa điểm, nhân vật, sự kiện và di sản nào?"


def local_record(name, entity, topic):
    domain, value = RELATION_TOPICS.get(topic, ("OVERVIEW", "Mô tả tổng quan thử nghiệm."))
    suffix = topic.replace(":", "-")
    return claim(f"synthetic:{entity}:{suffix}", entity, name, topic, domain, value,
                 f"https://example.invalid/relationships/{entity}/{suffix}")


def assert_supported(result, records):
    by_topic = {row["claim_key"]: row for row in result["knowledge_evidence"]}
    assert set(by_topic) == {row["topic_id"] for row in records}
    for record in records:
        evidence = by_topic[record["topic_id"]]
        assert evidence["entity_id"] == record["entity_id"]
        assert evidence["claim_ids"] == [record["knowledge_id"]]
        assert evidence["claim_revisions"] == [{"knowledge_id": record["knowledge_id"], "revision": 2}]
        assert evidence["source_urls"] == record["sources"]
        assert evidence["fact"] == record["value"]
        assert evidence["fact"] in result["answer"]


@pytest.fixture(autouse=True)
def stopped(monkeypatch):
    monkeypatch.setenv("HDVIA_AUTOMATION_STOP", "1")
    monkeypatch.setenv("HDVIA_TASK_CHECKPOINT_BACKEND", "postgres")
    with offline():
        yield


@pytest.mark.parametrize("case,name,entity", LOCALITIES, ids=[str(row[0]) for row in LOCALITIES])
@pytest.mark.parametrize("overview", [True, False], ids=["with-overview", "without-overview"])
def test_local_relationships_keep_supported_topics_and_report_other_gaps(answer_frozen, case, name, entity, overview):
    question = question_for(name)
    wanted = tuple(RELATION_TOPICS)
    support = local_record(name, entity, wanted[case % len(wanted)])
    rows = [support]
    if overview:
        rows.append(local_record(name, entity, "overview"))
    plan = plan_query(question, recognize(question), "RELATIONSHIPS", typed_view=(set(), {}))
    assert [(row["entity"]["entity_id"], row["facet"]) for row in plan["jobs"]] == [
        (entity, facet) for facet in wanted
    ]
    result = answer_frozen(question, rows)
    assert result["data_status"] == "PARTIAL"
    assert_supported(result, [support])
    coverage = {row["topic_id"]: row for row in result["cognition"]["coverage"]}
    assert tuple(coverage) == wanted
    missing = [entry for entry in coverage.values() if entry["topic_id"] != support["topic_id"]]
    assert all(entry["status"] == "MISSING" for entry in missing)
    assert result["answer_scope_gaps"] == [entry["label"].lower() for entry in missing]
    assert "Mô tả tổng quan thử nghiệm" not in result["answer"]


def test_local_relationships_report_all_gaps_when_only_overview_is_relevant(answer_frozen):
    _, name, entity = LOCALITIES[1]
    overview = local_record(name, entity, "overview")
    other = local_record("Đà Nẵng", "dst:da-nang", "topic:12")
    revoked = {**local_record(name, entity, "topic:16"), "status": "REVOKED"}
    unsourced = {**local_record(name, entity, "topic:15"), "sources": [], "provenance": []}
    result = answer_frozen(question_for(name), [overview, other, revoked, unsourced])
    assert result["data_status"] == "UNKNOWN"
    assert not result["knowledge_evidence"]
    assert len(result["answer_scope_gaps"]) == 4
    assert all(entry["entity_id"] == entity and entry["status"] == "MISSING"
               for entry in result["cognition"]["coverage"])
    assert overview["value"] in answer_frozen(f"Giới thiệu chung về {name}", [overview])["answer"]


def test_local_relationships_can_verify_each_requested_category(answer_frozen):
    _, name, entity = LOCALITIES[0]
    rows = [local_record(name, entity, topic) for topic in RELATION_TOPICS]
    result = answer_frozen(question_for(name), [*rows, local_record(name, entity, "overview")])
    assert result["data_status"] == "VERIFIED"
    assert "answer_scope_gaps" not in result
    assert_supported(result, rows)


@pytest.mark.parametrize("query,topics", [
    ("Những nhân vật và di sản nào có mối liên hệ với Huế?", ["topic:15", "topic:16"]),
    ("Kể tên các sự kiện có liên quan tới Huế, bỏ qua di sản.", ["topic:12"]),
    ("Hue lien quan den nhung dia danh va danh nhan nao?", ["topic:36", "topic:15"]),
])
def test_local_relationships_support_natural_category_requests(answer_frozen, query, topics):
    _, name, entity = LOCALITIES[1]
    records = [local_record(name, entity, topic) for topic in RELATION_TOPICS]
    result = answer_frozen(query, records)
    assert result["data_status"] == "VERIFIED"
    assert result["cognition"]["topics"] == topics
    assert_supported(result, [row for row in records if row["topic_id"] in topics])


def test_local_relationships_keep_available_category_when_another_conflicts(answer_frozen):
    _, name, entity = LOCALITIES[1]
    place = local_record(name, entity, "topic:36")
    event = local_record(name, entity, "topic:12")
    disagreement = {**event, "knowledge_id": "synthetic:event-disagreement", "value": "Mệnh đề mâu thuẫn."}
    result = answer_frozen(question_for(name), [place, event, disagreement])
    assert result["data_status"] == "PARTIAL"
    assert_supported(result, [place])
    covered = {row["topic_id"]: row for row in result["cognition"]["coverage"]}
    assert covered["topic:12"]["status"] == "CONFLICT"
    assert "sự kiện liên quan" in result["answer_scope_gaps"]


def test_local_relationships_respect_disabled_published_cognition(answer_frozen, monkeypatch):
    import conversation_engine
    import knowledge_cognition

    _, name, entity = LOCALITIES[1]
    monkeypatch.setattr(conversation_engine, "_published_cognition_enabled", lambda: False)

    def unavailable():
        pytest.fail("Disabled published cognition must not read the typed index")

    monkeypatch.setattr(knowledge_cognition, "_typed_index", unavailable)
    records = [local_record(name, entity, topic) for topic in ("overview", *RELATION_TOPICS)]
    result = answer_frozen(question_for(name), records)
    assert result["data_status"] == "UNKNOWN"
    assert not result["knowledge_evidence"]
    assert len(result["answer_scope_gaps"]) == 4


@pytest.mark.parametrize("case,name,entity", LOCALITIES, ids=[str(row[0]) for row in LOCALITIES])
@pytest.mark.parametrize("group", RELATION_PARAPHRASES)
@pytest.mark.parametrize("inventory", ["overview", "one", "full"])
def test_local_relationships_parse_paraphrases_and_topic_controls(answer_frozen, case, name, entity, group, inventory):
    question = RELATION_PARAPHRASES[group].format(name=name)
    requested = RESTRICTED_TOPICS.get(group, tuple(RELATION_TOPICS))
    overview = local_record(name, entity, "overview")
    available = {"overview": (), "one": ("topic:36",), "full": tuple(RELATION_TOPICS)}[inventory]
    rows = [local_record(name, entity, facet) for facet in available]
    result = answer_frozen(question, [overview, *rows])
    evidence = [row for row in rows if row["topic_id"] in requested]
    expected_status = "VERIFIED" if len(evidence) == len(requested) else "PARTIAL" if evidence else "UNKNOWN"
    assert result["data_status"] == expected_status
    assert result["cognition"]["topics"] == list(requested)
    assert result["cognition"]["excluded_topics"] == [facet for facet in RELATION_TOPICS if facet not in requested]
    coverage = result["cognition"]["coverage"]
    assert [(row["entity_id"], row["topic_id"]) for row in coverage] == [(entity, facet) for facet in requested]
    assert result.get("answer_scope_gaps", []) == [row["label"].lower() for row in coverage
                                                 if row["topic_id"] not in available]
    assert_supported(result, evidence)
    assert overview["value"] not in result["answer"]


@pytest.mark.parametrize("query,topics", [
    ("Chỉ hỏi những danh nhân nào gắn với Huế.", ("topic:15",)),
    ("Huế có liên hệ với địa danh, danh nhân và di tích gì? Bỏ qua danh nhân nhưng di tích vẫn cần.",
     ("topic:36", "topic:16")),
    ("Huế liên hệ với những danh nhân và di tích nào? Không chỉ cần danh nhân mà còn cần di tích.",
     ("topic:15", "topic:16")),
    ("Các địa điểm và sự kiện nào gắn với Huế? Chỉ cần sự kiện.", ("topic:12",)),
    ("Huế gắn liền với những sự kiện nào?", ("topic:12",)),
    ("Những địa danh, danh nhân và di tích nào gắn bó với Huế? Đừng kể danh nhân.", ("topic:36", "topic:16")),
    ("Kể các địa danh, danh nhân và di tích liên quan mật thiết đến Huế. Không kể địa danh, chỉ lấy danh nhân.",
     ("topic:15",)),
    ("Danh nhân nào có quan hệ với Huế? Không lấy thông tin di sản.", ("topic:15",)),
    ("Huế gắn với những địa danh, danh nhân và di tích nào? Bỏ qua danh nhân, vẫn giữ di tích.",
     ("topic:36", "topic:16")),
    ("Huế có liên hệ với những địa danh, danh nhân và di tích nào? Không cần địa danh, chỉ nói về di tích và đừng đề cập danh nhân.",
     ("topic:16",)),
])
def test_local_relationships_keep_affirmative_clauses(answer_frozen, query, topics):
    _, name, entity = LOCALITIES[1]
    rows = [local_record(name, entity, facet) for facet in RELATION_TOPICS]
    result = answer_frozen(query, rows)
    assert result["cognition"]["topics"] == list(topics)
    assert result["data_status"] == "VERIFIED"
    assert_supported(result, [row for row in rows if row["topic_id"] in topics])


@pytest.mark.parametrize("query,primary", [
    ("Những lễ hội nào gắn với Huế?", "FESTIVAL"),
    ("Sự kiện lễ hội nào gắn với Huế?", "FESTIVAL"),
    ("Có những địa điểm và sự kiện nào gần với Huế?", "FESTIVAL"),
    ("Huế gắn với những sự kiện nào?", "CURRENT_EVENTS"),
    ("Huế liên hệ với Đà Nẵng như thế nào?", "RELATIONSHIPS"),
])
def test_local_relationship_paraphrases_do_not_replace_other_routes(query, primary):
    from knowledge_cognition import local_relationship_plan

    assert local_relationship_plan(query, recognize(query), primary) is None


def test_local_relationship_festival_paraphrase_respects_no_read(answer_frozen, monkeypatch):
    import conversation_engine
    import knowledge_cognition

    _, name, entity = LOCALITIES[1]
    monkeypatch.setattr(conversation_engine, "_published_cognition_enabled", lambda: False)
    monkeypatch.setattr(knowledge_cognition, "_typed_index", lambda: pytest.fail("Typed index must stay unread"))
    records = [local_record(name, entity, facet) for facet in ("overview", *RELATION_TOPICS)]
    result = answer_frozen(RELATION_PARAPHRASES["R2"].format(name=name), records)
    assert result["data_status"] == "UNKNOWN"
    assert not result["knowledge_evidence"]
    assert len(result["answer_scope_gaps"]) == 4
