"""Search-only identity regressions. A destination highlight can be a category."""
import unittest

from coverage_registry import RECOGNIZED_PLACES, _norm
from destination_catalog import DESTINATIONS
from knowledge_recognition import recognize


class DestinationCatalogScopeTests(unittest.TestCase):
    def ids(self, query):
        return [e["entity_id"] for e in recognize(query)["entities"]]

    def test_catalog_identity_survives_other_destinations_highlights(self):
        for row in DESTINATIONS:
            for label in (row["name"], *row.get("aliases", ())):
                with self.subTest(label=label):
                    entry = RECOGNIZED_PLACES[_norm(label)]
                    self.assertEqual(entry["kind"], "destination")
                    self.assertEqual(entry["catalog"]["slug"], row["slug"])
            self.assertEqual(self.ids(row["name"]), ["dst:" + row["slug"]])

    def test_city_bay_and_site_have_independent_ids(self):
        self.assertEqual(self.ids("Từ Nha Trang đến Đà Lạt bao xa?"), ["dst:nha-trang", "dst:da-lat"])
        self.assertEqual(self.ids("Vịnh Nha Trang"), ["rec:56245b16fa03066b6565"])
        self.assertEqual(self.ids("Tháp Bà Ponagar"), ["dst:nha-trang-ponagar"])
        city = recognize("Nha Trang")["entities"][0]
        self.assertEqual(city["admin_code"], "56")
        self.assertNotIn("parent_destination", city)
        for name, identity in (("Tràng An", "rec:31276d8c0860d96fe2e0"),
                               ("Đại Nội", "rec:9bad9466d2598e90ec43"),
                               ("Ngũ Hành Sơn", "rec:08d30c528b4011021a05")):
            self.assertEqual(self.ids(name), [identity])

    def test_fishing_village_category_is_not_a_single_landmark(self):
        self.assertIn("Làng chài", RECOGNIZED_PLACES["phú quốc"]["catalog"]["highlights"])
        self.assertNotIn("làng chài", RECOGNIZED_PLACES)
        self.assertFalse(self.ids("Làng chài"))
        for query, destination in (("Làng chài nào ở Đà Nẵng?", "dst:da-nang"),
                                   ("Lang chai nao o Da Nang?", "dst:da-nang"),
                                   ("Lang chài nào ở Đà Nẵng?", "dst:da-nang"),
                                   ("Những làng chài đẹp ở Đà Nẵng", "dst:da-nang"),
                                   ("Làng chài nổi tiếng của Đà Nẵng", "dst:da-nang"),
                                   ("Làng chài tiêu biểu ở Đà Nẵng", "dst:da-nang"),
                                   ("Các làng chài lâu đời ở Đà Nẵng", "dst:da-nang"),
                                   ("Lang chai cua Da Nang", "dst:da-nang"),
                                   ("Làng chài ở Phú Quốc", "dst:phu-quoc"),
                                   ("Ở Hạ Long có những làng chài nào?", "dst:ha-long")):
            with self.subTest(query=query):
                self.assertEqual(self.ids(query), [destination])
                self.assertFalse(recognize(query)["unresolved_specific"])

    def test_fishing_villages_use_the_complete_name_only(self):
        for name, context, village_id, place_id in (
            ("Làng chài Mân Thái", "tại Đà Nẵng", "poi:man-thai-fishing-village", "dst:da-nang"),
            ("Làng chài Cửa Vạn", "trên vịnh Hạ Long", "poi:cua-van-fishing-village",
             recognize("Vịnh Hạ Long")["entities"][0]["entity_id"]),
        ):
            for q in (name, name.lower()):
                with self.subTest(name=q):
                    result = recognize(q + " " + context)
                    self.assertEqual([e["entity_id"] for e in result["entities"]], [village_id, place_id])
                    site = result["entities"][0]
                    self.assertEqual(site["recognition_status"], "NAME_REFERENCE")
                    self.assertFalse(site.get("admin_code") or site.get("province") or site.get("catalog"))
                    self.assertEqual(result["mention_spans"][0]["end"], 4)
                    self.assertNotIn(village_id, self.ids(name.split(" ", 2)[2]))
        self.assertEqual(self.ids("Lang chai Man Thai"), ["poi:man-thai-fishing-village"])
        self.assertEqual(self.ids("Lang chai Cua Van"), ["poi:cua-van-fishing-village"])

    def test_unindexed_village_cannot_be_answered_as_parent_city(self):
        from answer_recovery import coastal_community_target
        for village in ("Bến Mẫu", "Thọ Quang", "Cửa Mẫu", "Thành Công", "Cửa Đại", "Nam Ô"):
            with self.subTest(village=village):
                q = f"Làng chài {village} tại Đà Nẵng"
                result = recognize(q)
                self.assertTrue(result["unresolved_specific"])
                self.assertIsNone(coastal_community_target(q, result))
        self.assertTrue(recognize("Lang chai Cua Mau tai Da Nang")["unresolved_specific"])
        q = "Làng chài nào ở Đà Nẵng?"
        self.assertEqual(coastal_community_target(q, recognize(q))["entity_id"], "dst:da-nang")
