"""Review-only signals on synthetic public excerpts, without network access."""
import json
import unicodedata
import unittest

from qa.source_overlap import compare_sources


def excerpt(label, count=60):
    return " ".join(f"{label}{i}" for i in range(count))


class SourceOverlapTests(unittest.TestCase):
    def test_preserve_positions_and_flag_distributed_reuse_without_a_long_match(self):
        common = "\n".join(excerpt(f"dòng{i}từ", 12) for i in range(4))
        result = compare_sources([common + "\n" + excerpt("A"), "", common + "\n" + excerpt("B")])
        pair, = result["pairs"]
        self.assertEqual(pair["pair"], [1, 3])
        self.assertEqual(pair["shared"], 36)
        self.assertFalse(pair["phrase_25"])
        self.assertTrue(pair["flag"])
        self.assertFalse(result["source_read_authorized"])
        with self.assertRaises(ValueError):
            compare_sources(["x" * 100_001] * 3)

    def test_short_reprint_inside_longer_text_only_flags_for_review(self):
        text = excerpt("suối")
        other = excerpt("chợ", 350) + " " + unicodedata.normalize("NFD", text.upper())
        result = compare_sources([text, other])
        pair, = result["pairs"]
        self.assertEqual(pair["pair"], [1, 2])
        self.assertTrue(pair["flag"])
        self.assertEqual(pair["containment"], 1)
        self.assertLess(pair["jaccard"], .2)
        self.assertTrue(pair["phrase_25"])
        self.assertNotIn("suối", json.dumps(result, ensure_ascii=False))
        self.assertEqual(result["status"], "HOLD_REVIEW")
        self.assertIs(result["publication_authorized"], False)

    def test_local_long_match_does_not_require_high_document_similarity(self):
        public = excerpt("chung", 25)
        pair, = compare_sources([excerpt("a", 230) + " " + public,
                                 excerpt("b", 230) + " " + public])["pairs"]
        self.assertTrue(pair["phrase_25"])
        self.assertLess(pair["containment"], .1)
        self.assertTrue(pair["flag"])

    def test_no_joining_fragments_or_folding_accents_or_granting_clearance(self):
        left = excerpt("đồi", 15) + "\n" + excerpt("sông", 15)
        right = left.replace("\n", " ")
        data = compare_sources([excerpt("a", 190) + "\n" + left,
                                excerpt("b", 190) + "\n" + right, excerpt("doi"), ""])
        self.assertEqual(data["insufficient_sources"], [4])
        self.assertEqual(len(data["pairs"]), 3)
        self.assertFalse(any(p["phrase_25"] or p["flag"] for p in data["pairs"]))
        self.assertEqual(data["pairs"][1]["shared"], 0)
        self.assertTrue(data["review_only"])
        self.assertFalse(data["release_authorized"])

    def test_missing_or_repeated_short_text_is_not_an_independent_source(self):
        data = compare_sources(["", "đoạn này quá ngắn " * 100, excerpt("núi")])
        self.assertEqual(data["insufficient_sources"], [1, 2])
        self.assertEqual(data["pairs"], [])
        for bad in ("url", [], ["a"], [None, ""], [""] * 9, ["a", "b" * 120001]):
            with self.assertRaises(ValueError):
                compare_sources(bad)
