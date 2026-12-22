import os
import unittest
from unittest.mock import patch
from guide_cycle import places
from guide_language import canonical
from knowledge_recognition import recognize


class FoodLanguage(unittest.TestCase):
    @patch.dict(os.environ, HDVIA_AUTOMATION_STOP="0")
    def test_national_food_questions(self):
        for name, _ in places():
            for pattern in ("{} có gì ngon?", "Ở {} có chi ngon rứa", "{} ăn gì ngon", "{} có món nào ngon"):
                question = pattern.format(name)
                self.assertEqual(recognize(question)["topics"], ["topic:26"], question)
        self.assertEqual(canonical("Da Nang co gi ngon"), "ẩm thực ở Đà Nẵng")
        for q in ("Đà Nẵng có gì chơi", "Đà Nẵng có gì ngon dưới 50k", "Đà Nẵng có gì ngon cho người dị ứng tôm", "Đà Nẵng có gì ngon mở cửa lúc này"):
            self.assertEqual(canonical(q), q)

    @patch.dict(os.environ, HDVIA_AUTOMATION_STOP="1")
    def test_disabled(self):
        self.assertEqual(canonical("Đà Nẵng có gì ngon"), "Đà Nẵng có gì ngon")
