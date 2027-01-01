"""Only the exact, current provincial parent and requested fields can be combined."""
import os
from unittest import TestCase
from unittest.mock import patch

from knowledge_cognition import _without_names
from knowledge_recognition import recognize
from reviewed_location import location_answer


def fixture(topic, domain, value):
    key = dict(entity_id="dst:hoi-an", topic_id=topic, status="VERIFIED", revision=2)
    url = "https://example.org/fixtures/" + topic
    return dict(**key, entity="Hội An", domain=domain, value=value, knowledge_id="qa:" + topic,
                publication_authorized=True, publication_status="APPROVED_FOR_PUBLICATION",
                verification_method="MANUAL_AUTHORITATIVE_SOURCE_REVIEW",
                evidence_grade="AUTHORITATIVE_SOURCE_SCOPED", sources=[url],
                provenance=[dict(**key, source="QA", url=url, locator="Fixture")])


class LocationTests(TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, HDVIA_AUTOMATION_STOP="0", HDVIA_ANSWER_RECOVERY="1"))
        self.index = {}
        self.enterContext(patch("knowledge_cognition._typed_index", return_value=({"dst:hoi-an"}, self.index)))
        self.confirm = self.enterContext(patch("knowledge_sync_engine.confirm_cognition_selection", return_value=True))
        self.where = fixture("topic:01/location", "GEOGRAPHY", "Hội An nằm bên sông Thu Bồn.")
        self.unit = fixture("topic:14/province", "ADMIN", "Khu vực Hội An thuộc thành phố Đà Nẵng.")
        self.other = fixture("topic:10/aliases", "HISTORY", "Hội An từng mang tên Faifo.")
        self.pair = "Hội An ở đâu, thuộc tỉnh thành nào?"
        self.all = "Vị trí địa lý, đơn vị hành chính và tên gọi khác của Hội An?"

    def ask(self, q, *rows):
        self.index.clear()
        for row in rows:
            self.index.setdefault((row["entity_id"], row["topic_id"]), []).append(row)
        rec = recognize(q)
        return location_answer(_without_names(q, rec), rec)

    def test_scope_and_revisions(self):
        complete = self.where, self.unit, self.other
        for q, selected in (("Hội An nằm ở đâu?", (self.where,)),
                            ("Hội An thuộc tỉnh nào?", (self.unit,)),
                            (self.pair, complete[:2]), (self.all, complete)):
            result = self.ask(q, *complete)
            self.assertEqual(result["data_status"], "VERIFIED")
            self.assertEqual(result["answer"], "\n\n".join(x["value"] for x in selected))
            for ev, row in zip(result["knowledge_evidence"], selected, strict=True):
                self.assertEqual(ev["claim_key"], row["topic_id"])
                self.assertEqual(ev["claim_revisions"], [dict(knowledge_id=row["knowledge_id"], revision=2)])
                self.assertEqual(ev["source_urls"], row["sources"])
        self.assertIsNone(self.ask(self.all, self.where, self.unit))
        self.assertIsNone(self.ask(self.pair, self.where, self.unit, self.unit))
        self.assertIsNone(self.ask(self.pair, self.unit))
        self.assertIsNone(self.ask(self.pair, self.where))
        self.confirm.return_value = False
        self.assertIsNone(self.ask(self.pair, self.where, self.unit))

    def test_ineligible_or_changed_administrative_unit(self):
        for change in (dict(value="Hội An thuộc tỉnh Quảng Nam."), dict(value="Hội An thuộc Đà Nẵng."),
                       dict(entity="Hội An Tây"), dict(entity_id="adm:48"), dict(domain="GEOGRAPHY"),
                       dict(status="REVOKED"), dict(publication_authorized=False), dict(sources=[]),
                       dict(answer_scope="REVIEWED_QUESTION_ONLY"), dict(revision=1), dict(synthetic=True)):
            self.assertIsNone(self.ask(self.pair, self.where, dict(self.unit, **change)), change)
        self.assertIsNone(self.ask(self.pair, dict(self.where, value="Hội An có sông."), self.unit))
        self.assertIsNone(self.ask(self.pair, dict(self.where, value="Hội An nằm ở miền Trung."), self.unit))
        self.assertIsNone(self.ask(self.all, self.where, self.unit, dict(self.other, value="Hội An có di sản.")))
        self.assertIsNone(self.ask(self.all, self.where, self.unit, dict(self.other, value="Hội An có tên khác.")))
        with patch.dict(os.environ, HDVIA_AUTOMATION_STOP="1"):
            self.assertIsNone(self.ask(self.pair, self.where, self.unit))

    def test_no_broadening_other_scopes(self):
        for q in ("Hội An thuộc tỉnh nào năm 2010?", "Hội An thuộc phường nào?",
                  "Vị trí các điểm tham quan lân cận Hội An", "Hội An nằm ở đâu và giá vé bao nhiêu?",
                  "Hội An và Huế thuộc tỉnh nào?", "Tọa độ chính xác của Hội An?",
                  "Vì sao Hội An có tên gọi khác?", "Hội An sáp nhập khi nào?"):
            self.assertIsNone(self.ask(q, self.where, self.unit, self.other), q)
