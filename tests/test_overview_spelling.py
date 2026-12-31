"""Both Vietnamese spellings require the same evidence before publication."""
import os
import unittest
from unittest.mock import patch

from knowledge_cognition import _rich_overview_plan, plan_query
from knowledge_recognition import recognize, normalize
from qa.adaptive_training import Manifest, isolated_engine
from provider_budget import provider_budget
from test_reviewed_overview import fixture, TOPICS


class SpellingScopeTests(unittest.TestCase):
    def test_plain_request_reuses_the_original_scope_and_order(self):
        for text, depth in (
            ("Giới thiệu về Huế", 6),
            ("Tổng quan về Huế", 6),
            ("Bạn có thể giới thiệu đầy đủ về Huế?", 10),
            ("Huế có gì đặc biệt?", 6),
            ("Kể cho mình nghe về Huế chi tiết", 10),
            ("Hãy tìm hiểu về Huế", 6),
            ("Cho tôi biết về Huế", 6),
        ):
            for message in (text, normalize(text, fold=True), text.replace("Huế", "Hue"),
                            normalize(text, fold=True).replace("hue", "Huế")):
                with self.subTest(message=message):
                    plan = plan_query(message, recognize(message), "DESTINATION")
                    self.assertTrue(plan and plan.get("rich_overview"))
                    self.assertEqual(len(plan["topics"]), depth)
                    self.assertEqual(plan["answer_depth"], "DETAILED" if depth == 10 else "BALANCED")
                    self.assertEqual({j["entity"]["entity_id"] for j in plan["jobs"]}, {"dst:hue"})

    def test_mixed_spelling_keeps_depth_and_requires_one_clear_mention(self):
        for text, depth in (("Gioi thiệu về Huế", 6), ("Huế co gì nổi bat?", 6),
                            ("Ban có thể giới thieu đầy du về Hue?", 10),
                            ("Kể cho toi nghe ve Huế chi tiet", 10),
                            ("Cho em hoi, hay giới thiệu ve Huế day đủ", 10)):
            with self.subTest(text=text):
                plan = plan_query(text, recognize(text), "DESTINATION", typed_view=(frozenset(), {}))
                self.assertTrue((plan or {}).get("rich_overview"))
                self.assertEqual(len(plan["topics"]), depth)
                self.assertEqual(plan["answer_depth"], "DETAILED" if depth == 10 else "BALANCED")
        rec = recognize("Huế")
        for key in ("ambiguities", "unresolved_specific", "unresolved_geographic_mentions", "mention_spans"):
            with self.subTest(key=key):
                modified = {**rec, key: [] if key == "mention_spans" else ["?"]}
                self.assertIsNone(_rich_overview_plan("giới thieu ve zzsubjectboundaryzz",
                                                      rec["entities"], modified, "DESTINATION"))

    def test_admin_title_inside_the_name_is_not_an_administrative_question(self):
        from test_overview_gap_inventory import claim
        with isolated_engine(Manifest([claim("adm:46", "Thành phố Huế"), claim()], "a"*40)) as engine:
            for name in ("Thành phố Huế", "Huế"):
                def ask(text):
                    with provider_budget(.05):
                        return engine.answer(text, allow_inline_research=False)
                direct = ask("Giới thiệu về " + name)
                for prefix in ("Gioi thiệu về ", "Giới thieu ve ", "Gioi thieu về ", "Tổng quan về "):
                    with self.subTest(prefix=prefix, name=name):
                        answer = ask(prefix + name)
                        self.assertEqual(answer["data_status"], "PARTIAL")
                        self.assertEqual(answer["intent"], "DESTINATION")
                        self.assertEqual(answer["knowledge_evidence"], direct["knowledge_evidence"])
                        self.assertEqual(answer["cognition"]["coverage"], direct["cognition"]["coverage"])
            for text in ("Địa giới hành chính của Thành phố Huế", "Thành phố Huế thuộc vùng nào?"):
                self.assertEqual(ask(text)["intent"], "ADMIN")

    def test_no_expansion_on_extra_constraints_or_unresolved_names(self):
        for phrase in ("gioi thieu ve hue ngan gon", "gia ve o hue", "gioi thieu ve hue nam 2026",
                       "gioi thieu ve hue tru am thuc", "gioi thieu ve hue va ha noi", "hue",
                       "gioi thieu ve hue va gia ve", "giời thiêu về Huế",
                       "giời thieu ve Huế", "gioi thiêu về Huế", "gioi thiệu về Huế trừ am thuc",
                       "Giới thieu ve Huế va Hà Nội", "Giới thieu ve Huế và gia vé",
                       "Giới thiệu ve Huế năm 2026", "gioi thiệu về Huế ngắn gọn"):
            with self.subTest(query=phrase):
                plan = plan_query(phrase, recognize(phrase), "DESTINATION", typed_view=(frozenset(), {}))
                self.assertFalse((plan or {}).get("rich_overview"))
        rec = recognize("Huế")
        for intent in ("ROUTE", "PRICE", "WEATHER"):
            self.assertIsNone(_rich_overview_plan("gioi thieu ve zzsubjectboundaryzz",
                                                  rec["entities"], rec, intent))

    def test_market_name_does_not_imply_a_shopping_request(self):
        for query, intent in (("Giới thiệu về Chợ Bến Thành", "SHOPPING"),
                              ("Gioi thieu ve Cho Ben Thanh", "GENERAL_QA")):
            plan = plan_query(query, recognize(query), intent, typed_view=(frozenset(), {}))
            self.assertTrue(plan and plan.get("rich_overview"))
            self.assertEqual(len(plan["topics"]), 5)
        for query in ("Mua gì ở Chợ Bến Thành?", "Chợ Bến Thành có bán quà gì?",
                      "Giới thiệu về Chợ Bến Thành và giá quà"):
            plan = plan_query(query, recognize(query), "SHOPPING", typed_view=(frozenset(), {}))
            self.assertFalse((plan or {}).get("rich_overview"))

    def test_complete_and_conflicting_evidence_affect_both_spellings_equally(self):
        from test_overview_gap_inventory import claim
        domains = ("DESTINATION", "HISTORY", "CULTURE", "ARCHITECTURE", "FOOD", "TOURISM")
        records = [claim(topic=k, domain=v) for k, v in zip(TOPICS, domains)]
        for row in records[1:]:
            row["question"] = "Câu thử riêng cho " + row["topic_id"]
        conflict = {**records[1], "knowledge_id": "qa:conflict", "value": "Mốc khác."}
        for extra, expected in (([], "VERIFIED"), ([conflict], "PARTIAL")):
            with isolated_engine(Manifest(records + extra, "e"*40)) as engine:
                answers = []
                for query in ("Giới thiệu về Huế", "Gioi thieu ve Hue"):
                    with provider_budget(.05):
                        result = engine.answer(query, allow_inline_research=False)
                    self.assertEqual(result["data_status"], expected)
                    self.assertEqual(result["cognition"]["synthesis"]["conflicts"], len(extra))
                    answers.append((result["cognition"]["coverage"], result["knowledge_evidence"]))
                self.assertEqual(*answers)

    def test_one_intro_cannot_verify_a_full_request_in_either_spelling(self):
        intro = {**fixture("overview", "Đoạn giới thiệu mẫu.", "DESTINATION"),
                 "question": "Giới thiệu về Huế"}
        with isolated_engine(Manifest([intro], "d"*40)) as engine:
            for stop in ("0", "1"):
                with patch.dict(os.environ, {"HDVIA_AUTOMATION_STOP": stop}):
                    for prompt in ("Giới thiệu về Huế", "Gioi thieu ve Hue",
                                   "Giới thieu ve Huế", "Gioi thiệu về Hue", "Gioi thieu về Huế"):
                        with self.subTest(stop=stop, prompt=prompt), provider_budget(.05):
                            result = engine.answer(prompt, allow_inline_research=False)
                            self.assertEqual(result["data_status"], "PARTIAL")
                            coverage = result["cognition"]["coverage"]
                            self.assertEqual([entry["topic_id"] for entry in coverage], TOPICS)
                            self.assertEqual([entry["status"] for entry in coverage], ["AVAILABLE"] + ["MISSING"]*5)
                            self.assertIn(intro["value"], result["answer"])

    def test_polite_overview_keeps_the_original_question_and_all_evidence_gaps(self):
        intro = {**fixture("overview", "Dữ kiện thử của điểm đến.", "DESTINATION"),
                 "question": "Giới thiệu về Huế"}
        with isolated_engine(Manifest([intro], "b"*40)) as engine:
            def ask(text):
                with provider_budget(.05):
                    return engine.answer(text, allow_inline_research=False)
            for question in ("Giới thiệu về Huế", "Huế có gì đặc biệt?", "Hãy tìm hiểu về Huế",
                             "Tổng quan về Huế", "Giới thiệu đầy đủ về Huế"):
                for prefix in ("Cho em hỏi, ", "Xin hỏi: ", "Bạn cho mình hỏi "):
                    for plain in (False, True):
                        key = (lambda s: normalize(s, fold=True)) if plain else (lambda s: s)
                        prompt = key(prefix + question)
                        with self.subTest(prompt=prompt):
                            direct, reported = ask(key(question)), ask(prompt)
                            self.assertEqual(reported["query"], prompt)
                            self.assertEqual(reported["data_status"], "PARTIAL")
                            self.assertEqual(reported["knowledge_evidence"], direct["knowledge_evidence"])
                            self.assertEqual(reported["cognition"]["coverage"], direct["cognition"]["coverage"])

    def test_conversational_overviews_cannot_bypass_missing_facets(self):
        from test_overview_gap_inventory import claim
        with isolated_engine(Manifest([claim()], "c"*40)) as engine:
            for stop in ("0", "1"):
                with patch.dict(os.environ, {"HDVIA_AUTOMATION_STOP": stop}):
                    for prompt in ("Giới thiệu cho tôi về Huế", "Giới thiệu giúp em về Huế ạ",
                                   "Bạn hãy giới thiệu về Huế", "Gioi thieu cho toi ve Hue",
                                   "Cho mình biết tổng quan về Huế", "Giới thiệu về Huế nhé",
                                   "Bạn có thể giới thiệu về Huế được không?"):
                        with self.subTest(prompt=prompt, stop=stop), provider_budget(.05):
                            answer = engine.answer(prompt, allow_inline_research=False)
                            self.assertEqual(answer["query"], prompt)
                            self.assertEqual(answer["data_status"], "PARTIAL")
                            coverage = answer["cognition"]["coverage"]
                            self.assertEqual([item["topic_id"] for item in coverage], TOPICS)
                            self.assertEqual([item["status"] for item in coverage],
                                             ["AVAILABLE"] + ["MISSING"] * 5)

    def test_recipient_does_not_hide_an_exclusion_or_extra_place(self):
        for prompt in ("Bạn hãy giới thiệu về Huế và Hà Nội ạ", "Giới thiệu cho tôi về Huế năm 2026",
                       "Giới thiệu về Huế A", "Giới thiệu giúp tôi về Huế trừ ẩm thực nhé",
                       "Cho mình biết tổng quan về giá vé ở Huế", "Giới thiệu về Huế không có lịch sử",
                       "Giới thiệu về Huế được không hay Đà Nẵng?", "Bạn đừng giới thiệu về Huế nhé"):
            with self.subTest(prompt=prompt):
                plan = plan_query(prompt, recognize(prompt), "DESTINATION", typed_view=(frozenset(), {}))
                self.assertFalse((plan or {}).get("rich_overview"))
        message = "Bạn hãy giới thiệu cho mình thật ngắn về Huế"
        self.assertFalse((plan_query(message, recognize(message), "DESTINATION",
                                     typed_view=(frozenset(), {})) or {}).get("rich_overview"))
        detailed = "Giới thiệu giúp mình chi tiết về Huế nhé"
        plan = plan_query(detailed, recognize(detailed), "DESTINATION", typed_view=(frozenset(), {}))
        self.assertTrue((plan or {}).get("rich_overview"))
        self.assertEqual(len(plan["topics"]), 10)

    def test_polite_intro_does_not_remove_a_condition_or_an_extra_subject(self):
        for request in ("Giới thiệu về Huế trừ ẩm thực", "Giới thiệu về Huế và Hội An",
                        "Huế có gì nổi bật năm 2026", "Giới thiệu về Huế và giá vé",
                        "không giới thiệu về Huế", "Giới thiệu về Huế ngắn gọn"):
            for query in ("Cho mình hỏi, " + request, "xin hoi " + normalize(request, fold=True)):
                with self.subTest(query=query):
                    plan = plan_query(query, recognize(query), "DESTINATION", typed_view=(frozenset(), {}))
                    self.assertFalse((plan or {}).get("rich_overview"))
