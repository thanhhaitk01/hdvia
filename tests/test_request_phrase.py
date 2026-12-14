
import unittest
import unicodedata
from answer_focus import request_phrase, question_focus, explicit_focus_gap
from language_core import response_plan
from response_structure import build_response_structure
from guide_structure import guide_output_format

class RequestPhraseTests(unittest.TestCase):
    def test_plain_and_mixed_detail(self):
        for q in ("Phân tích chi tiết lịch sử Huế", "phan tich chi tiet lich su Hue",
                  "phan tích chi tiet lịch sử Huế"):
            self.assertEqual(response_plan(q,"HISTORY")["style"],"CHRONOLOGY")
            self.assertEqual(build_response_structure(q,"HISTORY")["layout"],"SCOPED_PARAGRAPHS")
    def test_causal_cannot_be_mistaken_for_general_detail(self):
        for q in ("tai sao Hội An nổi tiếng?", "vì sao Hoi An noi tieng?", "tại sao Hội An nổi tiếng?"):
            p=build_response_structure(q,"HISTORY")
            self.assertTrue(p["needs_reviewed_causal_link"])
            self.assertEqual(p["layout"],"EXISTING")
    def test_plain_brief(self):
        self.assertEqual(response_plan("Tom tat ngan gon về Huế","CULTURE")["depth"],"BRIEF")
    def test_mixed_focus_and_gap(self):
        q="Kien truc Huế có điểm nào de bi hieu sai?"
        self.assertEqual(question_focus(q,"ARCHITECTURE")["focus"],"MISCONCEPTION")
        self.assertTrue(explicit_focus_gap(q,"ARCHITECTURE"))
    def test_article_not_spoken(self):
        self.assertEqual(guide_output_format("Soan bai viet thuyet minh về Huế"),"ARTICLE")
        self.assertEqual(guide_output_format("Viet bai thuyet minh về Huế"),"SPOKEN")
    def test_accented_homograph_and_word_boundaries(self):
        self.assertFalse(request_phrase("tái sao","tại sao"))
        self.assertFalse(request_phrase("pha phan tichhop","phân tích"))
        self.assertFalse(request_phrase("tìm hiểu giá trì","giá trị"))
    def test_unicode_normalization(self):
        self.assertTrue(request_phrase(unicodedata.normalize("NFD","Thuyết minh"),"thuyết minh"))
    def test_no_automatic_publication(self):
        self.assertFalse(response_plan("phan tich Huế","HISTORY")["publication_authorized"])
if __name__=="__main__":
    unittest.main()
