"""Fictional site/event evidence: narrow, explicit and source-bound."""
from copy import deepcopy
import unittest
from collections import defaultdict
from unittest.mock import patch

from knowledge_recognition import recognize
from site_event_detail import site_detail_plan, supports_site_detail, unique_site_question


EXAMPLES = (
    ("Khu di tích Bến Mẫu ở Hội An gắn với trận đánh nào thời Lý?",
     "Khu di tích Bến Mẫu ở Hội An gắn với chiến thắng của nhà Lý tại Bến Mẫu năm 1101.",
     "topic:12", "HISTORY", "dst:hoi-an", "Hội An"),
    ("Dãy nhà giam chính tại di tích Nhà lao Huế có bao nhiêu phòng và phòng cuối được bố trí như thế nào?",
     "Dãy nhà giam chính tại Nhà lao Huế có ba phòng. Phòng cuối được chia thành hai xà lim.",
     "topic:27", "DESTINATION", "dst:hue", "Huế"),
    ("Ngày 01/02/1901, lễ chào cờ tại Đà Nẵng diễn ra lúc nào và ở đâu?",
     "Lúc 9 giờ 20 phút ngày 01/02/1901, lễ chào cờ diễn ra tại sân Mẫu Đà Nẵng.",
     "topic:12", "HISTORY", "dst:da-nang", "Đà Nẵng"),
)


def example_row(case):
    q, value, topic, domain, eid, name = case
    url = "https://example.invalid/reviewed-source"
    return {
        "knowledge_id": "mock:site-detail", "revision": 1, "status": "VERIFIED",
        "value": value, "domain": domain, "entity": name, "question": q,
        "entity_id": eid, "topic_id": topic, "scope": "Fictional test fixture",
        "sources": [url], "provenance": [
            {"url": url, "source": "Fictional archive", "locator": "Section A",
             "status": "VERIFIED", "revision": 1, "topic_id": topic, "entity_id": eid,
             "review_method": "PUBLISHER_PAGE_TEXT", "accessed_at": "2025-01-01"}],
        "origin_candidate_ids": [1], "publication_status": "APPROVED_FOR_PUBLICATION",
        "publication_authorized": True, "curator_approved_for_publication": True,
        "identity_resolution_status": "SAME_ENTITY_CONFIRMED",
        "rights_status": "ORIGINAL_FACT_SUMMARY_WITH_ATTRIBUTION",
    }


class SiteEventDetailTests(unittest.TestCase):
    def test_three_exact_requests(self):
        for case in EXAMPLES:
            q = case[0]
            for query in (q, q.rstrip("?"), q.upper(), "  " + q + "  "):
                with self.subTest(query=query):
                    plan = site_detail_plan(query, recognize(query))
                    self.assertIsNotNone(plan)
                    self.assertEqual(plan["topics"], [case[2]])
                    job, = plan["jobs"]
                    self.assertTrue(job["strict"])
                    self.assertTrue(supports_site_detail(example_row(case), job))

    def test_wrong_question_and_fields(self):
        for case in EXAMPLES:
            plan = site_detail_plan(case[0], recognize(case[0]))
            job, = plan["jobs"]
            row = example_row(case)
            for change in (
                {"topic_id": "topic:16"}, {"domain": "HERITAGE"},
                {"entity_id": "mock:other"}, {"entity": "Nơi khác"},
                {"question": "Địa danh được xếp hạng vào năm nào?"},
                {"value": f"{case[-1]} được công nhận là di tích quốc gia năm 2001."},
                {"status": "REVOKED"}, {"publication_authorized": False},
                {"curator_approved_for_publication": False},
                {"identity_resolution_status": "PENDING_REVIEW"}, {"rights_status": "HOLD"},
                {"related_entity_id": "mock:other"}, {"conflict_count": 1},
                {"sources": []}, {"revision": 0},
            ):
                with self.subTest(case=case[2], change=change):
                    self.assertFalse(supports_site_detail(dict(row, **change), job))
            for change in (
                {"rights_status": "HOLD"}, {"status": "REVOKED"},
                {"entity_id": "mock:other"}, {"topic_id": "topic:16"},
                {"revision": 0}, {"date_issued": None, "locator": ""},
                {"publication_authorized": False},
            ):
                with self.subTest(provenance=change):
                    held = deepcopy(row)
                    held["provenance"][0].update(change)
                    self.assertFalse(supports_site_detail(held, job))
            self.assertTrue(unique_site_question([row], job))
            self.assertFalse(unique_site_question([row, deepcopy(row)], job))

    def test_wrong_event_or_room_detail(self):
        alterations = (
            ("nhà Lý", "nhà Trần"),
            ("hai xà lim", "một bảo tàng"),
            ("01/02/1901", "02/02/1901"),
        )
        for case, (old, new) in zip(EXAMPLES, alterations):
            job, = site_detail_plan(case[0], recognize(case[0]))["jobs"]
            row = example_row(case)
            self.assertFalse(supports_site_detail(dict(row, value=row["value"].replace(old, new)), job))
        for index, replacement in (
            (0, "Khu di tích Bến Khác"), (1, "Dãy nhà giam chính tại Nhà lao Khác"),
            (2, "Lúc 25 giờ 20 phút"),
        ):
            case = EXAMPLES[index]
            job, = site_detail_plan(case[0], recognize(case[0]))["jobs"]
            row = example_row(case)
            prefix = ("Khu di tích Bến Mẫu", "Dãy nhà giam chính tại Nhà lao Huế", "Lúc 9 giờ 20 phút")[index]
            self.assertFalse(supports_site_detail(dict(row, value=row["value"].replace(prefix, replacement)), job))

    def test_real_planner_and_synthesizer_without_warehouse(self):
        from knowledge_cognition import plan_query, _synthesize_facets

        with patch.dict("os.environ", {"HDVIA_AUTOMATION_STOP": "1",
                                       "HDVIA_TASK_CHECKPOINT_BACKEND": "file"}):
            for case in EXAMPLES:
                q = case[0]
                row = example_row(case)
                other = dict(row, knowledge_id="mock:other-topic", topic_id="topic:16",
                             question="Địa danh được xếp hạng năm nào?")
                for records, expected in (([row], "VERIFIED"), ([other, row], "VERIFIED"),
                                          ([row, other], "VERIFIED"), ([other], "UNKNOWN"),
                                          ([], "UNKNOWN"), ([row, dict(row, knowledge_id="mock:duplicate")], "UNKNOWN")):
                    with self.subTest(case=case[2], expected=expected):
                        by_pair = defaultdict(list)
                        for item in records:
                            by_pair[item["entity_id"], item["topic_id"]].append(item)
                        plan = plan_query(q, recognize(q), "GEOGRAPHY", typed_view=(set(), by_pair))
                        result = _synthesize_facets(plan, by_pair, allow_catalog=False)
                        self.assertEqual(result["data_status"], expected)
                        if expected == "VERIFIED":
                            item, = result["knowledge_evidence"]
                            self.assertEqual(item["claim_key"], case[2])
                            self.assertEqual(item["claim_revisions"], [{"knowledge_id": row["knowledge_id"], "revision": 1}])
                            self.assertEqual(item["source_urls"], row["sources"])
                        else:
                            self.assertFalse(result["knowledge_evidence"])

    def test_does_not_intercept_current_or_compound_queries(self):
        for q in (
            "Lễ chào cờ ở Đà Nẵng hôm nay diễn ra lúc nào và ở đâu?",
            "Ngày 30/02/1901, lễ chào cờ tại Đà Nẵng diễn ra lúc nào và ở đâu?",
            EXAMPLES[2][0].replace("01/02/1901", "01/02/2999"),
            EXAMPLES[0][0].replace("?", " và được xếp hạng năm nào?"),
            "Nhà lao Huế được xếp hạng năm nào?",
            "Đà Nẵng nằm ở đâu?",
        ):
            with self.subTest(q=q):
                self.assertIsNone(site_detail_plan(q, recognize(q)))


if __name__ == "__main__":
    unittest.main()
