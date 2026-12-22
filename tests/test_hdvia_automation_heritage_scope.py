import unittest
from unittest.mock import patch
import knowledge_layer
from knowledge_recognition import recognize


class HeritageScope(unittest.TestCase):
    def test_citadel_is_not_the_dynasty(self):
        site = recognize("Thành nhà Hồ")["entities"]
        self.assertEqual(len(site), 1)
        self.assertTrue(site[0]["is_geographic"])
        self.assertNotEqual(site[0]["entity_id"], recognize("Nhà Hồ")["entities"][0]["entity_id"])

    def test_only_scoped_inscription_carries_subject(self):
        row = dict(entity_id="fixture", knowledge_id="fixture", entity="Fixture",
                   heritage_subject="Test property", domain="HERITAGE_INSCRIPTION",
                   value="test", sources=[], provenance=[])
        for topic, expected in (("topic:16/inscription", "Test property"), ("overview", None)):
            with patch.object(knowledge_layer, "_current_public_claims",
                              return_value=[(dict(row, topic_id=topic), True)]):
                hit = knowledge_layer._load_verified_knowledge_revision.__wrapped__((0, 0))[0]
                self.assertEqual(hit.get("heritage_subject"), expected)
