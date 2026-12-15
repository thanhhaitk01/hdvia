import unittest
from copy import deepcopy
from response_structure import (build_response_structure, can_render,
    document_plan, realise_document, editorial_review)
from knowledge_synthesis import render_sections

def plan(q="Phân tích chi tiết lịch sử và văn hóa"):
    return {"action":"LOOKUP","scope_mode":"SHARED",
            "response_structure":build_response_structure(q,"HISTORY")}

def facts():
    return [{"entity_id":"qa:a","subject":"Địa danh mẫu","facet":"topic:09","label":"Lịch sử",
             "facts":[{"value":"Mốc sau.","event_year":1902,"slot":"b"},
                      {"value":"Năm 1901, mốc trước.","event_year":1901,"slot":"a"}]},
            {"entity_id":"qa:a","subject":"Địa danh mẫu","facet":"topic:18","label":"Văn hóa",
             "facts":[{"value":"Dữ kiện văn hóa mẫu.","event_year":None,"slot":"c"}]}]

class ResponseStructureTests(unittest.TestCase):
    def test_actual_render_path_and_chronology(self):
        a="\n".join(render_sections(plan(),facts()))
        self.assertIn("Lịch sử:\nNăm 1901, mốc trước. 1902: Mốc sau.",a)
        self.assertIn("Văn hóa:\nDữ kiện văn hóa mẫu.",a)
        self.assertEqual(a.count("1901"),1)
    def test_immutable(self):
        s=facts(); original=deepcopy(s)
        render_sections(plan(),s)
        self.assertEqual(s,original)
    def test_direct_preserved(self):
        self.assertFalse(can_render(plan("Lịch sử là gì?"),facts()))
    def test_causal_not_rewritten(self):
        self.assertFalse(can_render(plan("Vì sao có lịch sử này?"),facts()))
    def test_comparison_preserved(self):
        p=plan();p["action"]="COMPARE"
        self.assertFalse(can_render(p,facts()))
    def test_multi_subject_preserved(self):
        s=facts();s[1]["entity_id"]="qa:b"
        self.assertFalse(can_render(plan(),s))
    def test_explicit_time_preserved(self):
        p=plan();p["year"]="1901"
        self.assertFalse(can_render(p,facts()))
    def test_exclusion_preserved(self):
        p=plan();p["excluded_topics"]=["topic:27"]
        self.assertFalse(can_render(p,facts()))
    def test_no_merge_different_slots(self):
        s=facts();s[0]["facts"]=[{"value":"Cùng chữ.","event_year":1901,"slot":x} for x in ("a","b")]
        a="\n".join(realise_document(document_plan(s)))
        self.assertEqual(a.count("Cùng chữ."),2)
    def test_no_fact_truncation(self):
        s=facts();v=" ".join(["mẫu"]*180)+"."
        s[0]["facts"][0]["value"]=v
        a="\n".join(render_sections(plan(),s))
        self.assertIn(v,a)
        r=editorial_review(a.splitlines(),plan())
        self.assertIn("REVIEW_LONG_PARAGRAPH",r["flags"])
        self.assertFalse(r["semantic_verified"])
        self.assertFalse(r["grammar_verified"])
    def test_empty_facet_fallback(self):
        s=facts();s[0]["facts"]=[]
        self.assertFalse(can_render(plan(),s))
    def test_clause_scope_fallback(self):
        p=plan();p["scope_mode"]="CLAUSE"
        self.assertFalse(can_render(p,facts()))
    def test_missing_semantic_certificate(self):
        r=editorial_review(["Một đoạn văn có dữ kiện."],plan())
        self.assertFalse(r["publication_authorized"])

if __name__=="__main__":
    unittest.main()


class UnboundedScopedRenderingTests(unittest.TestCase):
    def test_large_detailed_answer_keeps_full_scope(self):
        s=facts()
        s[0]["facts"]=[{"value":"Dữ kiện số "+str(i)+".","event_year":1900+i,"slot":str(i)}
                       for i in range(110)]
        self.assertTrue(can_render(plan(),s))
        text="\n".join(render_sections(plan(),s))
        for i in range(110):
            self.assertIn("Dữ kiện số "+str(i)+".",text)

    def test_existing_year_is_not_prefixed_twice(self):
        s=facts()
        text="\n".join(render_sections(plan("Lịch sử?"),s))
        self.assertIn("Năm 1901, mốc trước.",text)
        self.assertNotIn("1901: Năm 1901",text)
