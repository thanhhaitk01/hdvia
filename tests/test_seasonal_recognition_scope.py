"""Seasonal intent classification only: no new facts or provider requests."""
import unittest
from knowledge_recognition import classify_topics, recognize


class SeasonalRecognitionScopeTest(unittest.TestCase):
    def test_eight_selfqa_subjects(self):
        for name in ("Đà Nẵng", "Hội An", "Huế", "Hà Nội", "Hạ Long", "Đà Lạt",
                     "Thành phố Hồ Chí Minh", "Quảng Ngãi"):
            with self.subTest(subject=name):
                result = recognize(f"Du khách nên tham quan {name} vào thời điểm nào?")
                self.assertIn("topic:03", result["topics"])

    def test_unaccented_and_month_intent(self):
        for query in ("Du khach nen tham quan Hue vao thoi diem nao?",
                      "Tháng nào nên đi du lịch Hội An?",
                      "Mùa nào nên đi du lịch Đà Lạt?"):
            with self.subTest(query=query):
                self.assertIn("topic:03", classify_topics(query))

    def test_opening_hours_and_specific_days_not_seasonal(self):
        for query in ("Nên tham quan Huế vào thời điểm nào trong ngày?",
                      "Nên tham quan Hội An vào thời điểm nào hôm nay?",
                      "Nên tham quan Huế vào thời điểm nào tuần tới?",
                      "Nên tham quan Đại Nội vào thời điểm nào để tránh giờ đóng cửa?",
                      "Nen tham quan Hue vao thoi diem nao ngay mai?"):
            with self.subTest(query=query):
                self.assertNotIn("topic:03", classify_topics(query))

    def test_historical_and_unrelated_time_not_seasonal(self):
        for query in ("Đà Nẵng trở thành thành phố trực thuộc Trung ương vào thời điểm nào?",
                      "Yersin đến cao nguyên Lâm Viên vào thời điểm nào?",
                      "Đại Nội mở cửa vào thời điểm nào?"):
            with self.subTest(query=query):
                self.assertNotIn("topic:03", classify_topics(query))

    def test_seasonal_planner_exact_scope(self):
        from knowledge_cognition import plan_query
        from unittest.mock import patch
        with patch("knowledge_cognition._typed_index", return_value=(set(),{})):
            for name in ("Đà Nẵng","Hội An","Huế","Hà Nội","Hạ Long","Đà Lạt",
                         "Thành phố Hồ Chí Minh","Quảng Ngãi"):
                with self.subTest(subject=name):
                    q=f"Du khách nên tham quan {name} vào thời điểm nào?"
                    recognition=recognize(q)
                    self.assertEqual(len(recognition["entities"]),1)
                    plan=plan_query(q,recognition,"TOURISM")
                    self.assertIsNotNone(plan)
                    self.assertEqual(plan["topics"],["topic:03/seasonal_tourism"])
                    self.assertEqual(len(plan["jobs"]),1)
                    self.assertEqual(plan["jobs"][0]["entity"]["entity_id"],
                                     recognition["entities"][0]["entity_id"])
                    self.assertTrue(plan["jobs"][0]["strict"])

    def test_seasonal_synthesis_uses_only_exact_approved_fixture(self):
        from knowledge_cognition import plan_query, synthesize
        from unittest.mock import patch
        q="Du khách nên tham quan Huế vào thời điểm nào?"
        recognition=recognize(q)
        eid=recognition["entities"][0]["entity_id"]
        facet="topic:03/seasonal_tourism"
        url="https://example.invalid/qa-season"
        good={"knowledge_id":"qa:season","entity_id":eid,"topic_id":facet,
              "status":"VERIFIED","publication_status":"APPROVED_FOR_PUBLICATION",
              "value":"Dữ kiện thử nghiệm mùa du lịch, không phải khuyến cáo thực tế.",
              "sources":[url],"provenance":[{"source":"QA","url":url,"locator":"Fixture 1"}]}
        candidates=[dict(good,knowledge_id="qa:held",status="CANDIDATE_REVIEW",
                         publication_status="NOT_PUBLISHED",value="CANDIDATE_LEAK_SENTINEL"),
                    dict(good,knowledge_id="qa:wrong-place",entity_id="qa:other",value="WRONG_PLACE_SENTINEL"),
                    dict(good,knowledge_id="qa:wrong-topic",topic_id="topic:09",value="WRONG_TOPIC_SENTINEL")]
        with patch("knowledge_cognition._typed_index",return_value=({eid},{(eid,facet):tuple(candidates)})):
            plan=plan_query(q,recognition,"TOURISM")
            result=synthesize(plan)
            self.assertEqual(result["data_status"],"UNKNOWN")
            self.assertEqual(result["knowledge_evidence"],[])
        with patch("knowledge_cognition._typed_index",return_value=({eid},{(eid,facet):tuple(candidates+[good])})):
            plan=plan_query(q,recognition,"TOURISM")
            result=synthesize(plan)
            self.assertEqual(result["data_status"],"VERIFIED")
            self.assertEqual(len(result["knowledge_evidence"]),1)
            self.assertEqual(result["knowledge_evidence"][0]["claim_ids"],["qa:season"])
            self.assertEqual(result["knowledge_evidence"][0]["claim_key"],facet)
            self.assertNotIn("SENTINEL",result["answer"])

    def test_seasonal_operational_specialists_preserved(self):
        from knowledge_cognition import plan_query
        for q,primary in (("Thời tiết Huế ngày mai","WEATHER"),
                          ("Đại Nội Huế mở cửa lúc nào?","OPENING_HOURS"),
                          ("Lập hành trình Huế","ITINERARY")):
            with self.subTest(primary=primary):
                self.assertIsNone(plan_query(q,recognize(q),primary))

    def test_conversation_retrieves_approved_seasonal_evidence_before_unknown(self):
        from conversation_engine import ConversationIntelligenceEngine
        from unittest.mock import patch
        q="Du khách nên tham quan Huế vào thời điểm nào?"
        eid=recognize(q)["entities"][0]["entity_id"]
        facet="topic:03/seasonal_tourism"
        url="https://example.invalid/qa-season"
        row={"knowledge_id":"qa:season-conversation","entity_id":eid,"topic_id":facet,
             "status":"VERIFIED","publication_status":"APPROVED_FOR_PUBLICATION",
             "value":"Dữ kiện mùa du lịch giả lập chỉ để kiểm thử.",
             "sources":[url],"provenance":[{"source":"QA","url":url,"locator":"Fixture 2"}]}
        held=dict(row,knowledge_id="qa:held",status="CANDIDATE_REVIEW",
                  publication_status="NOT_PUBLISHED",value="CANDIDATE_LEAK_SENTINEL")
        env={"VERCEL_ENV":"production","HDVIA_PUBLISHED_COGNITION":"1",
             "HDVIA_BETA3_COGNITION_PREVIEW":"0","HDVIA_PREVIEW_TYPED_SEED":"0",
             "HDVIA_AUTO_ENTITY_RESOLVE":"0"}
        with patch.dict("os.environ",env):
            for records, expected in (((held,),"UNKNOWN"),((row,held),"VERIFIED")):
                with self.subTest(expected=expected), patch("knowledge_cognition._typed_index",return_value=({eid},{(eid,facet):records})):
                    result=ConversationIntelligenceEngine().answer(q,allow_inline_research=False)
                    self.assertEqual(result["data_status"],expected)
                    self.assertNotIn("CANDIDATE_LEAK_SENTINEL",result["answer"])
                    if expected=="VERIFIED":
                        self.assertEqual(result["knowledge_evidence"][0]["claim_ids"],["qa:season-conversation"])
                        self.assertEqual(result["knowledge_evidence"][0]["entity_id"],eid)
                    else:
                        self.assertEqual(result["knowledge_evidence"],[])
            with patch.dict("os.environ",{"HDVIA_PUBLISHED_COGNITION":"0"}), patch("knowledge_cognition._typed_index",return_value=({eid},{(eid,facet):(row,)})):
                result=ConversationIntelligenceEngine().answer(q,allow_inline_research=False)
                self.assertEqual(result["data_status"],"UNKNOWN")
                self.assertEqual(result["knowledge_evidence"],[])

    def test_conversation_seasonal_retrieval_failure_stays_unknown(self):
        from conversation_engine import ConversationIntelligenceEngine
        from unittest.mock import patch
        q="Du khách nên tham quan Huế vào thời điểm nào?"
        env={"VERCEL_ENV":"production","HDVIA_PUBLISHED_COGNITION":"1",
             "HDVIA_BETA3_COGNITION_PREVIEW":"0","HDVIA_PREVIEW_TYPED_SEED":"0",
             "HDVIA_AUTO_ENTITY_RESOLVE":"0"}
        with patch.dict("os.environ",env), patch.object(ConversationIntelligenceEngine,"_published_cognition_answer",side_effect=RuntimeError("QA simulated read failure")):
            result=ConversationIntelligenceEngine().answer(q,allow_inline_research=False)
            self.assertEqual(result["data_status"],"UNKNOWN")
            self.assertEqual(result["knowledge_evidence"],[])

if __name__ == "__main__":
    unittest.main()
