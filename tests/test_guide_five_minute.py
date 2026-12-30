import unittest
from copy import deepcopy
from guide_structure import guide_delivery_profile, guide_duration_target, guide_delivery_review
from test_phase2_narration import answer, claim, subject

class FiveMinuteGuideTests(unittest.TestCase):
    def test_thirty_minute_default_only_full_spoken(self):
        self.assertEqual(guide_delivery_profile("Soạn lời thuyết minh tại điểm")["duration_minutes"],30)
        self.assertEqual(guide_delivery_profile("Soạn lời thuyết minh tại điểm")["duration_state"],"DEFAULT")
        for q in ("Soạn bài viết thuyết minh", "Soạn lời thuyết minh ngắn gọn", "Soạn thuyết minh 4-5p"):
            self.assertIsNone(guide_delivery_profile(q)["duration_minutes"])
        self.assertEqual(guide_delivery_profile("Soạn thuyết minh 5p")["duration_state"],"EXPLICIT")
        self.assertEqual(guide_delivery_profile("Soạn thuyết minh 2 phút")["duration_minutes"],2)
        self.assertEqual(guide_delivery_profile("Soạn lời thuyết minh 30 giây")["duration_seconds"],30)
        self.assertEqual(guide_delivery_profile("Soạn thuyết minh 4-5p")["duration_state"],"REVIEW_REQUIRED")

    def test_five_minute_target(self):
        for n,state in ((809,"BELOW_TARGET"),(810,"FIT_ESTIMATE"),(900,"FIT_ESTIMATE"),(901,"OVER_BUDGET")):
            self.assertEqual(guide_duration_target(300,n)["state"],state)
        self.assertEqual(guide_duration_target(180,432)["state"],"FIT_ESTIMATE")

    def test_underfilled_runtime_reveals_gap_and_never_repeats(self):
        place=subject("five","Bến Mẫu")
        rows=[claim(place,"a","topic:09","Tư liệu mẫu mô tả lịch sử bến.")]
        q="Soạn lời thuyết minh sinh động về lịch sử Bến Mẫu"
        result,r=answer(q,[place],rows,via_conversation=True)
        self.assertEqual(r["delivery_request"]["duration_state"],"DEFAULT")
        self.assertEqual(r["duration_target"]["state"],"BELOW_TARGET")
        self.assertFalse(r["duration_fit"])
        self.assertEqual(result["answer"].count(rows[0]["value"]),1)
        self.assertIn("Chưa đạt thời lượng mục tiêu",result["answer"])
        self.assertIn("DURATION_NOT_CONFIRMED",guide_delivery_review(q,["script"],result)["gaps"])
        altered=deepcopy(result)
        altered["cognition"]["guide_quality"]["duration_target"]["missing_units"]=0
        self.assertIn("DURATION_TARGET_MISMATCH",guide_delivery_review(q,["script"],altered)["gaps"])

    def test_empty_and_article(self):
        place=subject("five","Bến Mẫu")
        q="Soạn lời thuyết minh lịch sử Bến Mẫu"
        _,r=answer(q,[place],[],via_conversation=True)
        self.assertEqual(r["duration_target"]["missing_units"],4860)
        result,r=answer("Soạn bài viết thuyết minh lịch sử Bến Mẫu",[place],[claim(place,"b","topic:09","Tư liệu mẫu mô tả lịch sử bến.")],via_conversation=True)
        self.assertNotIn("duration_target",r)
        self.assertIsNone(r["duration_fit"])

    def test_dense_five_minute_budget_after_optional_transitions(self):
        place=subject("dense","Bến Mẫu")
        rows=[]
        facets=["topic:09","topic:16","topic:27","topic:18","topic:20"]
        for k,facet in enumerate(facets):
            for i in range(7):
                raw=(f"Tư liệu khảo sát mẫu số {k*10+i} ghi nhận chi tiết riêng về địa điểm. "
                     "Nhóm khảo sát ghi lại vị trí, hình thức, từng phần của mẫu và cách những phần đó được trình bày trong hồ sơ đối chiếu.")
                rows.append(claim(place,f"dense-{k}-{i}",facet,raw,claim_slot=f"detail_{k}_{i}"))
        q="Soạn lời thuyết minh sinh động tại điểm 5p về lịch sử, di sản, kiến trúc, văn hóa và tín ngưỡng Bến Mẫu"
        result,r=answer(q,[place],rows,via_conversation=True)
        self.assertEqual(r["duration_budget_policy"],"CONSERVATIVE_FACET_RESERVATION_ACTUAL_ORDER_V1")
        self.assertTrue(r["duration_fit"],r["duration_target"])
        self.assertLessEqual(r["spoken_units"],900)
        self.assertGreaterEqual(r["spoken_units"],810)
        self.assertEqual(r["spoken_facets"],5)
        self.assertTrue(r["omitted_for_duration"])
        self.assertFalse(any("MISMATCH" in x for x in guide_delivery_review(q,["script"],result)["gaps"]))
