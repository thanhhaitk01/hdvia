"""QA-only HDVIA search coordinator; no live connector or publication path."""
from urllib.parse import urlsplit

POLICY = "REVIEW_ONLY_NO_PUBLICATION"
# Explicit free-source allowlist; connector policy must also allow use.
LANES = {
    "GEOGRAPHY": ("wikidata", "openstreetmap"),
    "HISTORY": ("wikipedia", "wikidata"),
    "CULTURE": ("wikipedia", "wikivoyage", "wikidata"),
    "TOURISM": ("wikivoyage", "wikidata", "openstreetmap"),
    "FOOD": ("wikivoyage", "wikipedia"),
    "FESTIVAL": ("wikipedia", "wikivoyage"),
    "TRANSPORT_SITE_REVIEW:IDENTITY": ("wikidata", "openstreetmap"),
    "TRANSPORT_SITE_REVIEW:ADMIN_SCOPE": ("openstreetmap", "wikidata"),
    "TRANSPORT_SITE_REVIEW:COORDINATES": ("openstreetmap", "wikidata"),
}
FAMILIES = {"wikipedia": "wikimedia", "wikidata": "wikimedia",
            "wikivoyage": "wikimedia", "openstreetmap": "osm"}


def plan(task, registry, connected):
    if task.get("public_research") is not True:
        raise ValueError("Only explicitly approved public QA tasks")
    if not all(isinstance(task.get(k), str) and task[k].strip()
               for k in ("candidate_id", "entity", "domain", "question")):
        raise ValueError("Missing task identity")
    lane = task["domain"].upper()
    if lane == "TRANSPORT_SITE_REVIEW":
        lane += ":" + str(task.get("research_field", "")).upper()
    available = set(connected)
    return [source for source in LANES.get(lane, ())
            if source in available and source in registry
            and registry[source].get("policy") in {"ALLOWED_AUTO", "ALLOWED_WITH_LIMITS"}
            and not registry[source].get("requires_key")]


def run_batch(tasks, registry, connected, adapter, *, budget=5):
    """Adapter is injected; it must implement approved source-specific lookup.

    Budget counts adapter invocations, NOT internal HTTP calls. No automatic
    network use; live adapters need their own rate limits and acceptance gate.
    Evidence is never promoted, and even multiple observations require review.
    """
    if type(budget) is not int or not 1 <= budget <= 24:
        raise ValueError("Invalid invocation budget")
    tasks = list(tasks)
    if len(tasks) > 100:
        raise ValueError("Batch too large")
    plans = [plan(task, registry, connected) for task in tasks]
    keys = [(t["candidate_id"], t["domain"], t.get("research_field", ""), t["question"]) for t in tasks]
    if len(set(keys)) != len(keys):
        raise ValueError("Duplicate tasks")
    attempts, rows = 0, []
    for task, sources in zip(tasks, plans):
        row = {"candidate_id": task["candidate_id"], "domain": task["domain"],
               "research_field": task.get("research_field"), "question": task["question"],
               "attempts": [], "evidence": [], "status": "BLOCKED_NO_SOURCE"}
        for source in sources:
            if attempts >= budget:
                row["status"] = "DEFERRED_BUDGET"
                break
            attempts += 1
            row["status"] = "UNRESOLVED"
            event = {"source": source, "outcome": "NO_EVIDENCE"}
            row["attempts"].append(event)
            try:
                result = adapter(source, dict(task))
                if not isinstance(result, dict):
                    continue
                url = urlsplit(str(result.get("source_url", "")))
                if (result.get("candidate_id") == task["candidate_id"]
                        and result.get("matched_exact_identity") is True
                        and url.scheme == "https" and url.hostname and not url.username
                        and all(isinstance(result.get(k), str) and result[k].strip()
                                for k in ("locator", "scope", "observed_at"))):
                    row["evidence"].append({"source": source, "family": FAMILIES[source],
                        **{k: result[k] for k in ("source_url", "locator", "scope", "observed_at")}})
                    event["outcome"] = "CANDIDATE_EVIDENCE"
                elif result.get("candidate_id") != task["candidate_id"]:
                    event["outcome"] = "IDENTITY_MISMATCH"
            except Exception:
                event["outcome"] = "ADAPTER_ERROR"
        if row["evidence"]:
            row["status"] = "CANDIDATE_REVIEW"
        row["source_families"] = sorted({e["family"] for e in row["evidence"]})
        rows.append(row)
    return {"policy": POLICY, "queued": len(tasks), "attempted_tasks": sum(bool(r["attempts"]) for r in rows),
            "adapter_invocations": attempts, "evidence_tasks": sum(bool(r["evidence"]) for r in rows),
            "rows": rows, "published": 0}


if __name__ == "__main__":
    import unittest

    class PilotTests(unittest.TestCase):
        def setUp(self):
            self.task = {"candidate_id": "synthetic:1", "entity": "Synthetic POI", "domain": "GEOGRAPHY",
                         "question": "Public QA fixture", "public_research": True}
            self.registry = {s: {"policy": "ALLOWED_AUTO"} for s in FAMILIES}
            self.connected = list(self.registry)

        def run_pilot(self, adapter, tasks=None, budget=5):
            return run_batch(tasks or [self.task], self.registry, self.connected, adapter, budget=budget)

        def evidence(self, source, task):
            return {"candidate_id": task["candidate_id"], "matched_exact_identity": True,
                    "source_url": "https://example.org/fixture", "locator": "fixture",
                    "scope": "reference", "observed_at": "2026-12-10"}

        def test_fallback(self):
            def adapter(source, task):
                if source == "wikidata":
                    raise RuntimeError("fixture outage")
                return self.evidence(source, task)
            r = self.run_pilot(adapter)
            self.assertEqual(r["adapter_invocations"], 2)
            self.assertEqual(r["rows"][0]["status"], "CANDIDATE_REVIEW")
            self.assertEqual(r["published"], 0)

        def test_blocked(self):
            self.assertEqual(self.run_pilot(self.evidence, [{**self.task, "domain": "UNKNOWN"}])["rows"][0]["status"], "BLOCKED_NO_SOURCE")

        def test_budget(self):
            r = self.run_pilot(lambda *_: {}, [self.task, {**self.task, "candidate_id": "synthetic:2"}], 1)
            self.assertEqual(r["adapter_invocations"], 1)
            self.assertEqual(r["rows"][1]["status"], "DEFERRED_BUDGET")

        def test_identity(self):
            r = self.run_pilot(lambda s, t: {**self.evidence(s, t), "candidate_id": "wrong"})
            self.assertEqual(r["evidence_tasks"], 0)

        def test_policy(self):
            self.registry["wikidata"]["policy"] = "MANUAL_REVIEW_ONLY"
            self.assertEqual(plan(self.task, self.registry, self.connected), ["openstreetmap"])
            with self.assertRaises(ValueError):
                self.run_pilot(self.evidence, [{**self.task, "public_research": False}])

        def test_family(self):
            r = self.run_pilot(self.evidence, [{**self.task, "domain": "HISTORY"}])
            self.assertEqual(r["rows"][0]["source_families"], ["wikimedia"])

        def test_duplicate(self):
            with self.assertRaises(ValueError):
                self.run_pilot(self.evidence, [self.task, self.task])

        def test_transport_field(self):
            self.assertEqual(plan({**self.task, "domain": "TRANSPORT_SITE_REVIEW", "research_field": "SERVICE"}, self.registry, self.connected), [])

    unittest.main()
