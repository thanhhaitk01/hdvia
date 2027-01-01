"""Synthetic, offline tests. The only application import is the static registry."""
from copy import deepcopy
import json
import unittest

from hdvia_process_registry import PROCESS_IDS, ROUTES
from qa.process_diagnostics import diagnose, campaign_diagnostics

SHA = "a" * 40
NOW = 1_000_000


def sample(key="id17", outcome="success", **changes):
    return {"sha": SHA, "evidence_id": key, "outcome": outcome, "observed_at": NOW, **changes}


def report(observations=None, requires=None):
    return diagnose(SHA, now=NOW, max_age_seconds=90,
                    observations=observations, requires=requires)


def campaign(jobs):
    return campaign_diagnostics(SHA, now=NOW, max_age_seconds=90, run_id=17, jobs=jobs)


def by_id(data):
    return {r["id"]: r for r in data["processes"]}


class DiagnosticsTest(unittest.TestCase):
    def test_inventory_stays_separate_from_receipts(self):
        out = report()
        self.assertEqual(list(by_id(out)), list(PROCESS_IDS))
        self.assertEqual(out["observation_counts"], {"MISSING": 28})
        self.assertEqual(out["route_counts"]["HOLD_SHARED_LEDGER"], 7)
        self.assertEqual(out["route_counts"]["VERCEL_NATIVE_PARTIAL"], 5)
        self.assertEqual(out["route_counts"]["PLAN_ONLY"], 2)
        for p, row in by_id(out).items():
            self.assertEqual(row["route"], ROUTES[p][0])
            self.assertEqual(row["dependencies_unspecified"], [p])
            self.assertFalse(row["upstream_policy_holds"])

    def test_success_never_releases_holds(self):
        out = report({p: sample("test/" + p) for p in PROCESS_IDS})
        self.assertEqual(out["observation_counts"], {"REPORTED_SUCCESS": 28})
        self.assertEqual(out["policy_constrained_ids"],
                         ["01","02","03","04","05","06","22","27","28"])
        self.assertEqual(out["accepted_process_count"], 0)
        self.assertEqual(out["formal_acceptance"], "LOCKED")
        self.assertTrue(all(r["acceptance"] == "NOT_VERIFIED" for r in out["processes"]))
        for field in ("execution_authorized", "release_authorized", "production_write",
                      "publication_authorized", "runtime_verified", "independent_monitor_verified"):
            self.assertIs(out[field], False)

    def test_time_and_revision_boundaries(self):
        out = by_id(report({
            "01": sample("a", observed_at=NOW-90),
            "02": sample("b", observed_at=NOW-91),
            "03": sample("c", observed_at=NOW+1),
            "04": sample("d", sha="b"*40),
            "05": sample("e", observed_at=True),
            "06": sample("f", sha="corrupt"),
        }))
        self.assertEqual([out[f"{i:02d}"]["observation"] for i in range(1,7)],
                         ["REPORTED_SUCCESS","STALE","FUTURE","OTHER_REVISION","INVALID","INVALID"])

    def test_stale_failure_is_a_gap_never_a_current_block(self):
        out = by_id(report({"10": sample(outcome="failure", observed_at=1)},
                           {"18":["10"],"10":[]}))
        self.assertEqual(out["18"]["upstream_evidence_gaps"], ["10"])
        self.assertFalse(out["18"]["upstream_reported_failures"])

    def test_diamond_deduplication_and_unknowns(self):
        data = {"10":sample("A","failure"), "19":sample("B","skipped"),
                "20":sample("C","cancelled"), "21":sample("D","success")}
        graph = {"21":["19","20","27"], "19":["10"], "20":["10"], "10":[]}
        out = by_id(report(data, graph))["21"]
        self.assertEqual(out["observation"],"REPORTED_SUCCESS")
        self.assertEqual(out["upstream_policy_holds"], ["27"])
        self.assertEqual(out["upstream_reported_failures"], ["10"])
        self.assertEqual(out["upstream_evidence_gaps"], ["19","20","27"])
        self.assertEqual(out["dependencies_unspecified"], ["27"])

    def test_no_shared_receipt_fan_out(self):
        out = report({p: sample("redacted-id") for p in ("09","21","23","24","26")})
        self.assertEqual(out["observation_counts"], {"SHARED_REFERENCE":5, "MISSING":23})
        self.assertNotIn("redacted-id", json.dumps(out))

    def test_malformed_inputs_do_not_leak(self):
        inp = {"08":None,"09":sample(additional="private-note"),
               "10":sample(outcome="ACCEPTED"),"11":sample("invalid id"),"12":sample("test","unknown")}
        old = deepcopy(inp)
        out = report(inp)
        self.assertEqual(out["observation_counts"], {"INVALID":4, "MISSING":23, "REPORTED_UNKNOWN":1})
        self.assertNotIn("private-note", json.dumps(out))
        self.assertEqual(inp, old)

    def test_cycle_and_unknown_ids_fail_closed(self):
        for graph in ({"09":["10"],"10":["09"]},{"10":["10"]},{"10":["29"]},
                      {"10":"09"},{"09":["10","10"]},{"1":[]},{"01":[{}]}):
            with self.assertRaises(ValueError):
                report(requires=graph)
        with self.assertRaises(ValueError):
            report({"29":sample()})
        for sha, now, window in (("head", NOW, 90), (SHA,True,90), (SHA,NOW,0), (SHA,NOW,False)):
            with self.assertRaises(ValueError):
                diagnose(sha, now=now, max_age_seconds=window)

    def test_campaign_skipped_not_automatically_blocked(self):
        jobs = {"event-relay":sample("evt","skipped",run_id=17)}
        self.assertEqual(campaign(jobs)["relay_dependency"], "PARENT_EVIDENCE_GAP")
        jobs["campaign"] = sample("parent",run_id=17)
        out = campaign(jobs)
        self.assertEqual(out["relay_dependency"], "PARENT_SUCCESS_REPORTED")
        self.assertEqual(out["jobs"]["event-relay"], "REPORTED_SKIPPED")
        self.assertFalse(out["other_conditions_verified"])
        self.assertFalse(out["release_authorized"])

    def test_campaign_block_and_contradiction(self):
        jobs = {"campaign":sample("parent","failure",run_id=17)}
        self.assertEqual(campaign(jobs)["relay_dependency"], "PARENT_CONDITION_UNMET")
        jobs["event-relay"] = sample("relay", run_id=17)
        self.assertEqual(campaign(jobs)["relay_dependency"], "INCONSISTENT_PARENT_RESULT")
        jobs["campaign"] = sample("relay", run_id=17)
        self.assertEqual(campaign(jobs)["relay_dependency"], "SHARED_REFERENCE")

    def test_campaign_replay_is_never_evidence_for_this_run(self):
        for row in (sample(run_id=18), sample(run_id=True), sample(run_id=17,sha="b"*40),
                    sample(run_id=17,observed_at=42), sample()):
            self.assertEqual(campaign({"campaign":row})["relay_dependency"],"PARENT_EVIDENCE_GAP")
        with self.assertRaises(ValueError):
            campaign({"self-update":sample(run_id=17)})


class CommandTests(unittest.TestCase):
    def run_report(self, payload):
        from io import BytesIO, StringIO
        from qa.process_diagnostics import run_diagnostics
        output = StringIO()
        run_diagnostics(BytesIO(payload), output)
        return json.loads(output.getvalue())

    def test_summary_no_reference_echo_and_campaign_uses_same_revision(self):
        arg = {"sha":SHA, "now":NOW, "max_age_seconds":90,
               "observations":{"03":sample("sensitive-id")},
               "campaign":{"run_id":17, "jobs":{
                   "campaign":sample("private-2", run_id=17, sha="c"*40)}}}
        report = self.run_report(json.dumps(arg).encode())
        self.assertEqual(report["processes"][2]["observation"], "REPORTED_SUCCESS")
        self.assertEqual(report["campaign"]["jobs"]["campaign"], "OTHER_REVISION")
        self.assertNotIn("sensitive-id", json.dumps(report))
        self.assertNotIn("private-2", json.dumps(report))
        self.assertFalse(report["release_authorized"])

    def test_ambiguous_invalid_and_oversized_inputs_rejected(self):
        valid = json.dumps({"sha":SHA, "now":NOW, "max_age_seconds":90})
        self.assertEqual(self.run_report(valid.encode())["observation_counts"], {"MISSING":28})
        for raw in ("[]", "{}", valid[:-1]+', "now":3}', valid[:-1]+', "apply":true}',
                    valid[:-1]+', "campaign":null}', valid + " "*65536, "{"*1100):
            with self.assertRaises(ValueError):
                self.run_report(raw.encode())


if __name__ == "__main__":
    unittest.main()
