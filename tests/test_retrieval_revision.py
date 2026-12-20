"""Revision-aware retrieval: do not retain removed or superseded file entries."""
import json
import os
import unittest
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest.mock import patch
import knowledge_layer as k

def write(path, value):
    temp=path.with_suffix(".tmp")
    temp.write_text(json.dumps(value,ensure_ascii=False),encoding="utf-8")
    os.replace(temp,path)

def item(id,text):
    return {"id":id,"title":"Điểm mẫu","destination":"Điểm mẫu",
            "category":"Lịch sử","summary":text,"content":text,
            "status":"VERIFIED","keywords":["điểm mẫu"]}

class RetrievalRevisionTests(unittest.TestCase):
    def setUp(self):
        self.temp=TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root=Path(self.temp.name)
        self.base=root/"base.json"
        self.ref=root/"references.json"
        self.patches=[
            patch.object(k,"KNOWLEDGE_FILE",str(self.base)),
            patch.object(k,"WAREHOUSE_KPD_FILE",str(self.ref)),
            patch.object(k,"_public_revisions",return_value=("seed","ledger")),
            patch.object(k,"_load_verified_knowledge_revision",return_value=()),
            patch.object(k,"catalog_entries",return_value=[])]
        for p in self.patches:
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(self.clear)
        self.clear()
        write(self.base,{"entries":[item("old","Dữ kiện cũ.")]})
        write(self.ref,{"records":[]})
    def clear(self):
        for fn in (k.load_knowledge,k.load_reference_warehouse,k._knowledge_index,
                   k._search_knowledge_cached,k._exact_place_claims):
            fn.cache_clear()
    def test_exact_lookup_and_search_refresh_after_atomic_replacement(self):
        self.assertEqual([x["id"] for x in k.exact_place_claims(["Điểm mẫu"])],["old"])
        self.assertEqual([x["id"] for x in k.search_knowledge("Điểm mẫu",1)],["old"])
        write(self.base,{"entries":[item("new","Dữ kiện mới.")]})
        self.assertEqual([x["id"] for x in k.exact_place_claims(["Điểm mẫu"])],["new"])
        self.assertEqual([x["id"] for x in k.search_knowledge("Điểm mẫu",1)],["new"])
    def test_reference_refresh_keeps_reference_status(self):
        r={**item("ref-a","Tư liệu tham khảo."),"status":"REFERENCE",
           "source_type":"editorial_reference"}
        write(self.ref,{"records":[r]})
        self.assertEqual(k.load_reference_warehouse()[0]["id"],"ref-a")
        self.assertIn("ref-a",[x["id"] for x in k.search_knowledge("Điểm mẫu",3)])
        write(self.ref,{"records":[{**r,"id":"ref-b"}]})
        self.assertEqual(k.load_reference_warehouse()[0]["id"],"ref-b")
        self.assertNotIn("ref-a",[x["id"] for x in k.search_knowledge("Điểm mẫu",3)])
        self.assertEqual([x["id"] for x in k.exact_place_claims(["Điểm mẫu"])],["old"])
    def test_legacy_reference_cannot_claim_verified_status(self):
        ref={**item("legacy-ref","QA synthetic unpublished reference"),
             "source_type":"verified_knowledge","publication_authorized":True}
        write(self.ref,{"records":[ref]})
        loaded=k.load_reference_warehouse()[0]
        self.assertEqual(loaded["status"],"REFERENCE")
        self.assertEqual(loaded["source_type"],"editorial_reference")
        self.assertFalse(loaded["publication_authorized"])
        hits=k.search_knowledge("Điểm mẫu",5)
        self.assertIn("legacy-ref",[r["id"] for r in hits])
        self.assertEqual([r["id"] for r in k.exact_place_claims(["Điểm mẫu"])],["old"])
        answer,_=k.answer_from_knowledge("Điểm mẫu",5)
        self.assertNotIn("QA synthetic unpublished reference",answer)
        # Missing source_type and status must also remain references.
        ref.pop("source_type")
        ref.pop("status")
        write(self.ref,{"records":[ref]})
        self.assertEqual(k.load_reference_warehouse()[0]["status"],"REFERENCE")
        self.assertEqual([r["id"] for r in k.exact_place_claims(["Điểm mẫu"])],["old"])

    def test_removed_reference_not_reused(self):
        write(self.ref,{"records":[item("old-reference","Mẫu")]})
        self.assertTrue(k.load_reference_warehouse())
        self.ref.unlink()
        self.assertEqual(k.load_reference_warehouse(),[])
    def test_same_revision_keeps_rank_cache(self):
        a=k._retrieval_revisions()
        k.search_knowledge("Điểm mẫu",1)
        prior=k._search_knowledge_cached.cache_info().hits
        k.search_knowledge("Điểm mẫu",1)
        self.assertEqual(a,k._retrieval_revisions())
        self.assertGreater(k._search_knowledge_cached.cache_info().hits,prior)
    def test_cache_interfaces_still_available(self):
        self.assertTrue(callable(k.load_knowledge.cache_clear))
        self.assertTrue(callable(k.load_reference_warehouse.cache_info))
        self.assertEqual(k._retrieval_revisions()[:2],("seed","ledger"))
if __name__=="__main__":
    unittest.main()


def test_catalog_identity_is_reference_not_published_claim():
    for query in ("Mỹ Sơn","Thành phố Đà Nẵng","Bà Nà Hills"):
        rows=k.catalog_entries(query)
        assert rows
        assert all(row["status"]=="REFERENCE" and
                   row["source_type"]=="catalog_reference" and
                   row["publication_authorized"] is False for row in rows)


def test_exact_and_answer_retrieval_share_explicit_verified_boundary(monkeypatch):
    from conversation_engine import ConversationIntelligenceEngine
    good=item("good","Verified synthetic fixture")
    unsafe=[
        {k:v for k,v in item("missing","Missing status fixture").items() if k!="status"},
        {**item("held","Publication held fixture"),"publication_authorized":False},
        {**item("unpublished","Unpublished fixture"),"publication_status":"NOT_PUBLISHED"},
        {**item("catalog","Catalog fixture"),"source_type":"catalog_reference"},
        {**item("editorial","Editorial fixture"),"source_type":"editorial_reference"},
        {**item("revoked","Revoked fixture"),"status":"REVOKED"},
    ]
    idx=k._KnowledgeIndex((row,set()) for row in [good,*unsafe])
    assert [row["id"] for row in idx.exact_places(["điểm mẫu"])]==["good"]
    monkeypatch.setattr(k,"search_knowledge",lambda *args,**kwargs:[good,*unsafe])
    answer,_=k.answer_from_knowledge("Điểm mẫu",10)
    assert good["summary"] in answer
    assert all(row["summary"] not in answer for row in unsafe)
    engine=ConversationIntelligenceEngine()
    assert engine._source_class(good)=="VERIFIED_SOURCE"
    assert all(engine._source_class(row)!="VERIFIED_SOURCE" for row in unsafe)


def test_shared_authority_does_not_fallback_to_legacy_files(monkeypatch,tmp_path):
    base=tmp_path/"legacy.json"
    ref=tmp_path/"reference.json"
    write(base,{"entries":[item("legacy","QA legacy file fixture")]})
    write(ref,{"records":[item("reference","QA editorial fixture")]})
    monkeypatch.setattr(k,"KNOWLEDGE_FILE",str(base))
    monkeypatch.setattr(k,"WAREHOUSE_KPD_FILE",str(ref))
    monkeypatch.setattr(k,"_public_revisions",lambda:("seed","ledger"))
    monkeypatch.setattr(k,"_load_verified_knowledge_revision",lambda _:())
    monkeypatch.setattr(k,"catalog_entries",lambda _:[])
    monkeypatch.setattr(k,"postgres_enabled",lambda:False)
    assert "legacy" in [r["id"] for r in k.search_knowledge("Điểm mẫu",5)]
    monkeypatch.setattr(k,"postgres_enabled",lambda:True)
    def forbidden():
        raise AssertionError("Shared mode must not read legacy knowledge files")
    monkeypatch.setattr(k,"load_knowledge",forbidden)
    monkeypatch.setattr(k,"load_reference_warehouse",forbidden)
    assert k.search_knowledge("Điểm mẫu",5)==[]
    assert k.exact_place_claims(["Điểm mẫu"])==[]


def test_explicit_legacy_path_cannot_bypass_production_reader(monkeypatch):
    import production_knowledge_reader as reader
    monkeypatch.setattr(reader,"production_read_enabled",lambda:True)
    monkeypatch.setattr(k,"postgres_enabled",lambda:False)
    monkeypatch.setattr(k,"_ledger_revision",lambda:(None,()))
    def forbidden(path):
        raise AssertionError("Production reader must not use an explicit legacy ledger path")
    monkeypatch.setattr(k,"_file_ledger_revision",forbidden)
    assert k.load_current_ledger(path="unused-legacy-fixture.jsonl")==()


def test_shared_authority_search_does_not_displace_verified_with_catalog(monkeypatch):
    approved=item("qa:claim","Synthetic reviewed statement")
    reference={**item("qa:catalog","Synthetic unreviewed catalog"),
               "status":"REFERENCE","source":"HDVIA Destination Catalog",
               "source_type":"catalog_reference","publication_authorized":False}
    monkeypatch.setattr(k,"_search_knowledge_cached",lambda *args:(approved,))
    monkeypatch.setattr(k,"_retrieval_revisions",lambda:("seed","ledger",None,None,"LEGACY_FILE_MODE"))
    monkeypatch.setattr(k,"catalog_entries",lambda _: [reference])
    assert k.search_knowledge("Điểm mẫu",1)==[reference]
    monkeypatch.setattr(k,"_retrieval_revisions",lambda:("seed","ledger",None,None,"SHARED_LEDGER_ONLY"))
    def forbidden(*args):
        raise AssertionError("Shared search must not consult legacy catalog")
    monkeypatch.setattr(k,"catalog_entries",forbidden)
    assert k.search_knowledge("Điểm mẫu",1)==[approved]
    assert k.search_knowledge("Điểm mẫu",2)==[approved]


def test_shared_authority_blocks_direct_catalog_composition(monkeypatch):
    import conversation_engine as conversation
    import knowledge_cognition as cognition
    import knowledge_sync_engine as sync
    import production_knowledge_reader as reader
    monkeypatch.setattr(reader,"production_read_enabled",lambda:False)
    monkeypatch.setattr(k,"postgres_enabled",lambda:False)
    monkeypatch.setattr(cognition,"_typed_index",lambda:((),{}))
    monkeypatch.setattr(sync,"confirm_cognition_selection",lambda *args:True)
    sentinel="QA catalog-only historical statement"
    place={"entity_id":"qa:place","name":"Điểm mẫu","entity_type":"DESTINATION",
           "is_geographic":True,"catalog":{"name":"Điểm mẫu","history":sentinel,
                                            "overview":"QA catalog-only overview"}}
    catalog={**item("qa:catalog",sentinel),"catalog":place["catalog"],
             "source":"HDVIA Destination Catalog","status":"REFERENCE",
             "source_type":"catalog_reference","publication_authorized":False}
    engine=conversation.ConversationIntelligenceEngine()
    faq="những câu hỏi thường gặp về Điểm mẫu dành cho HDV"
    plan={"action":"LOOKUP","topics":["topic:09"],"scope_mode":"EXACT",
          "duration_minutes":None,"jobs":[{"entity":place,"facet":"topic:09",
          "label":"Lịch sử","strict":False}]}
    assert engine._source_class(catalog)=="CURATED_CATALOG"
    assert sentinel in engine._guide_faq_from_catalog(faq,"GUIDE_SCRIPT",["GUIDE_SCRIPT"],[place])["answer"]
    assert sentinel in "\n".join(conversation._catalog_background_lines([place],"HISTORY","")[0])
    assert sentinel in cognition.synthesize(plan)["answer"]
    for shared,production in ((True,False),(False,True)):
        monkeypatch.setattr(k,"postgres_enabled",lambda:shared)
        monkeypatch.setattr(reader,"production_read_enabled",lambda:production)
        assert engine._source_class(catalog)=="EDITORIAL_REFERENCE"
        assert engine._guide_faq_from_catalog(faq,"GUIDE_SCRIPT",["GUIDE_SCRIPT"],[place]) is None
        assert conversation._catalog_background_lines([place],"HISTORY","")==([],"UNKNOWN")
        response=cognition.synthesize(plan)
        assert sentinel not in response["answer"]
        assert response["knowledge_evidence"]==[]
        assert response["cognition"]["coverage"][0]["status"]=="MISSING"
