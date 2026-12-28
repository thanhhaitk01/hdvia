"""Explicit local religious requests preserve separate evidence requirements."""
import unicodedata
import unittest

from knowledge_cognition import _facets, plan_query
from knowledge_recognition import recognize

QUESTION = "Tư liệu đáng tin cậy ghi nhận tôn giáo, tín ngưỡng, cơ sở thờ tự và nghi lễ gắn với Huế như thế nào?"
REQUIRED = {"topic:20", "topic:21", "topic:20/ritual_practice"}


class ReligionScopeTest(unittest.TestCase):
    def test_explicit_three_part_local_request(self):
        for q in (QUESTION, unicodedata.normalize("NFD", QUESTION),
                  "tu lieu dang tin cay ghi nhan ton giao, tin nguong, co so tho tu va nghi le gan voi Hue nhu the nao?"):
            with self.subTest(q=q):
                r = recognize(q)
                self.assertTrue({"topic:20", "topic:21"} <= set(r["topics"]))
                self.assertEqual(set(_facets(q)), REQUIRED)
                p = plan_query(q, r, "GENERAL_QA", typed_view=(set(), {}))
                self.assertIsNotNone(p)
                self.assertEqual({(j["entity"]["entity_id"], j["facet"]) for j in p["jobs"]},
                                 {("dst:hue", f) for f in REQUIRED})

    def test_specific_religious_tradition(self):
        for q in ("Phật giáo ở Huế", "phat giao o Hue"):
            self.assertIn("topic:20", recognize(q)["topics"])
            self.assertIn("topic:20", _facets(q))

    def test_context_does_not_turn_other_rituals_into_religion(self):
        for q in ("Nghi lễ cưới hỏi Huế", "Nghi lễ lễ hội tại Huế",
                  "văn hóa và nghi lễ ở Huế"):
            self.assertNotIn("topic:20/ritual_practice", _facets(q))
        self.assertNotIn("topic:20/ritual_practice", _facets("Tôn giáo tại Huế"))

if __name__ == "__main__":
    unittest.main()
