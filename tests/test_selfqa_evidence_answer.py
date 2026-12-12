import unittest
from qa.selfqa_evidence_answer import exact_text_plan,read_context,enrich_rows,retained
from selfqa_feedback_loop import offline


class EvidenceAnswerTests(unittest.TestCase):
    def test_bad_receipt_rejected(self):
        with self.assertRaisesRegex(ValueError,"digest"):
            retained(b"{}")

    def test_exact_subject_and_revision_only(self):
        key=("wikipedia",1)
        refs={key:{"title":"Huế","metadata_review":{"revision":12,
              "state":"HOLD_QUESTION_SCOPE_AND_CURRENT_EVIDENCE"}}}
        review={"rows":[{"case_id":"case","subject":"Huế","domain":"CURRENT","entity_id":"dst:hue"},
                        {"case_id":"wrong","subject":"Hà Nội","domain":"CURRENT","entity_id":"dst:hanoi"}]}
        self.assertEqual(exact_text_plan(review,refs,{"case":{key},"wrong":{key}}),[key])
        def reader(source,ids):
            return {"ok":True,"data":{"query":{"pages":[{"pageid":1,"ns":0,"title":"Huế",
                   "lastrevid":13,"extract":"new revision"}]}}}
        with offline():
            rows,calls,_=read_context([key],refs,reader=reader)
        self.assertEqual(rows,{})
        self.assertEqual(calls,1)

    def test_background_does_not_become_current_fact(self):
        key=("wikipedia",1)
        refs={key:{"source":"wikipedia","title":"Huế","revision":12,
                   "extract":"Fixture background","source_url":"https://vi.wikipedia.org/wiki/Huế"}}
        rows=[{"case_id":"case","subject":"Huế","domain":"CURRENT","candidate_answer":"Chưa có dữ liệu."}]
        review={"rows":[{"case_id":"case","entity_id":"dst:hue"}]}
        row,=enrich_rows(rows,review,refs,{"case":{key}})
        self.assertEqual(len(row["research_answer"]["reference_context"]),1)
        self.assertFalse(row["research_answer"]["current_fact_verified"])
        self.assertFalse(row["research_answer"]["publication_authorized"])

if __name__=="__main__":
    unittest.main()
