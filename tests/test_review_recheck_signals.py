"""Prior notes must survive a source recheck, without disclosing any text."""
from hashlib import sha256
from unittest import TestCase

from qa.overview_gap_inventory import inventory
from qa.overview_source_review import draft_key, review_index
from test_overview_source_review import _bytes, _claim, _source, SHA, HOLD


class RecheckSignals(TestCase):
    def setUp(self):
        self.rows = [_claim()]
        self.proposal = dict(**HOLD, entity_id="dst:hue", entity="Huế", topic_id="topic:09",
                             domain="HISTORY", scope="PRIVATE", question="PRIVATE_Q", value="PRIVATE_VALUE",
                             required_claim_scopes=[dict(entity_id="dst:hue", topic_id="topic:09")],
                             provenance=[_source("?item=1")])
        self.proposal["draft_sha256"] = draft_key(self.proposal)
        self.pack = dict(**HOLD, schema="HDVIA-95-research-handoff-v1", private=True,
                         development_snapshot=inventory(self.rows, SHA)["development_snapshot"])
        self.raw = _bytes(dict(self.pack, proposals=[self.proposal]))
        self.binding = dict(filename="sample.json",sha256=sha256(self.raw).hexdigest())

    def index(self, *checks):
        other = dict(self.pack, prior_packs=[self.binding], existing_source_recheck=[
            {**HOLD, "entity_id":"dst:hue", "topic_id":"topic:09", "original_pack":"sample.json",
             "draft_sha256":self.proposal["draft_sha256"], **r} for r in checks])
        return review_index(self.rows,SHA,[self.raw,_bytes(other),self.raw])

    def test_merge_cautions_and_group_by_document_not_url_count(self):
        a = dict(provenance=[dict(_source("?item=1#loc"),read_scope="INDEXED_EXCERPT_ONLY")],
                 notes=["PRIVATE"], attention=["PRIVATE"], original_pack_sha256=self.binding["sha256"])
        b = dict(provenance=[dict(_source("?item=1"),requires_reopen=True),_source("?item=9")])
        result = self.index(a, b)
        item, = result["items"]
        review = item["recheck"]
        self.assertEqual(review["records"],2)
        self.assertEqual(review["documents_to_reopen"],1)
        self.assertEqual(review["additional_documents"],1)
        self.assertEqual(review["notes_at"],[1])
        self.assertEqual(review["attention_at"],[1])
        self.assertEqual(item["distinct_documents"],2)
        self.assertEqual(len(item["pointers"]),4)
        self.assertEqual(result["summary"]["drafts_rechecked"],1)
        self.assertEqual(result["summary"]["drafts_to_reopen"],1)
        self.assertEqual(result["summary"]["drafts_with_recheck_notes"],1)
        self.assertEqual(item["status"],"HOLD_REVIEW")
        self.assertFalse(item["publication_authorized"])
        self.assertNotIn("PRIVATE",str(result))
        self.assertNotIn("example.org",str(result))

    def test_snippet_variant_is_not_a_full_read(self):
        result = self.index(dict(provenance=[dict(_source("s"),read_scope="INDEX_SNIPPET_ONLY")]))
        self.assertTrue(result["items"][0]["pointers"][1]["excerpt_only"])
        self.assertEqual(result["summary"]["drafts_to_reopen"],1)

    def test_supplement_alone_is_not_a_recheck(self):
        ref = dict(**HOLD, **_source("?item=2"), entity_id="dst:hue", topic_id="topic:09",
                   draft_sha256=self.proposal["draft_sha256"])
        extra = dict(self.pack, schema="HDVIA-95-supplement-handoff-v1", base_pack=self.binding,
                     source_supplement=[ref])
        result = review_index(self.rows,SHA,[_bytes(extra),self.raw])
        self.assertEqual(result["summary"]["drafts_rechecked"],0)
        self.assertEqual(result["items"][0]["recheck"]["additional_documents"],0)
        self.assertEqual(result["items"][0]["distinct_documents"],2)

    def test_reject_conflicting_explicit_pin(self):
        with self.assertRaises(ValueError):
            self.index(dict(provenance=[_source("s")], original_pack_sha256="f"*64))
