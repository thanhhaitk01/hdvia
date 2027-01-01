"""Held, synthetic review pointers. No web, queue, or public ledger writes."""
from copy import deepcopy
from hashlib import sha256
import json
from unittest import TestCase

from qa.overview_gap_inventory import inventory
from qa.overview_source_review import draft_key, review_index

SHA = "a" * 40
HOLD = dict(status="HOLD_REVIEW", review_only=True, publication_authorized=False,
            execution_authorized=False, source_read_authorized=False, release_authorized=False,
            publication_policy="REVIEW_REQUIRED", curator_approved_for_publication=False)


def _bytes(data):
    return json.dumps(data, ensure_ascii=False).encode()


def _claim(topic="overview", domain="DESTINATION"):
    url = "https://example.org/hue"
    return dict(entity_id="dst:hue", entity="Huế", topic_id=topic, domain=domain,
                question="Giới thiệu về Huế" if topic == "overview" else "Kiến trúc của Huế?",
                knowledge_id="demo:" + topic, revision=1, value="PRIVATE_VALUE",
                status="VERIFIED", publication_status="APPROVED_FOR_PUBLICATION",
                publication_authorized=True, sources=[url], provenance=[
                    dict(entity_id="dst:hue", topic_id=topic, revision=1, url=url,
                         source="Test", locator="Test", status="VERIFIED")])


def _source(path):
    return dict(url="https://example.org/dest/" + path, source="Demo", summary="PRIVATE_SUMMARY",
                locator="PRIVATE_LOCATOR", accessed_at="2026-01-01")


class ReviewTests(TestCase):
    def setUp(self):
        self.rows = [_claim()]
        self.draft = dict(**HOLD, entity_id="dst:hue", entity="Huế", domain="HISTORY",
                          topic_id="topic:09", question="PRIVATE_QUESTION", value="PRIVATE_VALUE",
                          scope="PRIVATE_SCOPE", required_claim_scopes=[dict(entity_id="dst:hue", topic_id="topic:09")],
                          provenance=[_source("?item=12"), _source("?item=21"), _source("?item=12#p"),
                                      _source("?item=12&utm_source=link")])
        self.draft["draft_sha256"] = draft_key(self.draft)
        self.pack = dict(**HOLD, schema="HDVIA-95-research-handoff-v1", private=True,
                         development_snapshot=inventory(self.rows, SHA)["development_snapshot"],
                         proposals=[self.draft])

    def run_index(self, *more):
        return review_index(self.rows, SHA, [_bytes(x) for x in (self.pack, *more)])

    def test_exact_scoped_job_and_distinct_documents_without_raw_text(self):
        before = deepcopy(self.pack)
        result = self.run_index(self.pack)
        self.assertEqual(before, self.pack)
        self.assertEqual(result["summary"]["drafts_linked"], 1)
        entry, = result["items"]
        self.assertEqual(entry["scope_action"], "RESEARCH_MISSING")
        self.assertEqual(len(entry["job_sha256"]), 64)
        self.assertEqual(entry["distinct_documents"], 2)
        self.assertEqual(len(entry["pointers"]), 4)
        for obj in [result, entry]:
            self.assertTrue(obj["review_only"])
            self.assertFalse(obj["publication_authorized"] or obj["execution_authorized"])
        for text in ("PRIVATE", "example.org", "https:", "item=", "Giới thiệu"):
            self.assertNotIn(text, str(result))

    def test_inconsistent_scope_or_wrong_domain_blocked(self):
        for change in [dict(entity="Thành phố Huế"), dict(domain="GEOGRAPHY"),
                       dict(required_claim_scopes=[]), dict(related_entity_id="adm:46"),
                       dict(draft_sha256="0"*64), dict(value="changed")]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                review_index(self.rows, SHA, [_bytes({**self.pack, "proposals": [{**self.draft, **change}]})])

    def test_mismatched_snapshot_and_permission_rejected(self):
        for change in [dict(development_snapshot="1"*64), dict(private=False),
                       dict(execution_authorized=0), dict(import_authorized=True),
                       dict(proposals=[{**self.draft, "status":"VERIFIED"}]),
                       dict(proposals=[{**self.draft, "publication_authorized":True}])]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                review_index(self.rows, SHA, [_bytes({**self.pack, **change})])

    def test_stale_or_cross_scope_enrichment_rejected(self):
        ref = dict(**HOLD, **_source("?item=5"), draft_sha256=self.draft["draft_sha256"],
                   entity_id="dst:hue", entity="Huế", topic_id="topic:09")
        other = dict(**HOLD, private=True, schema="HDVIA-95-supplement-handoff-v1",
                     base_pack={"sha256": sha256(_bytes(self.pack)).hexdigest()}, source_supplement=[ref])
        first = self.run_index(other)
        self.assertEqual(first["items"][0]["distinct_documents"], 3)
        self.assertEqual(first, review_index(self.rows, SHA, [_bytes(other), _bytes(self.pack)]))
        for change in [dict(base_pack={}), dict(source_supplement=[{**ref,"entity_id":"adm:46"}]),
                       dict(source_supplement=[{**ref,"domain":"TOURISM"}]),
                       dict(source_supplement=[{**ref,"claim_slot":"other"}]),
                       dict(source_supplement=[{**ref,"scope":"Unrelated"}]),
                       dict(source_supplement=[{**ref,"draft_sha256":"0"*64}])]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.run_index({**other, **change})

    def test_conflicting_duplicate_scope_never_overwrites(self):
        row = {**self.draft, "value":"A different value"}
        row["draft_sha256"] = draft_key(row)
        with self.assertRaises(ValueError):
            self.run_index({**self.pack, "proposals":[row]})
        with self.assertRaises(ValueError):
            self.run_index({**self.pack, "proposals":[{**self.draft, "scope":"Other"}]})

    def test_no_url_export_or_trust_from_recheck(self):
        item = dict(**HOLD, entity_id="dst:hue", topic_id="topic:09",
                    original_pack="draft.json", draft_sha256=self.draft["draft_sha256"],
                    provenance=[_source("?token=SECRET")])
        other = {**self.pack, "proposals":[], "existing_source_recheck":[item],
                 "prior_packs":[dict(filename="draft.json", sha256=sha256(_bytes(self.pack)).hexdigest())]}
        entry, = self.run_index(other)["items"]
        self.assertEqual(len(entry["pointers"]), 5)
        self.assertNotIn("SECRET", str(entry))
        for change in [dict(entity_id="adm:46"), dict(topic_id="topic:26"),
                       dict(draft_sha256="9"*64), dict(publication_authorized=True),
                       dict(provenance=[{**_source("?id=1"),"claim_verified":True}])]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.run_index({**other, "existing_source_recheck":[{**item, **change}]})

    def test_nested_source_scope_and_domain_are_checked(self):
        for change in [dict(entity_id="adm:46"), dict(topic_id="topic:27"), dict(domain="CULTURE"),
                       dict(claim_slot="other"), dict(related_entity_id="other")]:
            row = {**self.draft, "provenance":[{**_source("?item=1"), **change}]}
            with self.subTest(change=change), self.assertRaises(ValueError):
                review_index(self.rows, SHA, [_bytes({**self.pack, "proposals":[row]})])

    def test_recheck_does_not_follow_folded_draft_hash_to_another_pack(self):
        self.draft["value"] = "An Vĩnh"
        self.draft["draft_sha256"] = draft_key(self.draft)
        ref = dict(**HOLD, entity_id="dst:hue", topic_id="topic:09", original_pack="demo.json",
                   draft_sha256=self.draft["draft_sha256"], provenance=[_source("?item=1")])
        binding = dict(filename="demo.json", sha256=sha256(_bytes(self.pack)).hexdigest())
        other = {**self.pack, "proposals":[], "existing_source_recheck":[ref], "prior_packs":[binding]}
        self.assertEqual(self.run_index(other)["summary"]["pointers"], 5)
        self.draft["value"] = "An Vịnh"
        self.assertEqual(self.draft["draft_sha256"], draft_key(self.draft))
        with self.assertRaises(ValueError):
            self.run_index(other)

    def test_scope_review_never_generates_research_job(self):
        self.rows.append(_claim("topic:27", "DESTINATION"))
        self.pack["development_snapshot"] = inventory(self.rows, SHA)["development_snapshot"]
        self.draft.update(domain="ARCHITECTURE", topic_id="topic:27",
                          required_claim_scopes=[dict(entity_id="dst:hue", topic_id="topic:27")])
        self.draft["draft_sha256"] = draft_key(self.draft)
        entry, = self.run_index()["items"]
        self.assertEqual(entry["scope_action"], "REVIEW_SCOPE")
        self.assertIsNone(entry["job_sha256"])

    def test_unresolved_or_held_out_scope_rejected(self):
        for eid in ("adm:46", "rec:"+"f"*20):
            row = {**self.draft, "entity_id":eid,
                   "required_claim_scopes":[dict(entity_id=eid, topic_id="topic:09")]}
            row["draft_sha256"] = draft_key(row)
            with self.assertRaises(ValueError):
                self.run_index({**self.pack, "proposals":[row]})

    def test_ambiguous_json_keys_rejected(self):
        with self.assertRaises(ValueError):
            review_index(self.rows, SHA, [_bytes(self.pack).replace(b'{', b'{"private": false,', 1)])
