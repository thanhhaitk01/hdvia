import unittest
from evidence_engine import EvidenceEngine


class EvidenceComparableClaimsTest(unittest.TestCase):
    def setUp(self):
        self.engine = EvidenceEngine()

    def test_unrelated_provider_payloads_do_not_inflate_weather_source_families(self):
        observations = [
            {"claim_key":"Hue|forecast","source":"open_meteo","source_family":"open_meteo",
             "claim_value":"rain_probability=70","value":{"daily":{"rain":[70]}},
             "confidence":0.86},
            {"claim_key":"Hue|forecast","source":"open_meteo_marine","source_family":"open_meteo",
             "value":{"wave_height":[0.8]},"confidence":0.9},
            {"claim_key":"Hue|forecast","source":"sunrise_sunset","source_family":"sunrise_sunset",
             "value":{"sunrise":"06:00"},"confidence":0.9},
        ]
        result = self.engine.assess(observations, "WEATHER")
        self.assertEqual(result["source_families"], 1)
        self.assertEqual(result["confidence"], 0.74)
        self.assertEqual(result["evidence_grade"], "SINGLE_FAMILY")
        self.assertEqual(result["status"], "VERIFIED")
        self.assertEqual(result["uncomparable_observation_count"], 2)

    def test_two_independent_comparable_families_can_verify(self):
        observations = [
            {"claim_key":"x","source":"source_a","source_family":"family_a",
             "claim_value":"same answer","value":"same answer","confidence":0.8},
            {"claim_key":"x","source":"source_b","source_family":"family_b",
             "claim_value":"same answer","value":"same answer","confidence":0.8},
        ]
        result = self.engine.assess(observations, "GENERAL")
        self.assertEqual(result["source_families"], 2)
        self.assertEqual(result["status"], "VERIFIED")
        self.assertEqual(result["evidence_grade"], "MULTI_FAMILY")

    def test_conflicting_comparable_claims_are_not_verified(self):
        observations = [
            {"claim_key":"x","source":"source_a","source_family":"family_a",
             "claim_value":"answer a","value":"answer a","confidence":0.9},
            {"claim_key":"x","source":"source_b","source_family":"family_b",
             "claim_value":"answer b","value":"answer b","confidence":0.9},
        ]
        result = self.engine.assess(observations, "GENERAL")
        self.assertEqual(result["status"], "CONFLICT")
        self.assertEqual(result["conflicts"], 1)

    def test_uncomparable_payloads_cannot_verify_any_claim(self):
        observations = [
            {"claim_key":"x","source":"source_a","source_family":"family_a",
             "value":{"items":[1,2]},"confidence":0.99},
            {"claim_key":"x","source":"source_b","source_family":"family_b",
             "value":{"sunrise":"06:00"},"confidence":0.99},
        ]
        result = self.engine.assess(observations, "GENERAL")
        self.assertEqual(result["status"], "UNVERIFIED")
        self.assertEqual(result["source_families"], 0)
        self.assertEqual(result["evidence_grade"], "UNNORMALIZED_PROVIDER_PAYLOAD")


if __name__ == "__main__":
    unittest.main()
