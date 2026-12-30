"""Source-effective-time regression: synthetic evidence only, no network."""
import unittest
from copy import deepcopy
from datetime import datetime, timezone, timedelta
from unittest.mock import patch

import knowledge_layer as layer
import source_freshness
from guide_longform import AVAILABLE_BROAD_FACETS, available_broad_facets
from knowledge_claims import claim_source_urls, has_public_evidence
from test_phase2_narration import claim, subject


BEFORE = datetime(2098, 12, 31, 16, 59, 59, tzinfo=timezone.utc)
START = BEFORE + timedelta(seconds=1)


class SourceProvenanceValidityTests(unittest.TestCase):
    def test_national_facet_matrix(self):
        variants = {
            "current": ({}, {}, True),
            "future_source": ({"valid_from": "2099-01-01"}, {}, False),
            "invalid_source": ({"valid_from": "bad-date"}, {}, False),
            "naive_timestamp": ({"valid_from": "2098-01-01T00:00:00"}, {}, False),
            "withdrawn_source": ({"status": "REVOKED"}, {}, False),
            "future_record": ({}, {"valid_from": "2099-01-01"}, False),
            "held_source": ({"publication_status": "REVIEW_REQUIRED"}, {}, False),
            "withdrawal_boundary": ({"valid_to": "2099-01-01"}, {}, False),
        }
        token = source_freshness.evidence_request_instant.set(BEFORE)
        try:
            for name, (source_fields, record_fields, expected) in variants.items():
                for i in range(34):
                    place = subject(f"province-{i}", f"Địa phương mẫu {i}")
                    rows = {}
                    for facet in AVAILABLE_BROAD_FACETS:
                        row = claim(place, f"{i}-{facet}", facet, "Thông tin mẫu.", **record_fields)
                        row["provenance"][0].update(source_fields)
                        rows[place["entity_id"], facet] = [row]
                        with self.subTest(variant=name, province=i, facet=facet):
                            self.assertEqual(has_public_evidence(row, now=BEFORE), expected)
                    self.assertEqual(available_broad_facets(place["entity_id"], rows),
                                     AVAILABLE_BROAD_FACETS if expected else ())
        finally:
            source_freshness.evidence_request_instant.reset(token)

    def test_mixed_sources_and_revision(self):
        place = subject("mixed", "Điểm mẫu")
        row = claim(place, "mixed", "topic:04", "Thông tin mẫu.")
        old_url = row["sources"][0]
        new_url = old_url + "/second"
        row["sources"].append(new_url)
        row["provenance"].append({**row["provenance"][0], "url": new_url, "valid_from": "2099-01-01"})
        self.assertEqual(claim_source_urls(row, now=BEFORE), [old_url])
        self.assertEqual(claim_source_urls(row, now=START), [old_url, new_url])
        newer = deepcopy(row)
        newer["provenance"].append({**row["provenance"][0], "revision": 2,
                                    "valid_from": "2099-01-01"})
        self.assertFalse(has_public_evidence(newer, now=BEFORE))
        self.assertTrue(has_public_evidence(newer, now=START))
        newer["provenance"].append({**row["provenance"][0], "revision": 2, "status": "REVOKED"})
        self.assertEqual(claim_source_urls(newer, now=START), [new_url])

    def test_warm_typed_and_legacy_indexes_change_at_vietnam_midnight(self):
        place = subject("cache", "Bến Mẫu")
        row = claim(place, "cache", "topic:04", "Bến Mẫu có tài liệu mẫu.", domain="văn hóa")
        row["provenance"][0]["valid_from"] = "2099-01-01"
        revision = ("synthetic-ledger-test", 1)
        for fn in (layer._effective_boundaries, layer._current_public_claims,
                   layer._load_typed_claims_revision, layer._load_verified_knowledge_revision,
                   layer._knowledge_index, layer._exact_place_claims, layer._search_knowledge_cached):
            fn.cache_clear()
            self.addCleanup(fn.cache_clear)
        with patch.object(layer, "_folded_claims", return_value=((row, True),)), \
             patch.object(layer, "_ledger_revision", return_value=revision), \
             patch.object(layer, "shared_knowledge_authority", return_value=True):
            for instant, count in ((BEFORE, 0), (BEFORE, 0), (START, 1), (START, 1), (BEFORE, 0)):
                token = layer._request_instant.set(instant)
                clock = source_freshness.evidence_request_instant.set(instant)
                try:
                    with self.subTest(instant=instant, count=count):
                        self.assertEqual(len(layer.load_typed_claims()), count)
                        self.assertEqual(len(layer.load_verified_knowledge()), count)
                        self.assertEqual(len(layer.exact_place_claims([place["name"]], entity_ids=[place["entity_id"]])), count)
                        self.assertEqual(len(layer.search_knowledge(place["name"], scope=([place["name"]], [place["entity_id"]]))), count)
                finally:
                    source_freshness.evidence_request_instant.reset(clock)
                    layer._request_instant.reset(token)


if __name__ == "__main__":
    unittest.main()
