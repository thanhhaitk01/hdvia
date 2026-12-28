"""Offline checks for fishing-village descriptions, names and locality boundaries."""
import unicodedata
import unittest

from answer_recovery import _coastal_scope, coastal_community_target, select_coastal_community
from conversation_engine import ConversationIntelligenceEngine
from knowledge_recognition import recognize


def spellings(question):
    """Generate plain queries independently of the application's normalizer."""
    yield question
    plain = unicodedata.normalize("NFD", question.casefold().replace("đ", "d"))
    yield "".join(c for c in plain if not unicodedata.combining(c)).rstrip("?")


class FishingVillageScopeTests(unittest.TestCase):
    def assert_identity(self, question, *expected):
        result = recognize(question)
        self.assertEqual([row["entity_id"] for row in result["entities"]], list(expected))
        self.assertEqual(result["status"], "RECOGNIZED")
        self.assertFalse(result["unresolved_specific"])
        self.assertFalse(result["ambiguities"])
        return result

    def test_generic_descriptions_across_destinations(self):
        engine = ConversationIntelligenceEngine()
        for place, eid in (("Đà Nẵng", "dst:da-nang"), ("Phú Quốc", "dst:phu-quoc"),
                           ("Hạ Long", "dst:ha-long")):
            for description in ("nổi tiếng", "tiêu biểu", "nổi bật", "nên ghé",
                                "đáng ghé", "nên tham quan"):
                for q in spellings(f"Những làng chài {description} ở {place}?"):
                    with self.subTest(question=q):
                        result = self.assert_identity(q, eid)
                        self.assertEqual(coastal_community_target(q, result)["entity_id"], eid)
                        self.assertEqual(engine._primary_intent(q, engine.detect_intents(q)), "PEOPLE")

    def test_suggestions_and_visits_are_not_village_names(self):
        for question, eid in (
            ("Xin gợi ý làng chài ở Đà Nẵng?", "dst:da-nang"),
            ("Ở Đà Nẵng có những làng chài nào đáng thăm?", "dst:da-nang"),
            ("Xin gợi ý các làng chài đáng ghé thăm ở Phú Quốc?", "dst:phu-quoc"),
            ("Gợi ý một số làng chài đáng thăm tại Hạ Long?", "dst:ha-long"),
            ("Nhờ gợi ý các làng chài nên ghé thăm ở Hạ Long?", "dst:ha-long"),
            ("Những làng chài nên thăm ở Đà Nẵng?", "dst:da-nang"),
            ("Làng chài đáng tham quan ở Phú Quốc?", "dst:phu-quoc"),
            ("Các làng chài đáng đi ở Đà Nẵng?", "dst:da-nang"),
            ("Các làng chài nên đến ở Hạ Long?", "dst:ha-long"),
            ("Những làng chài đáng đến ở Đà Nẵng?", "dst:da-nang"),
            ("Những làng chài được yêu thích ở Hạ Long?", "dst:ha-long"),
        ):
            for q in spellings(question):
                with self.subTest(question=q):
                    result = self.assert_identity(q, eid)
                    self.assertEqual(coastal_community_target(q, result)["entity_id"], eid)

    def test_recommendations_do_not_borrow_a_name_or_another_scope(self):
        scopes = [_coastal_scope(q, "đà nẵng") for q in (
            "Những làng chài nổi bật ở Đà Nẵng?", "Làng chài nào ở Đà Nẵng?",
            "Những làng chài nên ghé ở Đà Nẵng?", "Gợi ý làng chài ở Đà Nẵng?")]
        self.assertNotIn(None, scopes)
        self.assertEqual(len(set(scopes)), len(scopes))
        for q in ("Làng chài Cửa Đại ở Đà Nẵng?", "Làng chài nổi bật ở Huế?",
                  "Làng chài nào ở Đà Nẵng có giá vé bao nhiêu?",
                  "Làng chài nào ở Đà Nẵng và Hạ Long?"):
            self.assertIsNone(_coastal_scope(q, "đà nẵng"))

    def test_known_village_names_survive_questions_about_visits(self):
        for name, plain_name, village_id, place, locality in (
            ("Làng chài Mân Thái", "Lang chai Man Thai", "poi:man-thai-fishing-village", "Đà Nẵng", "dst:da-nang"),
            ("Làng chài Cửa Vạn", "Lang chai Cua Van", "poi:cua-van-fishing-village", "Hạ Long", "dst:ha-long"),
        ):
            for q in (name, plain_name):
                with self.subTest(question=q):
                    self.assert_identity(q, village_id)
            for q in spellings(f"{name} có đáng thăm ở {place}?"):
                with self.subTest(question=q):
                    result = self.assert_identity(q, village_id, locality)
                    self.assertIsNone(coastal_community_target(q, result))

    def test_unknown_names_never_resolve_to_the_parent(self):
        for name in ("Cửa Đại", "Nam Ô", "Cửa Mẫu", "Thọ Quang", "Bến Mẫu"):
            for question in (f"Làng chài {name} tại Đà Nẵng",
                             f"Làng chài {name} có đáng ghé ở Đà Nẵng?",
                             f"Xin gợi ý về làng chài {name} ở Đà Nẵng?"):
                for q in spellings(question):
                    with self.subTest(question=q):
                        result = recognize(q)
                        self.assertEqual([e["entity_id"] for e in result["entities"]], ["dst:da-nang"])
                        self.assertEqual(result["status"], "UNRESOLVED_SPECIFIC")
                        self.assertTrue(result["unresolved_specific"])
                        self.assertIsNone(coastal_community_target(q, result))

    def test_a_second_unresolved_name_is_still_detected(self):
        for name in ("Nam Ô", "Cửa Đại"):
            for q in spellings(f"Làng chài nào ở Đà Nẵng gần làng chài {name}?"):
                with self.subTest(question=q):
                    result = recognize(q)
                    self.assertEqual(result["status"], "UNRESOLVED_SPECIFIC")
                    self.assertEqual(len(result["unresolved_specific"]), 1)
                    self.assertIsNone(coastal_community_target(q, result))

    def test_exact_question_label_cannot_override_an_unrelated_claim(self):
        q = "Những làng chài nổi bật ở Đà Nẵng?"
        who = self.assert_identity(q, "dst:da-nang")["entities"][0]
        url = "https://example.invalid/coastal"
        row = dict(knowledge_id="qa:coastal", revision=1, question=q, entity=who["name"],
                   entity_id=who["entity_id"], topic_id="topic:17", domain="PEOPLE",
                   status="VERIFIED", publication_authorized=True,
                   publication_status="APPROVED_FOR_PUBLICATION", sources=[url],
                   provenance=[dict(url=url, source="QA", locator="synthetic statement")])
        valid = "Làng chài Mân Thái là một làng chài nổi bật ở Đà Nẵng."

        def pick(text):
            return select_coastal_community(q, who, lambda: [dict(row, value=text)])

        self.assertEqual(pick(valid)["answer"], valid)
        for value in ("Làng chài Cửa Vạn là làng chài nổi bật ở Hạ Long.",
                      "Đà Nẵng có nền kinh tế phát triển.", "Làng chài Mân Thái ở Đà Nẵng.",
                      valid.replace("nổi bật", "lâu đời"), valid.replace(" là một ", " không phải là một "),
                      valid.replace("Mân Thái", "Bến Mẫu"), valid + " Tại Huế có làng khác.",
                      valid.replace("Đà Nẵng", "Huế"), valid.rstrip(".") + "?"):
            with self.subTest(value=value):
                self.assertIsNone(pick(value))

    def test_community_lookup_does_not_invent_or_merge_evidence(self):
        for q in ("Làng chài nào ở Đà Nẵng?", "Làng chài nào ở Đà Nẵng làm nước mắm?"):
            with self.subTest(question=q):
                result = self.assert_identity(q, "dst:da-nang")
                entity = coastal_community_target(q, result)
                self.assertIsNotNone(entity)
                self.assertEqual(entity["entity_id"], "dst:da-nang")
                self.assertIsNone(select_coastal_community(q, entity, lambda: ()))
        for q in spellings("Các làng chài ở Đà Nẵng và Hạ Long"):
            with self.subTest(question=q):
                result = self.assert_identity(q, "dst:da-nang", "dst:ha-long")
                self.assertIsNone(coastal_community_target(q, result))


if __name__ == "__main__":
    unittest.main()
