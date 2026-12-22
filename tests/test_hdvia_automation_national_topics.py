import unittest
from knowledge_recognition import recognize, deep_facets
from knowledge_cognition import _facets


class NationalTopicRouting(unittest.TestCase):
    def test_categories(self):
        for q,place,topic in (("Vườn quốc gia ở Huế", "Huế", "topic:08"),
                              ("Vườn hoa tại Hà Nội", "Hà Nội", "topic:37"),
                              ("Lịch sử gìn giữ hòa bình ở Huế", "Huế", "topic:34")):
            result = recognize(q)
            self.assertEqual([m["name"] for m in result["entities"]], [place])
            self.assertIn(topic, result["topics"])

    def test_place_names(self):
        self.assertEqual([m["name"] for m in recognize("Từ Hòa Bình đến Hà Nội")["entities"]],
                         ["Hòa Bình", "Hà Nội"])

    def test_enabled_titles(self):
        for row in deep_facets():
            if row["routing"] == "EXACT_NEW":
                q = "Giới thiệu " + row["label"].lower() + " ở Huế."
                self.assertIn(row["id"], _facets(q), q)
                self.assertIn(row["parent_topic_id"], recognize(q)["topics"], q)

    def test_nested_overview(self):
        label = "Trận đánh và xung đột trong sử liệu (tổng quan)"
        self.assertNotIn("overview", _facets(label))
        self.assertIn("overview", _facets("Tổng quan và " + label))
