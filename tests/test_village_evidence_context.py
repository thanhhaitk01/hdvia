"""Synthetic checks for contradictory village labels. No ledger or network."""
import unittest
from unittest.mock import Mock

from answer_recovery import coastal_community_target, select_coastal_community, select_landmark_title
from knowledge_recognition import normalize, recognize
from learning_recheck import introduction

PAIRS = (("Đà Nẵng", "Mân Thái", "Hạ Long", "Cửa Vạn"),
         ("Hạ Long", "Cửa Vạn", "Đà Nẵng", "Mân Thái"))
URL = "https://example.invalid/coastal"


def fixture(question, entity, text, *, title=False):
    return dict(knowledge_id="qa:coastal", revision=1, question=question, entity=entity["name"],
                entity_id=entity["entity_id"], value=text, status="VERIFIED", origin_candidate_ids=[1],
                topic_id="topic:27" if title else "topic:17", domain="DESTINATION" if title else "PEOPLE",
                publication_authorized=True, publication_status="APPROVED_FOR_PUBLICATION",
                sources=[URL], provenance=[dict(url=URL, source="QA", locator="synthetic statement")])


def select(query, text, **changes):
    target = coastal_community_target(query, recognize(query))
    row = fixture(query, target, text)
    return select_coastal_community(query, target, lambda: [{**row, **changes}])


class VillageContextTests(unittest.TestCase):
    def test_label_is_not_a_village_identity(self):
        for place, name, other, wrong in PAIRS:
            for desc in ("nổi bật", "tiêu biểu", "nên ghé"):
                question = f"Những làng chài {desc} ở {place}?"
                for q in (question, normalize(question, fold=True)):
                    for site, city, allowed in ((name, place, True), (wrong, place, False),
                                                (wrong, other, False), ("Bến Mẫu", place, False)):
                        with self.subTest(q=q, site=site, city=city):
                            fact = f"Làng chài {site} là một làng chài {desc} ở {city}."
                            result = select(q, fact)
                            if allowed:
                                self.assertEqual(result["answer"], fact)
                                self.assertEqual(result["sources"], [URL])
                            else:
                                self.assertIsNone(result)

    def test_community_identity_and_occupation_keep_their_scope(self):
        for place, name, other, wrong in PAIRS:
            for suffix in ("", " làm nước mắm", " sản xuất nước mắm", " có nghề làm mắm"):
                question = f"Làng chài nào ở {place}{suffix}?"
                fact = f"Làng chài {name} ở {place}{suffix}."
                for q in (question, normalize(question, fold=True)):
                    with self.subTest(q=q):
                        self.assertEqual(select(q, fact)["answer"], fact)
                        self.assertIsNone(select(q, fact.replace(name, wrong)))
                        self.assertIsNone(select(q, fact.replace(place, other)))
                        self.assertIsNone(select(q, f"{place} phát triển du lịch."))
                        self.assertIsNone(select(q, fact + f" Làng chài {wrong} ở {place}."))
                        if suffix:
                            self.assertIsNone(select(q, fact.replace(suffix, " làm muối")))
                            self.assertIsNone(select(q, fact.replace(name, name + " và xưởng khác")))
                            self.assertIsNone(select(q, f"Làng chài {name} ở {place}. Một nơi khác{suffix}."))
                            self.assertIsNone(select(q, f"Làng chài {name} ở {place} nói về nơi khác{suffix}."))
                            self.assertIsNone(select(q, fact.replace(suffix, " không" + suffix)))
                            self.assertIsNone(select(q.rstrip("?") + " và quy trình ủ kéo dài bao lâu?", fact))
            q = f"Có thể tìm hiểu cộng đồng dân cư ven biển nào ở {place}?"
            self.assertIsNone(select(q, f"Làng chài {wrong} ở {place}."))
            self.assertIsNotNone(select(q, "Làng chài và cư dân ven biển."))

    def test_exact_coastal_livelihood_evidence_keeps_its_original_topic(self):
        q = "Có thể tìm hiểu cộng đồng dân cư ven biển nào ở Đà Nẵng?"
        value = "Ở Đà Nẵng, làng chài Mân Thái là nơi có thể tìm hiểu nghề đánh bắt gần bờ và cách người dân làm nước mắm từ cá cơm than."
        result = select(q, value, topic_id="topic:31")
        self.assertEqual(result["answer"], value)
        self.assertEqual(result["knowledge_evidence"][0]["claim_key"], "topic:31")
        self.assertEqual(result["knowledge_evidence"][0]["claim_revisions"], [{"knowledge_id":"qa:coastal","revision":1}])
        for changes in ({"publication_authorized":False}, {"status":"CANDIDATE"}, {"provenance":[]},
                        {"question":"Nghề truyền thống nào ở Đà Nẵng?"}, {"entity_id":"dst:ha-long"},
                        {"domain":"ECONOMY"}, {"topic_id":"topic:29"}):
            with self.subTest(changes=changes):
                self.assertIsNone(select(q, value, **({"topic_id":"topic:31"} | changes)))
        for fact in (value.replace("Mân Thái", "Cửa Vạn"), value.replace("Đà Nẵng", "Hạ Long"),
                     "Đà Nẵng phát triển du lịch.", value.replace("là nơi", "không phải là nơi"),
                     value.rstrip(".")+"?"):
            with self.subTest(fact=fact):
                self.assertIsNone(select(q, fact, topic_id="topic:31"))
        self.assertIsNone(select("Làng chài nào ở Đà Nẵng làm nước mắm?", value, topic_id="topic:31"))

    def test_site_introduction_and_title_cannot_switch_names(self):
        for place, name, other, wrong in PAIRS:
            for selector, q in ((introduction, f"Giới thiệu về làng chài {name}"),
                                (select_landmark_title, f"Làng chài {name} có gì nổi bật?")):
                with self.subTest(q=q):
                    lookup = recognize(q)
                    site, = lookup["entities"]
                    text = f"Làng chài {name} ở {place}."
                    claim = fixture(q, site, text, title=True)
                    self.assertEqual(selector(q, lookup, [claim])["answer"], text)
                    for unrelated in (text.replace(name, wrong), text.replace(place, other),
                                      text + f" Làng chài {wrong}.", f"Giới thiệu {place}."):
                        self.assertIsNone(selector(q, lookup, [dict(claim, value=unrelated)]))

    def test_no_promotion_or_confirmation_of_contradictions(self):
        q = "Những làng chài nổi bật ở Đà Nẵng?"
        location = coastal_community_target(q, recognize(q))
        text = "Làng chài Mân Thái là một làng chài nổi bật ở Đà Nẵng."
        good = fixture(q, location, text)
        bad = dict(good, knowledge_id="qa:other", value=text.replace("Mân Thái", "Cửa Vạn"))
        self.assertIsNone(select(q, text, publication_authorized=False))
        self.assertIsNone(select(q, text, provenance=[]))
        self.assertIsNone(select(q, text, status="CANDIDATE"))
        for rows in ([bad], [bad, good], [good, bad]):
            confirm = Mock(return_value=True)
            self.assertIsNone(select_coastal_community(q, location, lambda: rows, confirm=confirm))
            confirm.assert_not_called()
        reject = Mock(return_value=False)
        self.assertIsNone(select_coastal_community(q, location, lambda: [good], confirm=reject))
        reject.assert_called_once()
