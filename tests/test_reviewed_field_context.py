"""One published answer for an exact question, with its selected field intact."""
from copy import deepcopy
import unittest
from unittest.mock import Mock, patch

from knowledge_recognition import recognize
from learning_recheck import reviewed_answer
from reviewed_field_decomposition import parse_field
from reviewed_question_recovery import recover, can_review
from test_site_event_detail import example_row


class FieldContextTests(unittest.TestCase):
    question = "Tháp phía nam ở Mẫu Sen, Hội An có bốn mặt, vậy lối vào ở mặt nào?"
    direct = "Ở tháp phía nam của Mẫu Sen, Hội An, cửa chính quay về hướng tây. Ba mặt còn lại là cửa giả."
    context = "Trong kiến trúc tháp Mẫu Sen ở Hội An, gạch nung được ghép sát nhau và kết hợp với đá xanh."

    def setUp(self):
        self.enterContext(patch.dict("os.environ", {"HDVIA_ANSWER_RECOVERY": "1"}))
        self.setup_pair(self.question, self.direct, self.context, "DESTINATION")

    def setup_pair(self, question, direct, context, domain):
        detail = parse_field(question)
        row = example_row((question, direct+" "+context, detail["facet"], domain, "dst:hoi-an", "Hội An"))
        row["origin_candidate_ids"] = [14, 21]
        row["sources"].append("https://example.org/source-b")
        row["provenance"].append({**row["provenance"][0], "url":row["sources"][1]})
        self.row = row
        evidence = reviewed_answer(row)["knowledge_evidence"][0]
        evidence["fact"] = direct + " (phạm vi: " + row["scope"] + ")."
        part = dict(status="AVAILABLE",entity_id=row["entity_id"],topic_id=row["topic_id"],
                    subject=row["entity"],label=detail["label"],fact_count=1,conflict_count=0,
                    unconfirmed_fact_count=0)
        self.base = dict(ok=True,query=question,data_status="VERIFIED",intent=detail["intent"],
                         answer="Hội An:\n• "+part["label"]+": "+evidence["fact"],
                         knowledge_evidence=[evidence],sources=[evidence["source"]],
                         cognition=dict(action="LOOKUP",scope_mode="EXACT_DETAIL",topics=[row["topic_id"]],
                                        coverage=[part],total=1,fulfilled=1,complete=True,
                                        synthesis=dict(conflicts=0,facts=1,layout="SUBJECT")))
        self.confirm = Mock(return_value=True)

    def ask(self, *, active=True, base=None, rows=None, query=None):
        data = self.base if base is None else base
        q = query or data["query"]
        return recover(q, data, rows or [self.row], Mock(side_effect=AssertionError("no retry")),
                       active=active, recognize=recognize, confirm=self.confirm)

    def test_exact_answer_retains_the_original_field_and_sources(self):
        base = deepcopy(self.base)
        result = self.ask()
        self.assertIsNotNone(result)
        self.assertEqual(result["answer"],self.row["value"])
        for key in ("query","knowledge_evidence","cognition","data_status","sources"):
            self.assertEqual(result[key],base[key])
        self.assertEqual(self.base,base)
        self.confirm.assert_called_once()
        self.assertEqual(self.confirm.call_args.args[2]["fact"],self.row["value"])
        self.assertFalse(can_review(result,active=True))

    def test_linked_anaphora_requires_its_explicit_antecedent(self):
        self.setup_pair("Ở Hội An, ngư dân Mẫu Sen gắn với những nghề nào?",
                        "Người dân làng biển Mẫu Sen ở Hội An làm nghề đánh bắt hải sản và chế biến nước mắm.",
                        "Loại cá thường được chọn để làm mắm ở đây là cá mẫu.", "PEOPLE")
        self.assertEqual(self.ask()["answer"], self.row["value"])
        broken = {**self.row,"value":self.row["value"].replace("ở đây", "ở nơi khác")}
        self.assertIsNone(self.ask(rows=[broken]))

    def test_stopped_disabled_or_unconfirmed(self):
        self.assertIsNone(self.ask(active=False))
        with patch.dict("os.environ", {"HDVIA_ANSWER_RECOVERY":"0"}):
            self.assertIsNone(self.ask())
        self.confirm.assert_not_called()
        self.confirm.return_value = False
        self.assertIsNone(self.ask())
        self.confirm.assert_called_once()

    def test_other_request_or_other_subject(self):
        for q in (self.question+" Giá vé?",self.question.replace("Sen","Sơn"),
                  self.question.replace("Hội An","Huế"),"Chỉ nói ngắn gọn: "+self.question,
                  "Quan sát tường tháp Mẫu Sen ở Hội An có thể nhận thấy gì về vật liệu và cách xếp gạch?"):
            with self.subTest(q=q):
                self.assertIsNone(self.ask(base={**self.base,"query":q}))
        self.assertIsNone(self.ask(query=self.question+" Giá vé?"))

    def test_no_unparsed_tail_or_cross_site(self):
        for tail in ("Giờ mở cửa là 9 giờ.",self.context.replace("Mẫu Sen","Mẫu Mây"),
                     self.context.replace("Hội An","Huế"),self.context+" Còn một tháp khác.",
                     self.context.replace("ghép", "không ghép"),self.context+" "+self.context):
            with self.subTest(tail=tail):
                self.assertIsNone(self.ask(rows=[{**self.row,"value":self.direct+" "+tail}]))
        self.confirm.assert_not_called()

    def test_competitor_in_other_field_or_held_question(self):
        other = {**self.row,"knowledge_id":"mock:two","question":"Thông tin vật liệu?",
                 "value":self.context.replace("xanh", "đỏ")}
        self.assertIsNone(self.ask(rows=[other,self.row]))
        self.assertIsNone(self.ask(rows=[self.row,dict(self.row,publication_authorized=False)]))
        self.confirm.assert_not_called()

    def test_ambiguous_or_changed_lineage(self):
        for d in (dict(origin_candidate_ids=[14]),dict(origin_candidate_ids=[14,14]),
                  dict(revision=4),dict(conflicts=["mismatch"]),dict(publication_authorized=False),
                  dict(curator_approved_for_publication=False),dict(rights_status="HOLD"),
                  dict(identity_resolution_status="PENDING"),dict(related_entity_id="other"),
                  dict(sources=self.row["sources"][:1]),dict(entity_id="other")):
            with self.subTest(d=d):
                self.assertIsNone(self.ask(rows=[{**self.row,**d}]))
        self.confirm.assert_not_called()

    def test_no_partial_operational_or_multi_evidence(self):
        for d in (dict(intent="ROUTE"),dict(data_status="PARTIAL"),dict(data_status="REFERENCE"),
                  dict(scope_incomplete=True),dict(answer_scope_gaps=["mốc"]),dict(operational_evidence=[{}]),
                  dict(answer=self.base["answer"]+" Lưu ý khác."),dict(knowledge_evidence=[]),
                  dict(knowledge_evidence=self.base["knowledge_evidence"]*2),
                  dict(response_editorial_contract={"flags":["MANUAL_REVIEW"]})):
            with self.subTest(keys=list(d)):
                self.assertIsNone(self.ask(base={**self.base,**d}))
        for d in (dict(conflict_count=1),dict(unconfirmed_fact_count=1),dict(status="MISSING"),
                  dict(topic_id="topic:09"),dict(entity_id="another")):
            base=deepcopy(self.base)
            base["cognition"]["coverage"][0].update(d)
            self.assertIsNone(self.ask(base=base))
        self.confirm.assert_not_called()

    def test_held_rival_cannot_hide_behind_a_different_question(self):
        for kind in ("không được ghép", "chưa được ghép", "có thể được ghép"):
            other = {**self.row,"knowledge_id":"mock:pending","question":"Vật liệu nào?",
                     "publication_authorized":False, "value":self.context.replace("được ghép",kind)}
            self.assertIsNone(self.ask(rows=[other,self.row]))
        self.confirm.assert_not_called()

    def test_opaque_tail_does_not_become_a_material_or_locality(self):
        for phrase in ("đá xanh ở Huế và tháp khác ở Huế", "đá xanh, nhưng đây chỉ là giả thuyết",
                       "đá xanh tại Huế", "đá xanh hoặc đỏ", "đá giả thuyết", "đá xanh chứ"):
            row = {**self.row,"value":self.row["value"].replace("đá xanh",phrase)}
            with self.subTest(phrase=phrase):
                self.assertIsNone(self.ask(rows=[row]))
        self.confirm.assert_not_called()

    def test_both_spans_bound_to_one_revision(self):
        result = self.ask()
        paired = result["reviewed_presentation"]
        self.assertEqual(paired["scope"], self.row["scope"])
        self.assertEqual(paired["context"], self.context)
        self.assertEqual(paired["source_urls"], self.row["sources"])
        self.assertEqual(paired["claim_revisions"], result["knowledge_evidence"][0]["claim_revisions"])

    def test_inscription_with_one_bound_relocation_and_no_extra_sentence(self):
        self.setup_pair("Bài khắc trên bia Mẫu Sen ở Hội An có bao nhiêu chữ và viết bằng chữ gì?",
                        "Bài khắc trên bia Mẫu Sen ở Hội An có 78 chữ Nôm.",
                        "Bia Mẫu Sen ở Hội An được tách khỏi vách núi để tránh bị ngập khi hồ Mẫu tích nước.",
                        "HERITAGE")
        self.assertEqual(self.ask()["answer"], self.row["value"])
        longer = dict(self.row,value=self.row["value"]+" Bản sao đặt ở địa phương khác.")
        self.assertIsNone(self.ask(rows=[longer]))

    def test_incomplete_identity_and_changed_proof(self):
        bad = deepcopy(self.base)
        for row in (bad["cognition"]["coverage"][0], bad["knowledge_evidence"][0]):
            row.pop("subject")
        self.assertFalse(can_review(bad,active=True))
        for delta in ({"source_urls":["https://example.com/other"]},
                      {"claim_ids":["mock:other"]}, {"claim_revisions":[]},
                      {"status":"REFERENCE"},{"claim_key":"topic:09"}):
            bad = deepcopy(self.base)
            bad["knowledge_evidence"][0].update(delta)
            self.assertIsNone(self.ask(base=bad))
        self.confirm.assert_not_called()
