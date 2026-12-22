import os
import unittest
from unittest.mock import patch
from guide_language import canonical


class FestivalQuestion(unittest.TestCase):
    @patch.dict(os.environ, HDVIA_AUTOMATION_STOP="0")
    def test_short_form(self):
        for city in ("Huế", "Đà Nẵng", "Hà Nội"):
            for form in ("{} có hội gì?", "Ở {} có hội chi?", "{} có hội nào?"):
                q = form.format(city)
                self.assertEqual(canonical(q), q.replace("có hội", "có lễ hội"))

    @patch.dict(os.environ, HDVIA_AUTOMATION_STOP="0")
    def test_keep_other_meanings(self):
        for q in ("Huế có hội nào tuyển thành viên?", "Hội An có gì?",
                  "Huế có hội nghị gì?", "Huế có hội gì hôm nay?",
                  "Công ty có hội gì?", "Huế có hội gì cho sinh viên?"):
            self.assertEqual(canonical(q), q)

    @patch.dict(os.environ, HDVIA_AUTOMATION_STOP="1")
    def test_stop(self):
        self.assertEqual(canonical("Huế có hội gì?"), "Huế có hội gì?")
