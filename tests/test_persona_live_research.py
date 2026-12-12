import unittest
from qa.persona_live_research import discover,MAX_CALLS
from province_data import PROVINCES_CURRENT

class PersonaLiveResearchTests(unittest.TestCase):
    def case(self):
        p=PROVINCES_CURRENT[0]
        return {"case_id":"qa-case","role":"GUIDE","subject":p["name"],
                "province_code":str(p["code"]),"domain":"HISTORY","question":"Lịch sử "+p["name"]}
    def test_reference_search_and_read_are_not_verification(self):
        class Provider:
            def get(self,path,params,**kw):
                assert path=="/w/api.php" and params["maxlag"]==5
                assert kw=={"timeout":6,"max_attempts":1,"follow_redirects":False}
                if "list" in params:
                    return {"ok":True,"data":{"query":{"search":[{"pageid":123,"title":"Điểm mẫu"}]}}}
                return {"ok":True,"data":{"query":{"pages":{"123":{"pageid":123,"title":"Điểm mẫu","lastrevid":4,"extract":"Lịch sử mẫu"}}}}}
        result=discover([self.case()],Provider())
        self.assertEqual(result["request_count"],2)
        self.assertEqual(result["read_cases"],1)
        self.assertFalse(result["cases"][0]["verified"])
        self.assertEqual(result["published_claims"],0)
        self.assertNotIn("extract",result["cases"][0]["read"])
    def test_stop_on_rate_limit(self):
        class Provider:
            def get(self,*args,**kwargs):
                return {"ok":False,"status_code":429,"failure_class":"RATE_LIMIT"}
        result=discover([self.case()]*6,Provider())
        self.assertEqual(result["request_count"],1)
        self.assertTrue(result["stopped_for_provider"])

if __name__=="__main__":
    unittest.main()
