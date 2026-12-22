from unittest import TestCase
from unittest.mock import patch
import os
import national_practice as n
from knowledge_recognition import recognize


class National(TestCase):
    def test_curriculum(self):
        rows = list(n.examples())
        self.assertEqual(len(rows), 10000)
        self.assertEqual(len(set(q for _,_,q in rows)), 10000)
        for i in range(6):
            self.assertTrue(all(any(name in q for j,_,q in rows if j==i) for name in n.NAMES))

    @patch.dict(os.environ, HDVIA_AUTOMATION_STOP="0")
    def test_routing(self):
        self.assertEqual(min(n.evaluate(n.active()).values()),34)
        for label in n.TOPICS:
            cue = n.FRAMES[label][0]
            self.assertIn(label,recognize(cue+" Hà Nội")["topics"])
            for s in ("không ", "giá vé ", "thời tiết ", "lịch trình "):
                self.assertIsNone(n.fallback(s+cue+" zzsubjectboundaryzz"))
        with patch.object(n,"train",side_effect=RuntimeError):
            self.assertIsNone(n.fallback("dấu mốc xưa zzsubjectboundaryzz"))

    @patch.dict(os.environ, HDVIA_AUTOMATION_STOP="1")
    def test_stop(self):
        self.assertFalse(n.active())
