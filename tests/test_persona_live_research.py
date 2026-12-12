import unittest
from qa.persona_live_research import discover,MAX_CALLS
from province_data import PROVINCES_CURRENT

class PersonaLiveResearchTests(unittest.TestCase):
    def case(self):
        p=PROVINCES_CURRENT[0]
        return {"case_id":"qa-case","role":"GUIDE","subject":p["name"],
                "province_code":str(p["code"]),"domain":"HISTORY","question":"Lịch sử "+p["name"]}
    def test_reference_search_and_read_are_not_verification(self):
        subject=self.case()["subject"]
        class Provider:
            def get(self,path,params,**kw):
                assert path=="/w/api.php" and params["maxlag"]==5
                assert kw=={"timeout":6,"max_attempts":1,"follow_redirects":False}
                if "list" in params:
                    return {"ok":True,"data":{"query":{"search":[{"pageid":123,"title":subject}]}}}
                assert params["ellimit"]==50
                assert "extlinks" in params["prop"]
                return {"ok":True,"data":{"query":{"pages":{"123":{"pageid":123,"title":subject,"lastrevid":4,"extract":"Lịch sử mẫu","extlinks":[{"*":"https://dsvh.gov.vn/test-reference"},{"*":"https://evil.example/test"},{"*":"https://dsvh.gov.vn/test?token=secret"}]}}}}}
        result=discover([self.case()],Provider())
        self.assertEqual(result["request_count"],2)
        self.assertEqual(result["read_cases"],1)
        self.assertFalse(result["cases"][0]["verified"])
        self.assertEqual(result["published_claims"],0)
        self.assertNotIn("extract",result["cases"][0]["read"])
        self.assertEqual(result["cases"][0]["read"]["authority_reference_urls"],["https://dsvh.gov.vn/test-reference"])
        self.assertEqual(result["article_authority_lead_cases"],1)
    def test_reject_old_city_and_unrelated_search_results(self):
        from qa.persona_live_research import select_references
        rows=[{"pageid":866,"title":"Huế (thành phố thuộc tỉnh)"},
              {"pageid":11244,"title":"Huế"},
              {"pageid":83560,"title":"Thành phố (Việt Nam)"}]
        self.assertEqual([r["pageid"] for r in select_references(rows,{"subject":"Thành phố Huế","domain":"TOURISM"})],[11244])
        rows=[{"pageid":81326,"title":"Lạng Sơn (thành phố)"},
              {"pageid":361331,"title":"Trận Lạng Sơn (1885)"},
              {"pageid":19802827,"title":"Công viên địa chất Lạng Sơn"}]
        self.assertEqual(select_references(rows,{"subject":"Tỉnh Lạng Sơn","domain":"NATURE"}),[])
    def test_section_review_not_intro_keyword(self):
        from qa.persona_live_research import section_signals
        text="Lịch sử được nhắc trong giới thiệu.\n== Địa lý ==\nĐây là nội dung mẫu về địa lý, không phải lịch sử.\n== Lịch sử ==\nNội dung mẫu có đủ độ dài để được đưa vào hàng đợi kiểm tra chuyên đề.\n== Văn hóa ==\nNội dung mẫu khác."
        rows=section_signals(text,"HISTORY")
        self.assertEqual([r["heading"] for r in rows],["Lịch sử"])
        self.assertEqual(rows[0]["review_status"],"SECTION_CANDIDATE_ONLY")
        self.assertNotIn("body",rows[0])
        self.assertEqual(section_signals("Lịch sử được nhắc trong giới thiệu.","HISTORY"),[])
    def test_research_selection_updates_domain_priority_each_pick(self):
        from qa.persona_live_research import choose_diverse
        rows=[{"case_id":str(i),"province_code":p,"domain":d}
              for i,p,d in [(1,"01","HISTORY"),(2,"02","HISTORY"),
                            (3,"03","FOOD"),(4,"04","CULTURE"),
                            (5,"01","NATURE"),(6,"05","GEOGRAPHY")]]
        places=set();domains=set()
        self.assertEqual([r["case_id"] for r in choose_diverse(rows,places,domains,3)],["1","3","4"])
        self.assertEqual([r["case_id"] for r in choose_diverse(rows,places,domains,3)],["6","2"])
        self.assertEqual(len(places),5)
        self.assertEqual(choose_diverse(rows,places,domains,3),[])

    def test_stop_on_rate_limit(self):
        class Provider:
            def get(self,*args,**kwargs):
                return {"ok":False,"status_code":429,"failure_class":"RATE_LIMIT"}
        result=discover([self.case()]*6,Provider())
        self.assertEqual(result["request_count"],1)
        self.assertTrue(result["stopped_for_provider"])

if __name__=="__main__":
    unittest.main()
