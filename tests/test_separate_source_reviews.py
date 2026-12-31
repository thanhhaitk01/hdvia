"""Regression tests for held rechecks outside the proposal index."""
from unittest import TestCase

from qa.adaptive_training import digest
from qa.overview_gap_inventory import inventory
from qa.overview_source_review import review_index
from test_overview_source_review import _bytes, _claim, _source, SHA, HOLD


class SeparateSourceReviews(TestCase):
    def setUp(self):
        self.claim = _claim("topic:09", "HISTORY")
        self.rows = [_claim(), self.claim]
        self.item = dict(**HOLD, entity_id="dst:hue", topic_id="topic:09", scope="PRIVATE_SCOPE",
                         action="RECHECK_EXISTING_ONLY", existing_id=self.claim["knowledge_id"], revision=1,
                         provenance=[_source("?id=121")], supplement=[_source("?id=121#text")])

    def index(self, row):
        snapshot = inventory(self.rows, SHA)["development_snapshot"]
        pack = dict(**HOLD, schema="HDVIA-95-research-handoff-v1", private=True,
                    development_snapshot=snapshot, proposals=[], existing_source_recheck=[row])
        return review_index(self.rows, SHA, [_bytes(pack), _bytes(pack)])

    def test_secondary_pointers_and_dedup_stay_separate(self):
        data = self.index(self.item)
        self.assertEqual(data["items"], [])
        self.assertEqual(data["summary"]["pointers"], 0)
        self.assertEqual(data["summary"]["separate_claim_reviews"], 1)
        self.assertEqual(data["summary"]["separate_documents"], 1)
        row, = data["separate_reviews"]
        self.assertEqual(row["binding"], "CURRENT_REVISION")
        self.assertEqual(row["revision_digests"], [digest(self.claim)])
        self.assertEqual([(r["field"], r["source_index"]) for r in row["pointers"]],
                         [("provenance", 0), ("supplement", 0)])
        self.assertFalse(row["publication_authorized"] or row["execution_authorized"] or row["import_authorized"])
        self.assertNotIn("job_sha256", row)
        for word in ("PRIVATE", "example.org", "https:", "Demo", self.item["existing_id"]):
            self.assertNotIn(word, str(data))

    def test_different_destination_cannot_reassign(self):
        data = self.index(dict(self.item, requested_entity_id="poi:PRIVATE"))
        entry, = data["separate_reviews"]
        self.assertTrue(entry["different_target"])
        self.assertEqual(entry["entity_id"], self.claim["entity_id"])
        self.assertNotIn("poi:PRIVATE", str(data))

    def test_existing_review_honors_optional_content_pin(self):
        # Target and source can be different places. Only the source revision is pinned.
        pin = digest(self.claim)
        row = dict(self.item, row_digest=pin, requested_entity_id="poi:PRIVATE")
        entry, = self.index(row)["separate_reviews"]
        self.assertTrue(entry["different_target"])
        self.assertEqual(entry["revision_digests"], [pin])
        self.assertFalse(entry["publication_authorized"])
        other = digest(dict(self.claim, value="Other content at the same revision"))
        for stale in (other, None, False, "", [pin]):
            with self.subTest(pin=stale), self.assertRaises(ValueError):
                self.index(dict(row, row_digest=stale))

    def test_wrong_origin_or_stale_revision_is_rejected(self):
        for delta in (dict(revision=2), dict(revision=True), dict(existing_id="no"),
                      dict(entity_id="adm:46"), dict(topic_id="overview"), dict(domain="FOOD"),
                      dict(review_route="REVIEW_CONFLICT"), dict(publication_authorized=True),
                      dict(required_claim_scopes=[]), dict(score_credit=1), dict(scope=""),
                      dict(provenance=[]), dict(supplement=[dict(_source("a"), topic_id="overview")]),
                      dict(provenance=[dict(_source("b"), publication_authorized=True)])):
            with self.subTest(delta=delta), self.assertRaises(ValueError):
                self.index(dict(self.item, **delta))

    def test_unpinned_conflict_is_not_inferred_from_current_claims(self):
        other = dict(self.claim, knowledge_id="demo:second", value="A different statement")
        self.rows.append(other)
        refs = [self.claim["knowledge_id"], other["knowledge_id"]]
        row = dict(**HOLD, entity_id="dst:hue", topic_id="topic:09", review_route="REVIEW_CONFLICT",
                   claim_refs=refs, scope="PRIVATE", provenance=[_source("a")])
        entry, = self.index(row)["separate_reviews"]
        self.assertEqual(entry["binding"], "CONFLICT_NEEDS_PINS")
        self.assertEqual(entry["revision_digests"], [])
        pins = [dict(**HOLD, claim_ref=c["knowledge_id"], row_digest=digest(c), revision=c["revision"])
                for c in (other, self.claim)]
        entry, = self.index(dict(row, revision_review=pins))["separate_reviews"]
        self.assertEqual(entry["binding"], "CONFLICT_PINNED")
        self.assertCountEqual(entry["revision_digests"], [digest(self.claim), digest(other)])
        for bad in (pins[:1], pins*2, [pins[0], pins[0]],
                    [pins[0], dict(pins[1], row_digest=digest(other))],
                    [pins[0], dict(pins[1], revision=True)],
                    [pins[0], dict(pins[1], entity_id="dst:wrong")],
                    [pins[0], dict(pins[1], publication_authorized=True)]):
            with self.assertRaises(ValueError):
                self.index(dict(row, revision_review=bad))

    def test_staged_only_is_isolated_from_approved_revisions(self):
        row = dict(**HOLD, entity_id="dst:hue", entity="Huế", topic_id="topic:26", domain="FOOD",
                   scope="PRIVATE", candidate_id="7654321", candidate_status="CANDIDATE",
                   review_route="RECHECK_STAGED_CANDIDATE", candidate_value_sha256="f"*64,
                   provenance=[_source("a")])
        entry, = self.index(row)["separate_reviews"]
        self.assertEqual(entry["binding"], "STAGED_ONLY")
        self.assertNotIn(row["candidate_id"],str(entry))
        self.assertEqual(entry["revision_digests"],[])
        self.assertTrue(entry["review_only"])
        for change in (dict(candidate_status="VERIFIED"),dict(candidate_value_sha256=""),
                       dict(entity_id="adm:46"),dict(domain="HISTORY"),dict(revision=2)):
            with self.assertRaises(ValueError):
                self.index(dict(row, **change))

    def _city_candidate(self):
        from test_overview_gap_inventory import claim
        site = claim("dst:da-nang", "Đà Nẵng")
        url = "https://csdl.vietnamtourism.gov.vn/dest/?item=16"
        site["sources"] = [url]
        site["provenance"][0]["url"] = url
        self.rows = [site, claim("dst:da-nang", "Đà Nẵng", "topic:09", "HISTORY")]
        return dict(**HOLD, entity_id=site["entity_id"], entity=site["entity"], topic_id="overview",
                    domain="DESTINATION", scope="PRIVATE", candidate_id="123", candidate_status="CANDIDATE",
                    review_route="RECHECK_STAGED_CANDIDATE", candidate_value_sha256="e"*64,
                    provenance=[_source("city")])

    def test_staged_city_overview_has_a_domain_without_a_collection_job(self):
        result = self.index(self._city_candidate())
        entry, = result["separate_reviews"]
        self.assertEqual(entry["binding"], "STAGED_ONLY")
        self.assertEqual(entry["revision_digests"], [])
        self.assertFalse(entry["publication_authorized"] or entry["import_authorized"])
        self.assertEqual(result["items"], [])

    def test_staged_city_overview_cannot_omit_or_change_domain(self):
        row = self._city_candidate()
        del row["domain"]
        for delta in ({}, {"domain": None}, {"domain": "HISTORY"}):
            with self.subTest(delta=delta), self.assertRaises(ValueError):
                self.index(dict(row, **delta))

    def test_untyped_conflict_does_not_admit_a_staged_candidate(self):
        self.rows.append(dict(self.claim, knowledge_id="demo:other", value="Different"))
        row = dict(**HOLD, entity_id="dst:hue", entity="Huế", topic_id="topic:09", scope="PRIVATE",
                   candidate_id="321", candidate_status="CANDIDATE", candidate_value_sha256="c"*64,
                   review_route="RECHECK_STAGED_CANDIDATE", provenance=[_source("another")])
        with self.assertRaises(ValueError):
            self.index(row)
