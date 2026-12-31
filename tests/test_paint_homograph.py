"""Synthetic regression checks for accent folding a paint term into a toponym."""
import unittest
import unicodedata

from knowledge_recognition import normalize, recognize


def mentions(query):
    return [(m["entity_id"], m["start"], m["end"]) for m in recognize(query)["mention_spans"]]


class PaintHomograph(unittest.TestCase):
    def test_plain_paint_phrase_preserves_other_places_and_offsets(self):
        accented = "Hai màu sơn trên cầu Gỗ Mộc có ý nghĩa gì ở Thanh Hóa?"
        expected = mentions(accented)
        self.assertEqual(len(expected), 1)
        self.assertEqual(expected[0][1:], (12, 14))
        for query in [normalize(accented, fold=True), unicodedata.normalize("NFD", accented)]:
            with self.subTest(query=query):
                self.assertEqual(mentions(query), expected)

    def test_keep_explicit_name_and_separate_mentions(self):
        name = "Mẫu Sơn"
        actual, = mentions(name)
        plain = normalize(name, fold=True)
        for query, offset in [
            (plain, 0),
            ("Hai Mẫu Sơn trên cầu Gỗ Mộc có ý nghĩa gì ở Thanh Hóa?", 1),
            ("Tu mau son den Thanh Hoa bao xa?", 1),
            ("Dinh mau son tren ban do o dau?", 1),
            ("Thanh Hoa va mau son khac nhau o diem nao?", 3),
            ("Hai, mau son tren cau truyen hinh tu Lang Son dang mua a?", 1),
            ("Hai mau son tren cau truyen hinh mua dong", 1),
            ("Hai mau son, tren cau Go Moc", 1),
            ("Hai mau son tren ban do", 1),
            ("Hai mau son tren cau Go Moc o mau son co y nghia gi?", 8),
            ("Tai mau son, hai mau son tren cau Go Moc khac nhau ra sao?", 1),
        ]:
            with self.subTest(query=query):
                self.assertIn((actual[0], offset, offset + 2), mentions(query))

    def test_context_is_local_and_requires_a_surface(self):
        for query in ("Ba mau son tren tuong o Hue", "Cac mau son tren mai nha o Hue",
                      "2 mau son tren cot go o Hue"):
            with self.subTest(query=query):
                self.assertEqual([e["name"] for e in recognize(query)["entities"]], ["Huế"])


if __name__ == "__main__":
    unittest.main()
