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
