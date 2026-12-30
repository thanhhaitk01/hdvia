"""Fictional site/event evidence: narrow, explicit and source-bound."""
from copy import deepcopy
import unittest
import re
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


# Deliberately invented site labels and fact values, not public guide content.
STABLE_EXAMPLES = (
    ("Vườn Mẫu ở Hội An nằm giữa hai dòng sông nào?",
     "Vườn Mẫu ở Hội An nằm giữa hai con sông là sông A và sông B.",
     "topic:01", "GEOGRAPHY", "dst:hoi-an", "Hội An"),
    ("Vườn Mẫu Huế nằm trên ngọn đồi nào?",
     "Vườn Mẫu Huế nằm trên đồi Mẫu.",
     "topic:01", "GEOGRAPHY", "dst:hue", "Huế"),
    ("Dòng sông dưới cầu Mẫu ở Đà Nẵng bắt nguồn từ đâu và ra biển ở đâu?",
     "Sông Mẫu ở Đà Nẵng bắt nguồn từ núi A, chảy dưới cầu Mẫu rồi đổ ra biển tại cửa B.",
     "topic:01", "GEOGRAPHY", "dst:da-nang", "Đà Nẵng"),
    ("Khu di sản Vườn Mẫu Huế có những bộ phận nào?",
     "Phạm vi di sản Vườn Mẫu Huế gồm sân A, vườn B và nhà C.",
     "topic:27", "DESTINATION", "dst:hue", "Huế"),
    ("Tên hang Mẫu ở Hội An nghĩa là gì trong tiếng Nùng?",
     "Trong tiếng Nùng, tên hang Mẫu ở Hội An có nghĩa là tên mẫu.",
     "topic:10", "HERITAGE", "dst:hoi-an", "Hội An"),
    ("Mẫu tự ở Huế là chùa nào, nằm ven sông nào?",
     "Mẫu tự là tên gọi khác của chùa A ở Huế, bên bờ nam sông B.",
     "topic:01", "GEOGRAPHY", "dst:hue", "Huế"),
    ("Lên núi Mẫu ở Đà Nẵng, khách lần lượt gặp những đền nào trên đường lên đỉnh?",
     "Ở khu Đền Mẫu tại Đà Nẵng, ba ngôi đền trên núi Mẫu lần lượt từ thấp lên cao là đền A, đền B và đền C.",
     "topic:01", "GEOGRAPHY", "dst:da-nang", "Đà Nẵng"),
    ("Cây cầu đá cong trên trục đường vào chính điện Mẫu Huế tên là gì?",
     "Cây cầu đá cong ở lối vào chính điện Mẫu Huế tên là cầu A, còn gọi là cầu B.",
     "topic:27", "DESTINATION", "dst:hue", "Huế"),
    ("Từ sân nhà cổ Mẫu ở Hội An, lối thang chính dẫn lên nhà có hình gì?",
     "Trước nhà cổ Mẫu ở Hội An, hai cầu thang hình vòng cung dẫn từ sân lên gian giữa.",
     "topic:27", "DESTINATION", "dst:hoi-an", "Hội An"),
)
HISTORY_CRAFT_EXAMPLES = (
    ("Công trình Mẫu Huế xây năm nào và còn có tên gọi nào khác?",
     "Ông Mẫu cho xây Công trình Mẫu Huế vào năm 1901. Nhà A là một tên gọi khác của công trình này.",
     "topic:12", "HISTORY", "dst:hue", "Huế"),
    ("Tên núi Mẫu ở Hội An gắn với vị vua nào?",
     "Tên núi Mẫu ở Hội An gắn với bài thơ của vua Mẫu được khắc trên vách núi năm 1901.",
     "topic:12", "HISTORY", "dst:hoi-an", "Hội An"),
    ("Núi Mẫu ở Huế gắn với sự kiện gì của Ông Mẫu?",
     "Năm 1901, Ông Mẫu lên ngôi Hoàng đế ở núi Mẫu tại Huế và lấy niên hiệu A.",
     "topic:12", "HISTORY", "dst:hue", "Huế"),
    ("Nhà Mẫu Đà Nẵng được lập vào thời gian nào và để làm gì?",
     "Nhóm Mẫu lập Nhà Mẫu Đà Nẵng trong giai đoạn 1901–1902 để làm nơi hội họp.",
     "topic:12", "HISTORY", "dst:da-nang", "Đà Nẵng"),
    ("Người Mẫu giữ vai trò gì khi Hội Mẫu thành lập ở Huế?",
     "Khi Hội Mẫu được thành lập ở Huế ngày 15/05/1901, Người Mẫu là hội trưởng.",
     "topic:12", "HISTORY", "dst:hue", "Huế"),
    ("Tờ báo nào từng được làm bí mật ngay trong Nhà Mẫu Hội An?",
     "Từ tháng 5/1901, nhóm Mẫu bị giam tại Nhà Mẫu Hội An bí mật xuất bản báo Mẫu.",
     "topic:12", "HISTORY", "dst:hoi-an", "Hội An"),
    ("Hương Mẫu ở Huế có mùi thơm đặc trưng từ đâu?",
     "Hương Mẫu ở Huế có mùi thơm từ hỗn hợp thảo mộc, trong đó có lá A.",
     "topic:25", "CULTURE", "dst:hue", "Huế"),
)
# Variable subjects/places; invented fixtures, not facts about real sites.
INTERPRETATION_EXAMPLES = (
    ("Cầu Mẫu ở Hội An lấy cảm hứng từ hình tượng nào?",
     "Hình dáng Cầu Mẫu bắc qua sông A ở Hội An được lấy cảm hứng từ chim thời Mẫu.",
     "topic:27", "DESTINATION", "dst:hoi-an", "Hội An"),
    ("Ai đã góp tiền xây cầu Mẫu ở Hội An và để làm gì?",
     "Ở Hội An, bà Mẫu góp tiền dựng cầu Mẫu để người dân dễ qua sông và có chỗ nghỉ chân.",
     "topic:15", "PEOPLE", "dst:hoi-an", "Hội An"),
    ("Tranh làng Mẫu ở Huế chỉ dùng để thờ cúng hay còn dùng để trang trí?",
     "Ở Huế, tranh làng Mẫu có cả loại dùng trong thờ cúng và loại dùng để trang trí.",
     "topic:18", "CULTURE", "dst:hue", "Huế"),
    ("Một cuộc hát Mẫu ở Hội An thường có những chặng nào?",
     "Một cuộc hát Mẫu truyền thống ở Hội An có ba chặng. Mở đầu là hát A. Tiếp đến là hát B, trong đó có bài ca mùa. Cuối cùng là phần giao lưu.",
     "topic:22", "CULTURE", "dst:hoi-an", "Hội An"),
    ("Một số ngư dân Mẫu trên vịnh Hạ Long có sinh kế gì gắn với du lịch?",
     "Một số gia đình ngư dân Mẫu làm nghề chèo đò đưa khách tham quan làng chài trên vịnh Hạ Long.",
     "topic:17", "PEOPLE", "rec:6b47a29bc2d37589f2b7", "Vịnh Hạ Long"),
    ("Người Mẫu ở làng A, Huế dùng loại ngói nào lợp nhà sàn truyền thống?",
     "Người Mẫu ở làng A, Huế dùng ngói mẫu để lợp mái nhà sàn truyền thống.",
     "topic:27", "DESTINATION", "dst:hue", "Huế"),
)
EXAMPLES = EXAMPLES + STABLE_EXAMPLES + HISTORY_CRAFT_EXAMPLES + INTERPRETATION_EXAMPLES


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
    def test_exact_requests(self):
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
                {"topic_id": "topic:16"}, {"domain": "UNRELATED"},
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

    def test_stable_fact_fields_do_not_accept_unrelated_or_incomplete_values(self):
        row = example_row(STABLE_EXAMPLES[0])
        job, = site_detail_plan(row["question"], recognize(row["question"]))["jobs"]
        self.assertFalse(supports_site_detail(dict(row, value=row["value"].replace(
            "Vườn Mẫu ở Hội An", "Vườn Mẫu ở Hội An tại Huế")), job))
        alterations = (
            ("sông A và sông B", "sông A và sông A"),
            ("đồi Mẫu", "thành phố Mẫu"),
            ("rồi đổ ra biển tại cửa B", ""),
            ("sân A, vườn B và nhà C", "sân A"),
            ("tiếng Nùng", "tiếng Tày"),
            ("bên bờ nam sông B", ""),
            ("đền A, đền B và đền C", "đền A, đền A và đền C"),
            ("cầu đá cong ở lối vào chính điện Mẫu Huế", "cầu gỗ ở nơi khác"),
            ("hình vòng cung", ""),
        )
        for case, (old, new) in zip(STABLE_EXAMPLES, alterations):
            row = example_row(case)
            job, = site_detail_plan(case[0], recognize(case[0]))["jobs"]
            self.assertIn(old, row["value"])
            with self.subTest(query=case[0]):
                self.assertFalse(supports_site_detail(dict(row, value=row["value"].replace(old, new)), job))
                self.assertFalse(supports_site_detail(dict(row, event_year=2026), job))
                self.assertFalse(supports_site_detail(dict(row, value=row["value"] + " Có thể."), job))

    def test_historical_and_craft_claims_reject_missing_or_inconsistent_fields(self):
        alterations = (
            ("Nhà A là một tên gọi khác của công trình này.", "Nhà A."),
            ("vua Mẫu", "người Mẫu"),
            ("Ông Mẫu lên ngôi", "Ông Khác lên ngôi"),
            ("1901–1902", "1902–1901"),
            ("15/05/1901", "31/02/1901"),
            ("tháng 5/1901", "tháng 15/1901"),
            ("có mùi thơm từ hỗn hợp thảo mộc", "có giá bán"),
        )
        for case, (old, new) in zip(HISTORY_CRAFT_EXAMPLES, alterations):
            row = example_row(case)
            job, = site_detail_plan(case[0], recognize(case[0]))["jobs"]
            with self.subTest(query=case[0]):
                self.assertIn(old, row["value"])
                self.assertFalse(supports_site_detail(dict(row,value=row["value"].replace(old,new)),job))
                self.assertFalse(supports_site_detail(dict(row,event_year=2999),job))
                if "1901" in row["value"]:
                    self.assertFalse(supports_site_detail(dict(row,value=row["value"].replace("1901","2999")),job))

    def test_interpretation_fields_require_specific_complete_assertions(self):
        alterations = (
            ("chim thời Mẫu", "hình tượng nào"),
            ("để người dân dễ qua sông và có chỗ nghỉ chân", "để làm gì"),
            ("và loại dùng để trang trí", ""),
            ("Cuối cùng là phần giao lưu.", "Cuối cùng là hát A."),
            ("Một số gia đình", "Mọi gia đình"),
            ("ngói mẫu", "loại ngói nào"),
        )
        for case, (old, new) in zip(INTERPRETATION_EXAMPLES, alterations):
            row = example_row(case)
            job, = site_detail_plan(row["question"], recognize(row["question"]))["jobs"]
            # A place/shape with no actual answer is not sufficient.
            bad = row["value"].replace(old, new)
            with self.subTest(question=row["question"]):
                self.assertFalse(supports_site_detail(dict(row, value=bad), job))
                self.assertFalse(supports_site_detail(dict(row, event_year=1901), job))
                self.assertFalse(supports_site_detail(dict(row, value=row["value"] + " Có thể."), job))
                self.assertFalse(supports_site_detail(dict(row, value=re.sub(re.escape(case[-1]), "Địa phương Khác", row["value"], flags=re.IGNORECASE)), job))
            if case == INTERPRETATION_EXAMPLES[1]:
                self.assertFalse(supports_site_detail(dict(row,value=row["value"].replace(
                    "người dân dễ qua sông và có chỗ nghỉ chân", "người dân")), job))

    def test_independent_construction_date_requires_an_active_site_bound_assertion(self):
        from answer_requirements import requested_details, unsupported_details

        question, fact, *_ = HISTORY_CRAFT_EXAMPLES[0]
        req = requested_details(question)
        row = dict(status="VERIFIED", subject="Huế", claim_key="topic:12",
                   source_urls=["https://example.invalid/source"],
                   claim_revisions=[{"knowledge_id": "mock", "revision": 1}],
                   fact=fact + " (phạm vi: Fictional test fixture).")
        self.assertEqual(unsupported_details(req, [row]), [])
        self.assertEqual(unsupported_details(req, [dict(row, event_year=1901, fact="1901: " + row["fact"])]), [])
        for change in (
            {"event_year": 1902, "fact": "1902: " + row["fact"]},
            {"event_year": 1901, "fact": "1902: " + row["fact"]},
            {"fact": fact.replace("Công trình Mẫu Huế", "Công trình Khác Huế")},
            {"fact": fact.replace("năm 1901", "năm 2999")},
            {"fact": fact.split(".")[0] + "."},
            {"fact": fact.replace("vào năm 1901", "vào năm 1901 và năm 1902")},
            {"source_urls": []}, {"claim_revisions": []},
            {"claim_key": "topic:16"}, {"event_year": 1902},
        ):
            with self.subTest(change=change):
                self.assertEqual(unsupported_details(req, [dict(row, **change)]), ["thời điểm xây dựng"])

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
