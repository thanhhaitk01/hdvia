import unittest
from phase2_source_content_triage import PROVINCES, TOPICS, canonical_scope, classify_page, official_links, scan

def fixture():
    rows=[]
    for p in PROVINCES:
        for t in TOPICS:
            if len(rows)==638: break
            rows.append({"cell_id":f"adm:{p}:topic:{t}","province":PROVINCES[p],"topic":TOPICS[t],
              "verified":False,"publication_authorized":False,"status":"LEADS_FOUND","leads":[
              {"pageid":123,"url":"https://vi.wikipedia.org/wiki/Test","verified":False,"publication_authorized":False}]})
        if len(rows)==638:break
    return {"planned":638,"verified_facts":0,"publication_authorized":False,"rows":rows}

class MockProvider:
    def __init__(self, good=True):
        self.good=good
        self.calls=0
    def get(self,path,params,timeout):
        self.calls+=1
        if not self.good: return {"ok":False,"error":"429"}
        return {"ok":True,"data":{"query":{"pages":[{
            "pageid":123,"ns":0,"title":"Hà Nội","lastrevid":456,
            "extract":"Hà Nội có vị trí địa lý ở miền Bắc. "+("Thông tin minh họa cho kiểm thử. "*5),
            "extlinks":[{"url":"https://hanoi.gov.vn/example"},{"url":"https://hanoi.gov.vn.example/invalid"}]
        }]}}}

class ContentTriageTests(unittest.TestCase):
    def test_scope(self):
        row=fixture()["rows"][0]
        self.assertEqual(canonical_scope(row),"01")
        row["province"]="Đà Nẵng"
        with self.assertRaises(ValueError):canonical_scope(row)
    def test_exact_page_identity_and_disambiguation(self):
        row=fixture()["rows"][0]
        self.assertEqual(classify_page(row,"01",{"pageid":124},123),"PAGE_ID_UNRESOLVED")
        self.assertEqual(classify_page(row,"01",{"pageid":123,"ns":0,"pageprops":{"disambiguation":""}},123),"NOT_UNAMBIGUOUS_ARTICLE")
    def test_official_domain_is_only_lead(self):
        self.assertEqual(official_links({"extlinks":[{"url":"https://hanoi.gov.vn/example"},{"url":"https://gov.vn.evil.example/a"},{"url":"https://user:password@hanoi.gov.vn/a"},{"url":"http://hanoi.gov.vn/a"}]}),["https://hanoi.gov.vn/example"])
    def test_batch_dedup_and_no_promotion(self):
        provider=MockProvider()
        result=scan(fixture(),provider)
        self.assertEqual(provider.calls,1)
        self.assertEqual(result["planned_cells"],638)
        self.assertEqual(result["unique_pageids"],1)
        self.assertEqual(result["verified_facts"],0)
        self.assertEqual(result["formal_acceptance"],"LOCKED")
        self.assertEqual(result["official_reference_leads"],1)
        self.assertTrue(all(x["independent_source_families"]<=1 and not x["verified"] for x in result["rows"]))
        self.assertNotIn("extract",result["page_metadata"][0])
        self.assertEqual(result["rows"][0]["state"],"INTRO_RELEVANCE_REVIEWED")
    def test_rate_limit_stops(self):
        provider=MockProvider(False)
        result=scan(fixture(),provider)
        self.assertEqual(provider.calls,1)
        self.assertEqual(result["stop_reason"],"PROVIDER_LIMIT_OR_FAILURE")
        self.assertEqual(result["unresolved_pageids"],1)
        self.assertEqual(result["verified_facts"],0)

if __name__=="__main__":
    unittest.main()
