import unittest
from qa.persona_structured_references import summarize_entity,review_url,collect_structured_references

class StructuredReferenceTests(unittest.TestCase):
    def test_exact_link_and_reference_are_not_verification(self):
        url="https://whc.unesco.org/en/list/678"
        record={"id":"Q1","lastrevid":10,"sitelinks":{"viwiki":{"title":"Huế"}},
                "claims":{"P31":[{"id":"Q1$fixture","rank":"normal","mainsnak":{"property":"P31","snaktype":"value"},
                                   "references":[{"snaks":{"P854":[{"datavalue":{"value":url}}]}}]}]}}
        read={"wikidata_id":"Q1","title":"Huế"}
        row=summarize_entity(record,read,{"whc.unesco.org"})
        self.assertEqual(row["authority_reference_urls"],[url])
        self.assertFalse(row["identity_verified"])
        self.assertFalse(row["independent_of_wikipedia"])
        self.assertFalse(row["claim_verified"])
        self.assertIsNone(summarize_entity(record,dict(read,title="Huế cũ"),{"whc.unesco.org"}))
    def test_reference_url_boundary(self):
        for url in ("http://whc.unesco.org/en/list/678","https://whc.unesco.org.evil.example/x","https://name@whc.unesco.org/x","https://whc.unesco.org/x/../y","https://whc.unesco.org/x?token=secret"):
            self.assertIsNone(review_url(url,{"whc.unesco.org"}))
    def test_malformed_nested_records_fail_closed(self):
        read={"wikidata_id":"Q1","title":"Huế"}
        record={"id":"Q1","lastrevid":1,"sitelinks":[]}
        self.assertIsNone(summarize_entity(record,read,set()))
        record["sitelinks"]={"viwiki":{"title":"Huế"}}
        record["claims"]={"P31":[{"mainsnak":[]},{"mainsnak":{"property":"P31","snaktype":"value"},"references":{}}]}
        row=summarize_entity(record,read,set())
        self.assertEqual(row["authority_reference_urls"],[])
        self.assertFalse(row["claim_verified"])
    def test_single_batch_and_no_cross_family_promotion(self):
        class Provider:
            calls=0
            def get(self,path,params,**kwargs):
                self.calls+=1
                assert path=="/w/api.php"
                assert params["ids"]=="Q1|Q2"
                assert kwargs["max_attempts"]==1
                assert kwargs["follow_redirects"] is False
                return {"ok":True,"status_code":200,"data":{"entities":{
                    "Q1":{"id":"Q1","lastrevid":1,"sitelinks":{"viwiki":{"title":"Huế"}}},
                    "Q2":{"id":"Q2","lastrevid":2,"sitelinks":{"viwiki":{"title":"Hà Nội"}}}}}}
        provider=Provider()
        cases=[{"case_id":str(i),"status":"HOLD_IDENTITY_AND_FULL_EVIDENCE_REVIEW","read":{"wikidata_id":qid,"title":title,"revision":1}}
               for i,(qid,title) in enumerate([("Q1","Huế"),("Q2","Hà Nội"),("Q1","Huế cũ")])]
        result=collect_structured_references({"cases":cases},provider)
        self.assertEqual(provider.calls,1)
        self.assertEqual(result["structured_cases"],2)
        self.assertEqual(result["source_family_count"],1)
        self.assertEqual(result["verified_claims"],0)
        self.assertNotIn("structured_reference",cases[2])
    def test_missing_topic_section_can_discover_but_never_verify(self):
        class Provider:
            calls=0
            def get(self,path,params,**kwargs):
                self.calls+=1
                assert params["ids"]=="Q1"
                return {"ok":True,"status_code":200,"data":{"entities":{
                    "Q1":{"id":"Q1","lastrevid":3,"sitelinks":{"viwiki":{"title":"Huế"}}}}}}
        base={"case_id":"valid","status":"HOLD_TOPIC_SECTION_MISSING",
              "read":{"wikidata_id":"Q1","title":"Huế","revision":2}}
        cases=[base,
               dict(base,case_id="scope",status="HOLD_SCOPE_OR_REVISION_UNRESOLVED"),
               dict(base,case_id="disambig",read=dict(base["read"],wikidata_id="Q2",disambiguation=True)),
               dict(base,case_id="badrev",read=dict(base["read"],wikidata_id="Q3",revision=True)),
               dict(base,case_id="norev",read={"wikidata_id":"Q4","title":"Huế"}),
               dict(base,case_id="malformed",read=[])]
        provider=Provider()
        result=collect_structured_references({"cases":cases},provider)
        self.assertEqual(provider.calls,1)
        self.assertEqual(result["structured_cases"],1)
        self.assertFalse(base["structured_reference"]["identity_verified"])
        self.assertFalse(base["structured_reference"]["claim_verified"])
        self.assertEqual(result["verified_claims"],0)
        self.assertEqual(result["published_claims"],0)
        for row in cases[1:]:
            self.assertNotIn("structured_reference",row)
    def test_stop_is_respected(self):
        class Never:
            def get(self,*args,**kwargs):
                raise AssertionError("Must not call provider")
        result=collect_structured_references({"stopped_for_provider":True},Never())
        self.assertEqual(result["request_count"],0)
    def test_same_family_no_false_corroboration(self):
        from source_independence_engine import SourceIndependenceEngine
        stats=SourceIndependenceEngine().assess([{"source":"wikipedia"},{"source":"wikidata"}])
        self.assertEqual(stats["independent_source_families"],1)
        self.assertFalse(stats["independent_sources"])

if __name__=="__main__":
    unittest.main()
