import unittest
from unittest.mock import patch
from knowledge_cognition import plan_query, synthesize
from knowledge_synthesis import render_sections


class RichOverviewResponseTests(unittest.TestCase):
    def setUp(self):
        self.entity={"entity_id":"qa:place","name":"Địa danh mẫu",
                     "entity_type":"DESTINATION","is_geographic":True,
                     "catalog":{"overview":"Tổng quan mẫu","history":"Lịch sử mẫu",
                                "culture":"Văn hóa mẫu","food":"Ẩm thực mẫu",
                                "highlights":["Điểm mẫu"]}}
        self.rec={"entities":[self.entity],"purpose":"LOOKUP",
                  "mention_spans":[{"start":3,"end":6}],
                  "ambiguities":[],"unresolved_specific":False}

    def test_broad_request_expands_actual_facets_and_keeps_reference_status(self):
        with patch("knowledge_cognition._typed_index",return_value=(frozenset(),{})):
            plan=plan_query("Giới thiệu về Địa danh mẫu",self.rec,"DESTINATION")
            self.assertTrue(plan["rich_overview"])
            self.assertEqual(len(plan["jobs"]),6)
            result=synthesize(plan)
        self.assertEqual(result["data_status"],"REFERENCE")
        for value in ("Tổng quan mẫu","Lịch sử mẫu","Văn hóa mẫu","Ẩm thực mẫu","Điểm mẫu"):
            self.assertIn(value,result["answer"])
        self.assertTrue(all(e["status"]=="REFERENCE" for e in result["knowledge_evidence"]))
        self.assertFalse(result["cognition"]["complete"])
        self.assertIn("chưa đủ thông tin",result["answer"])

    def test_narrow_and_live_questions_do_not_expand(self):
        queries=[("Giới thiệu về Địa danh mẫu ngắn gọn","DESTINATION"),
                 ("Giới thiệu về Địa danh mẫu năm 2026","DESTINATION"),
                 ("Giới thiệu về Địa danh mẫu và giá vé","PRICE"),
                 ("Giới thiệu về Địa danh mẫu","WEATHER")]
        with patch("knowledge_cognition._typed_index",return_value=(frozenset(),{})):
            for question,intent in queries:
                with self.subTest(question=question,intent=intent):
                    plan=plan_query(question,self.rec,intent)
                    self.assertFalse((plan or {}).get("rich_overview",False))

    def test_paragraphs_dedupe_without_rewriting_numbers(self):
        fact={"value":"Dữ kiện mẫu năm 1999.","event_year":1999}
        sections=[{"entity_id":"qa:place","subject":"Địa danh mẫu","facet":facet,
                   "label":label,"facts":[fact]}
                  for facet,label in [("overview","Tổng quan"),("topic:09","Lịch sử")]]
        lines=render_sections({"action":"LOOKUP","rich_overview":True},sections)
        self.assertEqual(sum("Dữ kiện mẫu năm 1999." in line for line in lines),1)
        self.assertIn("1999: Dữ kiện mẫu năm 1999.","\n".join(lines))


if __name__=="__main__":
    unittest.main()
