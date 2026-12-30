"""Scoped retrieval must preserve all ranking/evidence semantics while narrowing work."""
import unittest
from unittest.mock import patch

import knowledge_layer as k


def row(i, **changes):
    return {"id": str(i), "title": "Văn hóa du lịch", "content": "Văn hóa du lịch",
            "destination": "Địa danh chung", "category": "CULTURE",
            "status": "REFERENCE", **changes}


class ScopedIndexPerformanceTest(unittest.TestCase):
    def setUp(self):
        self.rows = [(row(i, entity_id=f"rec:{i}"), {"văn", "hóa", "du", "lịch"})
                     for i in range(4096)]
        self.rows.extend((item, {"văn", "hóa"}) for item in (
            row("verified", entity_id="rec:target", status="VERIFIED"),
            row("same-name-wrong-id", destination="Mẫu", entity_id="rec:other"),
            row("legacy-alias", destination="Khác", place="Mẫu"),
            row("legacy-title", destination="", title="Mẫu"),
            row("legacy-duplicate", destination="Mẫu", place="Mẫu"),
            row("invalid-id", destination="Mẫu", entity_id=["invalid"]),
        ))
        self.rows.append((row("no-overlap", entity_id="rec:target"), {"kiến"}))
        self.index = k._KnowledgeIndex(self.rows)
        self.scope = (("mẫu",), ("rec:target",))
        self.query = {"văn", "hóa"}

    def test_common_tokens_do_not_scan_unrelated_rows(self):
        candidates = list(self.index.candidate_rows(self.query, scope=self.scope))
        expected = [(item, tokens) for item, tokens in self.rows
                    if k._matches_retrieval_scope(item, self.scope) and self.query & tokens]
        self.assertEqual(candidates, expected)
        self.assertEqual([item["id"] for item, _ in candidates],
                         ["verified", "legacy-alias", "legacy-title", "legacy-duplicate"])
        self.assertLess(len(candidates), len(self.rows) // 100)

    def test_empty_and_broad_scope_preserve_reference_semantics(self):
        for scope in ((("không tồn tại",), ()),
                      (("địa danh chung",), tuple(f"rec:{i}" for i in range(4096)))):
            with self.subTest(scope_size=len(scope[1])):
                actual = [item for item, t in self.index.candidate_rows(self.query, scope=scope)
                          if k._matches_retrieval_scope(item, scope) and self.query & t]
                expected = [item for item, t in self.rows
                            if k._matches_retrieval_scope(item, scope) and self.query & t]
                self.assertEqual(actual, expected)

    def test_ranking_and_status_identical_with_and_without_scope_postings(self):
        try:
            with patch.object(k, "_knowledge_index", return_value=self.index):
                for limit in (0, 1, 10, -1):
                    k._search_knowledge_cached.cache_clear()
                    optimized = k._search_knowledge_cached("văn hóa", limit, "CULTURE",
                                                           ("fixture",), self.scope)
                    saved = self.index.scope_postings
                    try:
                        self.index.scope_postings = None
                        k._search_knowledge_cached.cache_clear()
                        fallback = k._search_knowledge_cached("văn hóa", limit, "CULTURE",
                                                              ("fixture",), self.scope)
                    finally:
                        self.index.scope_postings = saved
                    self.assertEqual(optimized, fallback)
                    self.assertTrue(all(x["status"] != "VERIFIED" for x in optimized
                                        if x["id"].startswith("legacy-")))
        finally:
            k._search_knowledge_cached.cache_clear()

    def test_small_index_uses_existing_scan(self):
        index = k._KnowledgeIndex(self.rows[-7:])
        self.assertIsNone(index.scope_postings)
        actual = [item for item, t in index.candidate_rows(self.query, scope=self.scope)
                  if k._matches_retrieval_scope(item, self.scope) and self.query & t]
        expected = [item for item, t in self.rows[-7:]
                    if k._matches_retrieval_scope(item, self.scope) and self.query & t]
        self.assertEqual(actual, expected)

    def test_capacity_limit_discards_partial_scope_index(self):
        # A partial index must never hide a late entity after the key cap.
        rows = ((row(i, entity_id=f"rec:{i}"), {"văn"}) for i in range(50_001))
        index = k._KnowledgeIndex(rows)
        self.assertIsNone(index.scope_postings)
        scope = ((), ("rec:50000",))
        hits = [item["id"] for item, tokens in index.candidate_rows({"văn"}, scope=scope)
                if k._matches_retrieval_scope(item, scope) and {"văn"} & tokens]
        self.assertEqual(hits, ["50000"])


if __name__ == "__main__":
    unittest.main()
