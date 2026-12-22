import os
from unittest import TestCase
from unittest.mock import patch
from guide_language import extra_topic, ready
from knowledge_recognition import recognize


@patch.dict(os.environ, HDVIA_AUTOMATION_STOP="0")
class Language(TestCase):
    def test_topics(self):
        self.assertTrue(ready())
        for q,t in (("ls","09"),("phog tục","18"),("ăn chi","26"),("kieu nha","27")):
            self.assertIn("topic:"+t,recognize(q+" ở Huế")["topics"])

    def test_keep_baseline(self):
        for q in ("giá vé","thời tiết","chỉ đường","đặt bàn","mưa","cấp cứu","dị ứng","đừng","không"):
            self.assertIsNone(extra_topic(q+" ăn chi zzsubjectboundaryzz"))
        self.assertIsNone(extra_topic("lịch sử và món ngon zzsubjectboundaryzz"))
        with patch.dict(os.environ, HDVIA_AUTOMATION_STOP="1"):
            self.assertFalse(ready())
            self.assertIsNone(extra_topic("ăn chi zzsubjectboundaryzz"))
        with patch("guide_language.models",side_effect=ValueError):
            self.assertFalse(ready())
            self.assertEqual(recognize("ăn chi ở Huế")["purpose"],"LOOKUP")

    def test_canonical(self):
        from guide_language import canonical
        self.assertEqual(canonical("ăn chi ở Đà Nẵng"),"ẩm thực ở Đà Nẵng")
        for q in ("ăn chi ở Huế và Hà Nội", "giá vé ở Huế", "ăn chi", "đừng nói về món ngon ở Huế"):
            self.assertEqual(canonical(q), q)
