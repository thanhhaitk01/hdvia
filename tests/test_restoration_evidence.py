"""Preserve an explicit observation of the original structure in one reviewed account."""
from unittest import TestCase
from unittest.mock import Mock

from semantic_relation_graph import _project, semantic_plan, synthesize_semantic
from knowledge_recognition import recognize
from test_reviewed_context import record


class RestorationEvidenceTests(TestCase):
    def building(self, title, observation, *, condition="công trình được phục dựng"):
        name = title + " ở Huế"
        question = name + " còn nguyên gốc không?"
        statement = name + " là " + condition + "."
        row = record(question, statement + " " + observation, title)
        row.update(domain="HERITAGE", topic_id="topic:16")
        for p in row["provenance"]:
            p.update(topic_id="topic:16", review_method="PUBLISHER_PAGE_TEXT")
        plan = semantic_plan(question, recognize)
        self.assertIsNotNone(plan)
        return row, statement, plan

    def test_support_has_the_same_revision_subject_and_relation(self):
        for name, detail in (("Căn nhà Hoa", "Ngôi nhà cũ chỉ còn nền móng."),
                             ("Ngôi đình Mẫu", "Đình cũ từng bị hư hại nặng."),
                             ("Tháp Mẫu", "Tháp cũ đã bị phá hủy.")):
            with self.subTest(name=name):
                row, _, plan = self.building(name, detail)
                confirm = Mock(return_value=True)
                answer = synthesize_semantic(plan, [row], confirm)
                self.assertIsNotNone(answer)
                self.assertEqual(answer["answer"], row["value"])
                fact, = answer["knowledge_evidence"]
                self.assertEqual(fact["fact"], row["value"])
                self.assertEqual(fact["claim_revisions"],
                                 [{"knowledge_id":row["knowledge_id"], "revision":row["revision"]}])
                self.assertEqual(answer["semantic_relation"]["object"], "công trình được phục dựng")
                confirm.assert_called_once()

    def test_do_not_attach_another_site_unrelated_clause_or_uncertainty(self):
        for detail in ("Ngôi đình cũ chỉ còn nền móng.", "Ngôi nhà cũ bên sông chỉ còn nền móng.",
                       "Ngôi nhà cũ có thể đã bị phá hủy.", "Ngôi nhà cũ chưa bị hư hại.",
                       "Ngôi nhà cũ chỉ còn nền móng. Cạnh đó có quán ăn.",
                       "Ngôi nhà cũ chỉ còn nền móng và mở cửa đón khách.",
                       "Ngôi nhà cũ bán vé vào cửa.", "Nhà cũ đã bị phá hủy năm 1960."):
            with self.subTest(detail=detail):
                row, first, plan = self.building("Căn nhà Hoa", detail)
                self.assertEqual(_project(row, plan), [("công trình được phục dựng", first)])
        row, first, plan = self.building("Căn nhà Hoa", "Ngôi nhà cũ chỉ còn nền móng.",
                                         condition="công trình nguyên gốc")
        self.assertEqual(_project(row, plan), [("công trình nguyên gốc", first)])

    def test_no_unapproved_or_contested_report_and_no_approval_on_failed_confirmation(self):
        row, _, plan = self.building("Căn nhà Hoa", "Ngôi nhà cũ chỉ còn nền móng.")
        another = {**row, "knowledge_id":"qa:other", "value": "Căn nhà Hoa ở Huế là công trình nguyên gốc."}
        for rows in ([row, another], [{**row, "publication_authorized":False}],
                     [{**row, "curator_approved_for_publication":False}],
                     [{**row, "revision":row["revision"]+1}]):
            with self.subTest(count=len(rows)):
                self.assertIsNone(synthesize_semantic(plan, rows, Mock(return_value=True)))
        self.assertIsNone(synthesize_semantic(plan, [row], Mock(return_value=False)))
