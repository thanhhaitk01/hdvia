"""Query decomposition must bind each requested facet to the right entity."""
import unittest
import unicodedata

from knowledge_cognition import _facets, _phrase, plan_query
from knowledge_recognition import recognize

HUE = "dst:hue"
HOI_AN = "dst:hoi-an"


def plan(question):
    recognition = recognize(question)
    if recognition["ambiguities"] or recognition["unresolved_specific"]:
        raise AssertionError("Fixture should resolve without ambiguity")
    return plan_query(question, recognition, "GENERAL_QA", typed_view=(set(), {}))


def pairs(result):
    return [(job["entity"]["entity_id"], job["facet"]) for job in result["jobs"]]


class VietnameseClauseRetrievalTest(unittest.TestCase):
    def test_equivalent_separate_requests_keep_subject_facet_binding(self):
        expected = [(HUE, "topic:09"), (HOI_AN, "topic:26")]
        for question in (
            "Lịch sử Huế và ẩm thực Hội An",
            "lich su Hue va am thuc Hoi An",
            "lich su Huế va am thuc Hội An",
            "lich su Hue; am thuc Hoi An",
            "lich su Hue\nam thuc Hoi An",
            unicodedata.normalize("NFD", "Lịch sử Huế và ẩm thực Hội An"),
            "LỊCH SỬ HUẾ VÀ ẨM THỰC HỘI AN",
        ):
            with self.subTest(question=question):
                actual = plan(question)
                self.assertEqual(actual["scope_mode"], "CLAUSE")
                self.assertEqual(pairs(actual), expected)
                self.assertEqual(actual["topics"], ["topic:09", "topic:26"])

    def test_explicit_shared_request_is_not_narrowed(self):
        for question in ("Lịch sử và ẩm thực Huế và Hội An",
                         "lich su va am thuc Hue va Hoi An"):
            with self.subTest(question=question):
                actual = plan(question)
                self.assertEqual(actual["scope_mode"], "SHARED")
                self.assertEqual(set(pairs(actual)), {
                    (HUE, "topic:09"), (HUE, "topic:26"),
                    (HOI_AN, "topic:09"), (HOI_AN, "topic:26")})

    def test_clause_boundary_does_not_disable_unaccented_facets(self):
        self.assertEqual(set(_facets("lich su;\nvan hoa")), {"topic:09", "topic:18"})
        self.assertNotIn("topic:09", _facets("lich; su"))
        self.assertFalse(_phrase("mà; văn hóa", "má"))
        self.assertTrue(_phrase("lich su; van hoa", "lịch sử"))

    def test_comparison_preserves_existing_scope(self):
        result = plan("so sanh lich su Hue va Hoi An")
        self.assertEqual(result["action"], "COMPARE")
        self.assertEqual(set(pairs(result)), {(HUE, "topic:09"), (HOI_AN, "topic:09")})


if __name__ == "__main__":
    unittest.main()
