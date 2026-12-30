import pytest

from answer_focus import FOOD_ALLERGY_GAP
from chat_context import contextualize
from knowledge_cognition import plan_query
from knowledge_recognition import recognize
from selfqa_feedback_loop import offline
from test_reviewed_answer_scopes import answer_frozen, claim

FOOD = "topic:26"
ORIGIN = "topic:26/origin"
SERVING = "topic:26/serving"
HUE = "dst:hue", "Huế"
HANOI = "dst:ha-noi", "Hà Nội"


def evidence(place, facet, text):
    entity_id, name = place
    return claim(f"food-qa:{entity_id}:{facet}", entity_id, name, facet,
                 "DESTINATION" if facet == "overview" else "FOOD", text,
                 "https://source.invalid/" + facet.replace(":", "-"))


@pytest.mark.parametrize("place", [HUE, HANOI])
@pytest.mark.parametrize("facets", [(), ("overview",), (ORIGIN, SERVING), ("overview", ORIGIN, SERVING), (FOOD,)])
def test_local_menu_needs_its_own_facet(answer_frozen, place, facets):
    eid, name = place
    question = f"Ở {name} có món nào nên thử vào buổi tối?"
    rows = [evidence(place, facet, {
        "overview":"Hồ sơ tổng quan mô phỏng chỉ miêu tả một phố đi bộ.",
        ORIGIN:"Hồ sơ món Mẫu Lam ghi một mốc của công thức.",
        SERVING:"Món Mẫu Lam bày trong bát mô phỏng.",
        FOOD:f"Món Mẫu Lam được ghi nhận là món ăn của {name} theo nguồn mô phỏng.",
    }[facet]) for facet in facets]
    with offline():
        result = answer_frozen(question, rows)
    assert result["intent"] == "FOOD"
    assert result["data_status"] == ("VERIFIED" if FOOD in facets else "UNKNOWN")
    assert "phố đi bộ" not in result["answer"]
    if FOOD in facets:
        proof, = result["knowledge_evidence"]
        assert (proof["entity_id"], proof["claim_key"]) == (eid, FOOD)
        assert proof["source_urls"] == rows[0]["sources"]
        assert proof["claim_revisions"] == [{"knowledge_id":rows[0]["knowledge_id"],"revision":2}]
    else:
        assert not result["knowledge_evidence"] and "chưa" in result["answer"].casefold()


def test_overview_remains_available_and_cuisine_exclusion_keeps_it_out(answer_frozen):
    overview = evidence(HUE, "overview", "Tổng quan mô phỏng có một đường đi bộ.")
    food = evidence(HUE, FOOD, "Món Mẫu Cam.")
    with offline():
        overview_result = answer_frozen("Tổng quan về Huế, chưa cần phần giới thiệu khác.", [overview])
        excluded_result = answer_frozen("Tổng quan về Huế, không cần món ăn.", [overview, food])
    assert "đường đi bộ" in overview_result["answer"]
    assert "đường đi bộ" in excluded_result["answer"]
    assert {e["claim_key"] for e in excluded_result["knowledge_evidence"]} == {"overview"}
    assert "Mẫu Cam" not in excluded_result["answer"]
    assert excluded_result["intent"] != "FOOD"


def test_food_followup_switches_to_explicit_new_place(answer_frozen):
    question = "Còn ở Hà Nội thì nên ăn món gì?"
    effective, _, clarification = contextualize(question, {"subjects":["Huế"], "intent":"FOOD"},
                                                 explicit_subject=True, explicit_places=("Hà Nội",))
    assert not clarification and "Huế" not in effective
    lost = evidence(HUE, FOOD, "Món Mẫu Lam ở Huế.")
    target = evidence(HANOI, FOOD, "Món Mẫu Tím ở Hà Nội.")
    with offline():
        result = answer_frozen(effective, [lost, target])
    assert result["data_status"] == "VERIFIED"
    assert "Mẫu Tím" in result["answer"] and "Mẫu Lam" not in result["answer"]
    assert [record["entity_id"] for record in result["knowledge_evidence"]] == [HANOI[0]]


def test_mixed_request_keeps_history_and_food_separate(answer_frozen):
    q = "Lịch sử tại Huế và ở Hà Nội thì nên ăn món gì?"
    history = evidence(HUE, "topic:09", "Lịch sử mô phỏng có mốc khảo sát riêng.")
    food = evidence(HANOI, FOOD, "Món Mẫu Tím là món ăn địa phương trong hồ sơ mô phỏng.")
    wrong = evidence(HUE, FOOD, "Món Mẫu Lam.")
    with offline():
        result = answer_frozen(q, [history, food, wrong])
    assert {(e["entity_id"],e["claim_key"]) for e in result["knowledge_evidence"]} == {
        (HUE[0], "topic:09"), (HANOI[0], FOOD)}
    assert "Mẫu Lam" not in result["answer"]


@pytest.mark.parametrize("question", [
    "Ở Huế ăn món gì nếu tôi dị ứng tôm?",
    "Ở Huế ăn món gì, không cần cách nấu, tôi dị ứng đậu.",
])
def test_approved_culinary_fact_cannot_confirm_allergen_safety(answer_frozen, question):
    row = evidence(HUE, FOOD, "Món Mẫu Lam là món ăn trong hồ sơ của Huế.")
    with offline():
        result = answer_frozen(question, [row])
    assert result["data_status"] == "PARTIAL"
    assert FOOD_ALLERGY_GAP in result["answer_scope_gaps"]
    assert "dụng cụ dùng chung" in result["answer"]
    assert result["cognition"]["complete"] is False
    assert len(result["knowledge_evidence"]) == 1


@pytest.mark.parametrize("case", ["serving", "same_name", "other_place", "no_source", "revoked"])
def test_unapproved_child_scope_never_promotes_local_menu(answer_frozen, case):
    locality = HANOI if case == "other_place" else HUE
    row = evidence(locality, SERVING if case == "serving" else ORIGIN, "Món Mẫu Lam dùng đĩa riêng.")
    if case == "same_name":
        row.update(entity_id="food:mau-lam", entity="Món Mẫu Lam")
    if case == "no_source":
        row.update(sources=[])
    if case == "revoked":
        row.update(status="REVOKED")
    with offline():
        result = answer_frozen("Ở Huế ăn món gì khi đi thăm phố cổ?", [row])
    assert result["data_status"] == "UNKNOWN" and not result["knowledge_evidence"]


def test_stale_scope_cannot_supply_exact_food_evidence(answer_frozen, monkeypatch):
    import knowledge_cognition

    stale = evidence(HUE, FOOD, "Món Mẫu Lam có trong tổng hợp ẩm thực cũ.")
    current = {**stale, "revision":3, "topic_id":ORIGIN}
    monkeypatch.setenv("HDVIA_TASK_CHECKPOINT_BACKEND", "postgres")
    monkeypatch.setattr(knowledge_cognition, "_typed_index",
                        lambda: ({HUE[0]}, {(HUE[0], FOOD): (stale,)}))
    with offline():
        result = answer_frozen("Ở Huế ăn món gì khi đi thăm phố cổ?", [current])
    assert result["data_status"] == "UNKNOWN" and not result["knowledge_evidence"]


def test_explicit_serving_adds_its_own_facet_to_an_open_menu_request():
    question = "Chọn giúp tôi một món ở Huế và nói cách thưởng thức."
    plan = plan_query(question, recognize(question), "FOOD")
    assert {job["facet"] for job in plan["jobs"]} == {FOOD, SERVING}
    assert all(job["entity"]["entity_id"] == HUE[0] for job in plan["jobs"])
