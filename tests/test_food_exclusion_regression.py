from knowledge_recognition import recognize
from knowledge_cognition import plan_query


def test_food_exclusions_preserve_positive_facets():
    cases = (
        ("Bún bò Huế có nguồn gốc gì, không cần cách nấu", {"topic:26/origin"}),
        ("Bún bò Huế có đặc trưng gì, không cần cách nấu", {"topic:26/ingredients"}),
        ("Bún bò Huế có nguyên liệu gì, không cần nguồn gốc", {"topic:26/ingredients"}),
    )
    for query, expected in cases:
        plan = plan_query(query, recognize(query), "FOOD")
        assert set(plan["topics"]) == expected, query
        assert not set(plan["topics"]) & set(plan["excluded_topics"]), query
        assert {j["entity"]["entity_id"] for j in plan["jobs"]} == {"food:bun-bo-hue"}
