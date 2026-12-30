"""Synthetic regression tests for bounded evidence graph traversal."""
import unittest
from unittest.mock import patch
from knowledge_synthesis import reviewed_pair_links, reviewed_two_hop_paths, scoped_excerpt_text
from knowledge_cognition import _synthesize_pair
from test_phase2_narration import claim, subject


def edge(a, b, key, *, year=1900, **changes):
    value = "Liên hệ trong tư liệu mẫu " + key
    return claim(subject(a, a), key, "topic:12", value, event_year=year,
                 relation_links=[{"target_entity_id": "qa:" + b,
                                  "relation_type": "HISTORICAL_ASSOCIATION",
                                  "excerpt": value,
                                  "review_status": "ANNOTATED_EXISTING_REVIEWED_CLAIM"}],
                 **changes)


class CountingRows(list):
    scans = 0
    def __iter__(self):
        self.scans += 1
        return super().__iter__()


class ReviewedGraphUpgrade(unittest.TestCase):
    def test_valid_paths_only_and_one_scan(self):
        rows = CountingRows([edge(a, f"m{i}", f"{a}{i}") for i in range(32) for a in ("a", "b")])
        paths = reviewed_two_hop_paths(rows, "qa:a", "qa:b", "1900")
        self.assertEqual(32, len(paths))
        self.assertEqual(1, rows.scans)
        for path in paths:
            self.assertEqual("SAME_REVIEWED_EVENT_YEAR_ONLY", path["temporal_state"])
            self.assertFalse(path["publication_authorized"])
            self.assertFalse(path["direct_relation_verified"])
            self.assertFalse(path["causal_relation_verified"])
            self.assertFalse(path["source_independence_verified"])
            self.assertEqual(2, len(path["claim_ids"]))

    def test_wrong_year_and_bad_excerpt_do_not_starve_valid_path(self):
        rows = [edge("a", f"x{i}", f"wrong{i}", year=1901) for i in range(130)]
        for i in range(130):
            wrong = edge("a", f"y{i}", f"bad{i}")
            wrong["relation_links"][0]["excerpt"] = "not in source"
            rows.append(wrong)
        rows.extend([edge("a", "m", "valid_a"), edge("m", "b", "valid_b")])
        for ordered in (rows, list(reversed(rows))):
            paths = reviewed_two_hop_paths(ordered, "qa:a", "qa:b", "1900")
            self.assertEqual(["qa:m"], [p["intermediate_entity_id"] for p in paths])

    def test_conflict_and_shared_record_fail_closed(self):
        a,b = edge("a", "m", "aa"), edge("b", "m", "bb")
        self.assertEqual([], reviewed_two_hop_paths([a,b,edge("a","m","conflict")], "qa:a", "qa:b"))
        self.assertEqual([], reviewed_two_hop_paths([a,dict(b,knowledge_id=a["knowledge_id"])], "qa:a", "qa:b"))
        self.assertEqual([], reviewed_two_hop_paths([a,dict(b,publication_authorized=False)], "qa:a", "qa:b"))

    def test_time_scope_is_preserved_and_conflicts_not_merged(self):
        a = edge("a","m","aa",time_scope="mẫu 1900")
        links, conflicts = reviewed_pair_links([a], "qa:a","qa:m")
        self.assertEqual(0, conflicts)
        self.assertIn("mẫu 1900", scoped_excerpt_text(links[0]))
        b = dict(a,knowledge_id="qa:another",time_scope="mẫu khác")
        self.assertEqual(([],1), reviewed_pair_links([a,b],"qa:a","qa:m"))

    def test_valid_fanout_bound_still_enforced(self):
        rows = [edge("a", f"m{i}", f"a{i}") for i in range(129)]
        rows.append(edge("b","m0","b0"))
        self.assertEqual([], reviewed_two_hop_paths(rows,"qa:a","qa:b"))

    def test_indirect_output_never_claims_direct_answer(self):
        a,b = subject("a","Mẫu A"),subject("b","Mẫu B")
        rows = [edge("a","m","aa"),edge("b","m","bb")]
        index = {(r["entity_id"],r["topic_id"]):[r] for r in rows}
        with patch("knowledge_cognition._confirm_selected_rows",return_value=True):
            result = _synthesize_pair({"pair_subjects":[a,b],"year":"1900"},index)
        self.assertEqual("UNKNOWN",result["data_status"])
        self.assertEqual([],result["knowledge_evidence"])
        self.assertEqual(1,result["cognition"]["synthesis"]["indirect_evidence_review_count"])
        self.assertFalse(result["cognition"]["synthesis"]["indirect_evidence_publication_authorized"])
