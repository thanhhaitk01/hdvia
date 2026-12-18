"""Keep response quality review separate from verified knowledge and release score."""
import unittest
from copy import deepcopy
from qa.answer_depth_review import review

def row(question,intent="ARCHITECTURE",entity="qa:site",status="REFERENCE"):
    return {"question":question,"intent":intent,"data_status":status,
            "answer":"Một đoạn giới thiệu chung về đối tượng đang được hỏi.",
            "subjects":[{"entity_id":entity}],"evidence_count":1}

class ResponseQualityHandoffTests(unittest.TestCase):
    def test_actual_report_adds_exact_focus_review_task(self):
        rows=[row("Kiến trúc có gì nổi bật?"),
              row("Kiến trúc có điểm nào dễ bị hiểu sai?")]
        original=deepcopy(rows)
        r=review(rows)
        self.assertEqual(rows,original)
        q=r["response_quality"]
        self.assertEqual(len(q["collision_groups"]),1)
        t,=q["review_tasks"]
        self.assertEqual(t["entity_ids"],["qa:site"])
        self.assertEqual(t["focus"],"MISCONCEPTION")
        self.assertEqual(t["lane"],"TOPICAL_EVIDENCE_AND_EDITORIAL_REVIEW")
        self.assertEqual(t["state"],"WAIT_HUMAN_REVIEW")
        self.assertFalse(t["research_execution_authorized"])
        self.assertFalse(t["publication_authorized"])
        self.assertEqual(r["score_delta"],0)
        self.assertEqual(q["score_delta"],0)
        self.assertEqual(q["verified"],0)
        self.assertEqual(q["published"],0)
    def test_no_cross_entity_or_missing_identity(self):
        rows=[row("Kiến trúc có gì nổi bật?"),
              row("Kiến trúc có điểm nào dễ bị hiểu sai?",entity="qa:other"),
              row("Kiến trúc hay nhầm?",entity="")]
        self.assertEqual(review(rows)["response_quality"]["review_tasks"],[])
    def test_identical_focus_not_collision(self):
        rows=[row("Kiến trúc dễ bị hiểu sai?"),row("Kiến trúc hay nhầm?")]
        self.assertEqual(review(rows)["response_quality"]["review_tasks"],[])
    def test_live_and_media_lanes_are_separate(self):
        rows=[row("Dự báo thời tiết","WEATHER"),
              row("Rủi ro thời tiết","WEATHER"),
              row("Ảnh đại diện","MEDIA"),
              row("Ảnh gắn sai","MEDIA")]
        r=review(rows)["response_quality"]
        self.assertEqual(r["task_lanes"],{"LIVE_PROVIDER_AND_SCOPE":2,
                                            "MEDIA_IDENTITY_AND_RIGHTS":2})
        self.assertTrue(all(t["state"]=="WAIT_HUMAN_REVIEW" for t in r["review_tasks"]))
    def test_stable_id_and_dedup(self):
        rows=[row("Kiến trúc có gì nổi bật?"),row("Kiến trúc dễ bị hiểu sai?")]
        a=review(rows)["response_quality"]["review_tasks"]
        b=review([rows[1],rows[0],rows[1]])["response_quality"]["review_tasks"]
        self.assertEqual(a,b)
    def test_no_automatic_judgment_of_unknown(self):
        rows=[row("Kiến trúc có gì nổi bật?",status="UNKNOWN"),
              row("Kiến trúc dễ bị hiểu sai?",status="UNKNOWN")]
        q=review(rows)["response_quality"]
        self.assertEqual(q["external_calls"],0)
        self.assertEqual(q["score_delta"],0)
        self.assertEqual(q["review_tasks"][0]["answer_status"],"UNKNOWN")
if __name__=="__main__":
    unittest.main()
