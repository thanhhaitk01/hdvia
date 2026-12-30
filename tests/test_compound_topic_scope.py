"""Preserve the requested topics rather than dropping one part of a list."""
import os
import unicodedata
import unittest
from unittest.mock import patch

from knowledge_cognition import _facets, plan_query, _synthesize_facets
from knowledge_recognition import normalize, recognize

PLACES = ("Đà Nẵng", "Hội An", "Huế", "Hà Nội", "Hạ Long", "Đà Lạt",
          "Thành phố Hồ Chí Minh", "Quảng Ngãi")
RITUAL = "topic:20/ritual_practice"


def variants(q):
    return (q, normalize(q, fold=True), unicodedata.normalize("NFD", q))


def plan(q, primary):
    r = recognize(q)
    return plan_query(q, r, primary, typed_view=(set(), {}))


class CompoundScopeTests(unittest.TestCase):
    def assert_plan(self, q, primary, expected):
        p = plan(q, primary)
        self.assertIsNotNone(p, q)
        self.assertEqual({j["facet"] for j in p["jobs"]}, expected, q)
        self.assertEqual(len(p["jobs"]), len(expected), q)
        self.assertEqual(len({j["entity"]["entity_id"] for j in p["jobs"]}), 1)
        return p

    def test_religion_ritual_list_variants(self):
        for sentence in (
            "Tôn giáo, cơ sở thờ tự, nghi lễ ở Huế",
            "Tôn giáo, cơ sở thờ tự và các nghi lễ ở Huế",
            "Nghi lễ, tôn giáo và cơ sở thờ tự ở Huế",
            "Tôn giáo, nghi lễ và cơ sở thờ tự ở Huế",
            "Tôn giáo, cơ sở thờ tự cùng nghi lễ ở Huế",
        ):
            for q in variants(sentence):
                with self.subTest(q=q):
                    self.assertEqual(set(_facets(q)), {"topic:20", "topic:21", RITUAL})
                    self.assert_plan(q, "RELIGION", {"topic:20", "topic:21", RITUAL})

    def test_qualified_civil_ceremony_is_not_religious_practice(self):
        for sentence in (
            "Tôn giáo, cơ sở thờ tự và nghi lễ cưới hỏi ở Huế",
            "Tôn giáo, cơ sở thờ tự và nghi lễ chào cờ tại Huế",
            "Tôn giáo, cơ sở thờ tự và nghi lễ tốt nghiệp ở Huế",
            "Tôn giáo, cơ sở thờ tự và lễ hội ở Huế",
        ):
            for q in variants(sentence):
                self.assertNotIn(RITUAL, _facets(q), q)

    def test_geographic_identity_keeps_location(self):
        for place in PLACES:
            for sentence, expected in (
                (f"Vị trí chính xác, đơn vị hành chính và các tên gọi khác của {place} là gì?",
                 {"topic:01", "topic:14", "topic:10"}),
                (f"{place} nằm chính xác ở đâu và thuộc đơn vị hành chính nào?",
                 {"topic:01", "topic:14"}),
            ):
                for q in variants(sentence):
                    with self.subTest(q=q):
                        self.assertIn("topic:01", recognize(q)["topics"])
                        self.assert_plan(q, "GEOGRAPHY", expected)

    def test_person_or_event_keeps_two_requested_facets(self):
        for place in PLACES[1:]:
            for sentence in (f"Những nhân vật hoặc sự kiện lịch sử nào gắn với {place}?",
                             f"Những nhân vật và sự kiện lịch sử nào gắn với {place}?"):
                for q in variants(sentence):
                    with self.subTest(q=q):
                        self.assertIn("topic:15", recognize(q)["topics"])
                        self.assert_plan(q, "HISTORY", {"topic:12"} if "hoặc" in sentence else {"topic:12", "topic:15"})

    def test_no_unrelated_topic_inference(self):
        self.assertNotIn("topic:15", _facets("Nhân vật trong truyện dân gian Huế"))
        self.assertNotIn("topic:15", _facets("Sự kiện lịch sử Huế"))
        self.assertNotIn("topic:01", _facets("Vị trí công việc tại Huế"))
        self.assertNotIn("topic:01", _facets("Đơn vị hành chính của Huế"))

    def test_partial_synthesis_for_each_missing_religion_facet(self):
        p = self.assert_plan("Tôn giáo, cơ sở thờ tự cùng nghi lễ ở Huế", "RELIGION",
                             {"topic:20", "topic:21", RITUAL})
        topics = [j["facet"] for j in p["jobs"]]
        # Synthetic fixtures, never actual claims or evidence for Huế.
        rows = {("dst:hue", t): [{"knowledge_id": f"qa:{i}", "entity_id": "dst:hue",
                                  "topic_id": t, "value": f"Dữ kiện mô phỏng {i}.",
                                  "status": "VERIFIED", "sources": ["https://example.org/qa"],
                                  "provenance": [{"url": "https://example.org/qa",
                                                  "source": "QA synthetic", "locator": "fixture"}],
                                  "revision": 1}] for i, t in enumerate(topics)}
        with patch.dict(os.environ, {"HDVIA_TASK_CHECKPOINT_BACKEND": "file"}):
            for missing in topics:
                partial = _synthesize_facets(p, {k: v for k, v in rows.items() if k[1] != missing}, allow_catalog=False)
                self.assertEqual(partial["data_status"], "PARTIAL")
                self.assertEqual(partial["cognition"]["fulfilled"], 2)
                self.assertEqual({x["topic_id"] for x in partial["cognition"]["coverage"] if x["status"] == "MISSING"}, {missing})
            full = _synthesize_facets(p, rows, allow_catalog=False)
            self.assertEqual(full["data_status"], "VERIFIED")
