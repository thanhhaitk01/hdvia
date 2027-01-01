from copy import deepcopy
from unittest import TestCase
from unittest.mock import Mock
from curated_question_scope import RIGHTS, binding, select, valid_contract
from qa.curator_handoff import CHECKS, batch


class ReviewedScope(TestCase):
    def setUp(self):
        url = "https://example.gov.vn/test"
        q = "Cảng ở Thành Phố Mẫu trước đây có vai trò gì?"
        value = "Cảng ở Thành Phố Mẫu là nơi trung chuyển hàng hóa."
        src = dict(entity_id="dst:test", topic_id="topic:09", rights_status=RIGHTS, revision=1,
                   status="VERIFIED", review_method="PUBLISHER_PAGE_TEXT")
        row = dict(**src, knowledge_id="test:claim", entity="Thành Phố Mẫu", question=q, value=value,
                   domain="HISTORY", sources=[url], scope="Lịch sử cảng", origin_candidate_ids=[4],
                   publication_authorized=True, curator_approved_for_publication=True,
                   publication_status="APPROVED_FOR_PUBLICATION",identity_resolution_status="SAME_ENTITY_CONFIRMED",
                   provenance=[dict(**src, source="Example", locator="paragraph 2", accessed_at="2025-01-01",url=url)])
        self.base = dict(ok=True, data_status="UNKNOWN", intent="HISTORY")
        self.form = "Cảng ở Thành Phố Mẫu xưa kia có vai trò gì?"
        self.item = dict(review_decision="APPROVE",reviewed_fields=dict.fromkeys(CHECKS,True),
                         equivalent_questions=[self.form],claim=row,
                         cross_checks=[dict(independent=True,url="https://archive.example.org/text",scope="page 2")],
                         candidate=dict(id=4, job_id=None, status="CANDIDATE", question=q,place=row["entity"],
                                        domain="HISTORY",payload_json=dict(status="CANDIDATE",domain="HISTORY",
                                        origin="national_practice", rights_status=RIGHTS,entity_id="dst:test",
                                        topic_id="topic:09",source_url=url,content=value)))
        r = batch([self.item])[0]
        self.assertFalse(r["publication_authorized"])
        self.row = dict(row,answer_review=dict(version=r["version"],binding=r["binding"],complete=True,
                        independently_checked=True,equivalent_questions=[self.form]))

    def test_exact_only(self):
        for q in (self.form, self.row["question"]):
            self.assertEqual(select(q,self.base,[self.row],Mock(return_value=True))["answer"],self.row["value"])
        for q in (self.form+" Hôm nay?",self.form.replace("Mẫu","Khác"),self.form.replace("vai trò","giá vé")):
            self.assertIsNone(select(q,self.base,[self.row],Mock(return_value=True)))
        self.assertIsNone(select(self.form,self.base,[self.row,self.row],Mock(return_value=True)))
        self.assertIsNone(select(self.form,self.base,[self.row],Mock(return_value=False)))

    def test_held_or_changed(self):
        for delta in (dict(status="REVOKED"),dict(review_only=True),dict(revision=2),
                      dict(value="Other"),dict(origin_candidate_ids=[3]),dict(valid_to="2020-01-01")):
            self.assertFalse(valid_contract({**self.row,**delta}))
        for delta in (dict(answer_scope_gaps=["unknown"]),dict(operational_evidence=[1]),
                      dict(data_status="VERIFIED"),dict(knowledge_evidence=[{}])):
            self.assertIsNone(select(self.form,{**self.base,**delta},[self.row],Mock(return_value=True)))

    def test_handoff(self):
        self.assertEqual(batch([self.item]*2)[1]["state"],"HOLD_DUPLICATE")
        for patch in ({"reviewed_fields":{}},{"cross_checks":[]},{"review_decision":"HOLD"},
                      {"equivalent_questions":["Giá vé ở Thành Phố Mẫu bao nhiêu?"]}):
            self.assertTrue(batch([{**self.item,**patch}])[0]["state"].startswith("HOLD"))
        for key in ("review_only","manual_review_required"):
            x=deepcopy(self.item)
            x["candidate"]["payload_json"][key]=True
            self.assertEqual(batch([x])[0]["state"],"HOLD_REVIEW")

    def test_historical_naming_does_not_override_faith_or_missing_evidence(self):
        row = deepcopy(self.row)
        base = dict(self.base, intent="RELIGION")
        confirm = Mock(return_value=True)
        self.assertIsNone(select(self.form, base, [row], confirm))
        q = row["question"] = "Ai đặt tên cho Chùa Cổ ở Thành Phố Mẫu?"
        row["value"] = "Người sáng lập đặt tên cho Chùa Cổ ở Thành Phố Mẫu."
        row["answer_review"].update(equivalent_questions=[], binding=binding(row, []))
        self.assertEqual(select(q, base, [row], confirm)["answer"], row["value"])
        self.assertIsNone(select(q + " Lễ hôm nay?", base, [row], confirm))
        self.assertIsNone(select(q, dict(base, data_status="PARTIAL"), [row], confirm))
        self.assertIsNone(select(q, base, [row], Mock(return_value=False)))

    def test_only_stable_reviewed_attractions_can_enter_campaign(self):
        from online_adaptive_review import eligible_rows
        row = deepcopy(self.row)
        row.update(topic_id="topic:36", domain="TOURISM")
        row["provenance"][0]["topic_id"] = "topic:36"
        self.assertEqual(eligible_rows([row]), [])
        row["answer_review"]["binding"] = binding(row, [self.form])
        self.assertEqual(eligible_rows([row]), [row])
        row["question"] = "Giá vé tại Thành Phố Mẫu hôm nay?"
        row["answer_review"]["binding"] = binding(row, [self.form])
        self.assertEqual(eligible_rows([row]), [])
