from smart_knowledge_acquisition import SmartKnowledgeAcquirer


class FakeAdapter:
    def geocode(self, name):
        return {"ok": True, "data": {"results": [{"latitude": 16.0544, "longitude": 108.2022}]}}
    def wikidata(self, q, limit=5):
        return {"ok": True, "data": {"search": [{"id": "Q5119", "label": "Da Nang", "description": "city in Vietnam"}]}}
    def wikipedia(self, q, lang="vi", limit=5):
        return {"ok": True, "data": {"query": {"search": [{"title": "Đà Nẵng" if lang == "vi" else "Da Nang"}]}}}
    def wikipedia_page(self, title, lang="vi"):
        return {"ok": True, "data": {"extract": "Đà Nẵng là thành phố ven biển ở miền Trung Việt Nam với nhiều giá trị du lịch."}}
    def osm_search(self, q, limit=5):
        return {"ok": True, "data": {"results": [{"name": "Da Nang", "display_name": "Da Nang, Vietnam"}]}}

class FakeImage:
    def resolve(self, *args, **kwargs):
        return {"ok": False, "confidence": "NONE"}


def test_smart_acquisition_builds_multisource_reference_profile(monkeypatch):
    acq=SmartKnowledgeAcquirer(FakeAdapter())
    monkeypatch.setattr(acq, "image_resolver", FakeImage())
    out=acq.acquire("Đà Nẵng")
    assert out["ok"] is True
    p=out["profile"]
    assert p["wikipedia"]["vi_extract"]
    assert "Wikipedia tiếng Việt" in p["sources"]
    assert "OpenStreetMap" in p["sources"]
    assert p["status"] in {"REFERENCE", "CANDIDATE"}


def test_sync_workflow_and_cache_contract():
    from pathlib import Path
    root=Path(__file__).resolve().parents[1]
    workflow=(root/".github/workflows/hdvia-open-data-agent.yml").read_text(encoding="utf-8")
    # Legacy workflow delegates to the single scheduled acquisition owner.
    assert "gh workflow run hdvia-continuous-knowledge-media.yml --ref main" in workflow
    assert "schedule:" not in workflow
    owner=(root/".github/workflows/hdvia-continuous-knowledge-media.yml").read_text(encoding="utf-8")
    assert owner.count("run: python scripts_smart_knowledge_sync.py")==1
    # The clean foundation must not ship a retired runtime cache. Actual
    # reference-only cache behavior is exercised by the synthetic providers.
    cache=root/"data/warehouse/smart_knowledge_cache.json"
    assert not cache.exists()


def test_topic_aware_acquisition_collects_missing_domains(monkeypatch):
    acq=SmartKnowledgeAcquirer(FakeAdapter())
    monkeypatch.setattr(acq, "image_resolver", FakeImage())
    out=acq.acquire("Đà Nẵng", domains=["history", "food"])
    assert out["ok"] is True
    blocks=out["profile"]["knowledge_blocks"]
    assert {b["domain"] for b in blocks} == {"history", "food"}
    assert all(b["extract"] for b in blocks)



def test_smart_acquisition_tolerates_nested_provider_result_rows(monkeypatch):
    class NestedRowsAdapter(FakeAdapter):
        def geocode(self, name):
            return {"ok": True, "data": {"results": [[
                {"latitude": 16.0544, "longitude": 108.2022}
            ]]}}
    acq=SmartKnowledgeAcquirer(NestedRowsAdapter())
    monkeypatch.setattr(acq, "image_resolver", FakeImage())
    out=acq.acquire("Đà Nẵng")
    assert out["ok"] is True
    assert out["profile"]["coordinates"] == {"lat": 16.0544, "lon": 108.2022}


# unittest discovery runs these scheduler-only fixtures without external access.
import unittest
import tempfile
import json
import sys
from pathlib import Path
from unittest.mock import patch, Mock

class SmartSyncBudgetTests(unittest.TestCase):
    def test_deferred_targets_resume_without_skipping(self):
        import scripts_smart_knowledge_sync as sync
        with tempfile.TemporaryDirectory() as tmp:
            out, state = Path(tmp)/"cache.json", Path(tmp)/"state.json"
            acq = Mock()
            acq.acquire.return_value = {"ok":True,"profile":{"coordinates":{"lat":16,"lon":108}}}
            with patch.object(sync,"OUT",out), patch.object(sync,"STATE",state), \
                 patch.object(sync,"targets",return_value=["A","B","C"]), \
                 patch.object(sync,"SmartKnowledgeAcquirer",return_value=acq), \
                 patch.object(sync,"remaining",side_effect=[10,10,.5]), \
                 patch.object(sys,"argv",["sync","--limit","3"]):
                sync.main()
            stats = json.loads(out.read_text())["last_run"]
            self.assertEqual(stats["attempted"],1)
            self.assertEqual(stats["deferred_targets"],["B","C"])
            self.assertEqual(json.loads(state.read_text())["cursor"],1)
            self.assertEqual(acq.acquire.call_count,1)
            self.assertEqual(json.loads(out.read_text())["publication_policy"],"REFERENCE_ONLY")

    def test_exhausted_target_does_not_replace_retained_profile(self):
        import scripts_smart_knowledge_sync as sync
        with tempfile.TemporaryDirectory() as tmp:
            out, state = Path(tmp)/"cache.json", Path(tmp)/"state.json"
            old = {"coordinates":{"lat":16,"lon":108},"status":"REFERENCE"}
            out.write_text(json.dumps({"profiles":{"a":old}}))
            acq = Mock()
            acq.acquire.return_value = {"ok":True,"profile":{}}
            with patch.object(sync,"OUT",out), patch.object(sync,"STATE",state), \
                 patch.object(sync,"targets",return_value=["A","B"]), \
                 patch.object(sync,"SmartKnowledgeAcquirer",return_value=acq), \
                 patch.object(sync,"remaining",side_effect=[10,0,0]), \
                 patch.object(sys,"argv",["sync","--limit","2"]):
                sync.main()
            data=json.loads(out.read_text())
            self.assertEqual(data["profiles"]["a"],old)
            self.assertEqual(data["last_run"]["errors"],1)
            self.assertEqual(data["last_run"]["ok"],0)
            self.assertEqual(data["last_run"]["deferred_targets"],["B"])
            self.assertEqual(json.loads(state.read_text())["cursor"],1)
            self.assertEqual(acq.acquire.call_count,1)


    def test_corrupt_checkpoint_preserves_files(self):
        import scripts_smart_knowledge_sync as sync
        for cache_text, state_text in (
            ('{"profiles":{"a":{"coordinates":{"lat":16,"lon":108}}}}', "{broken"),
            ('{"profiles":{}}', '{"cursor":true}'),
            ("{broken", '{"cursor":1}'),
            ('{"profiles":[]}', '{"cursor":1}'),
            (None, '{"cursor":1}'),
        ):
            with self.subTest(cache=cache_text,state=state_text), tempfile.TemporaryDirectory() as tmp:
                out,state=Path(tmp)/"cache.json",Path(tmp)/"state.json"
                if cache_text is not None:
                    out.write_text(cache_text)
                state.write_text(state_text)
                with patch.object(sync,"OUT",out), patch.object(sync,"STATE",state), \
                     patch.object(sync,"targets",return_value=["A","B"]), \
                     patch.object(sync,"SmartKnowledgeAcquirer") as acq, \
                     patch.object(sys,"argv",["sync","--limit","2"]):
                    with self.assertRaises(ValueError):
                        sync.main()
                    acq.assert_not_called()
                self.assertEqual(state.read_text(),state_text)
                if cache_text is None:
                    self.assertFalse(out.exists())
                else:
                    self.assertEqual(out.read_text(),cache_text)

    def test_resume_second_cycle_and_hold_empty_profile(self):
        import scripts_smart_knowledge_sync as sync
        with tempfile.TemporaryDirectory() as tmp:
            out,state=Path(tmp)/"cache.json",Path(tmp)/"state.json"
            old={"coordinates":{"lat":16,"lon":108},"status":"REFERENCE"}
            out.write_text(json.dumps({"profiles":{"b":old}}))
            acq=Mock()
            acq.acquire.side_effect=[
                {"ok":True,"profile":{"coordinates":{"lat":15,"lon":108}}},
                {"ok":True,"profile":{}},
                {"ok":True,"profile":{"coordinates":{"lat":17,"lon":108}}},
            ]
            with patch.object(sync,"OUT",out), patch.object(sync,"STATE",state), \
                 patch.object(sync,"targets",return_value=["A","B","C"]), \
                 patch.object(sync,"SmartKnowledgeAcquirer",return_value=acq), \
                 patch.object(sys,"argv",["sync","--limit","2"]):
                with patch.object(sync,"remaining",side_effect=[10,10,.5]):
                    sync.main()
                self.assertEqual(json.loads(state.read_text())["cursor"],1)
                with patch.object(sync,"remaining",return_value=10):
                    sync.main()
            data=json.loads(out.read_text())
            self.assertEqual([c.args[0] for c in acq.acquire.call_args_list],["A","B","C"])
            self.assertEqual(data["profiles"]["b"],old)
            self.assertEqual(set(data["profiles"]),{"a","b","c"})
            self.assertEqual(data["last_run"]["errors"],1)
            self.assertEqual(data["last_run"]["ok"],1)
            self.assertEqual(data["publication_policy"],"REFERENCE_ONLY")
            self.assertEqual(json.loads(state.read_text())["cursor"],0)

    def test_network_failures_retry_across_runs_and_stop_at_limit(self):
        import scripts_smart_knowledge_sync as sync
        with tempfile.TemporaryDirectory() as tmp:
            out, state = Path(tmp)/"cache.json", Path(tmp)/"state.json"
            acq = Mock()
            def acquire(name, **kwargs):
                if name == "A":
                    raise ConnectionError("private provider detail")
                return {"ok": True, "profile": {"coordinates": {"lat": 16, "lon": 108}}}
            acq.acquire.side_effect = acquire
            with patch.object(sync, "OUT", out), patch.object(sync, "STATE", state), \
                 patch.object(sync, "targets", return_value=["A", "B", "C"]), \
                 patch.object(sync, "SmartKnowledgeAcquirer", return_value=acq), \
                 patch.object(sys, "argv", ["sync", "--limit", "1"]):
                for _ in range(7):
                    sync.main()
            self.assertEqual([c.args[0] for c in acq.acquire.call_args_list],
                             ["A", "A", "B", "A", "C", "B", "C"])
            self.assertEqual(json.loads(state.read_text())["failures"], {"A": 3})
            self.assertEqual(json.loads(out.read_text())["last_run"]["retry_exhausted"], ["A"])
            self.assertNotIn("private provider detail", out.read_text())

    def test_interrupted_completion_write_and_corrupt_mirror_resume(self):
        import scripts_smart_knowledge_sync as sync
        with tempfile.TemporaryDirectory() as tmp:
            out, state = Path(tmp)/"cache.json", Path(tmp)/"state.json"
            acq = Mock()
            acq.acquire.return_value = {"ok": True, "profile": {"coordinates": {"lat": 16, "lon": 108}}}
            write = sync.atomic_json

            def interrupt(path, payload):
                if path == state and payload["in_flight"] is None:
                    raise KeyboardInterrupt
                write(path, payload)

            with patch.object(sync, "OUT", out), patch.object(sync, "STATE", state), \
                 patch.object(sync, "targets", return_value=["A", "B", "C"]), \
                 patch.object(sync, "SmartKnowledgeAcquirer", return_value=acq), \
                 patch.object(sys, "argv", ["sync", "--limit", "1"]):
                with patch.object(sync, "atomic_json", side_effect=interrupt):
                    with self.assertRaises(KeyboardInterrupt):
                        sync.main()
                snapshot = json.loads(out.read_text())
                self.assertEqual(snapshot["checkpoint"]["cursor"], 1)
                self.assertEqual(snapshot["last_run"]["attempted"], 1)
                self.assertEqual(json.loads(state.read_text())["in_flight"], "A")
                state.write_text("{broken")
                sync.main()
            self.assertEqual([c.args[0] for c in acq.acquire.call_args_list], ["A", "B"])
            snapshot = json.loads(out.read_text())
            self.assertEqual(set(snapshot["profiles"]), {"a", "b"})
            self.assertEqual(json.loads(state.read_text()), snapshot["checkpoint"])

    def test_hard_timeout_leaves_an_attempt_for_restart(self):
        import subprocess
        import time
        import scripts_smart_knowledge_sync as sync
        with tempfile.TemporaryDirectory() as tmp:
            out, state = Path(tmp)/"cache.json", Path(tmp)/"state.json"
            ready = Path(tmp) / "acquisition-started"
            program = f"""
import time
from types import SimpleNamespace
from pathlib import Path
import scripts_smart_knowledge_sync as sync
sync.OUT = Path({str(out)!r})
sync.STATE = Path({str(state)!r})
sync.targets = lambda: ['A', 'B']
class Hung:
    adapter = SimpleNamespace()
    def acquire(self, *args, **kwargs):
        Path({str(ready)!r}).touch()
        time.sleep(60)
sync.SmartKnowledgeAcquirer = Hung
sync.main()
"""
            with subprocess.Popen([sys.executable, "-c", program, "--limit", "1"],
                                  cwd=Path(sync.__file__).parent) as worker:
                try:
                    # Start the same one-second hang budget after acquisition begins.
                    # Python imports on a busy test runner are outside the interrupted operation.
                    deadline = time.monotonic() + 12
                    while not ready.exists() and worker.poll() is None and time.monotonic() < deadline:
                        time.sleep(0.02)
                    self.assertTrue(ready.exists(), "Acquisition did not reach the checkpointed attempt")
                    with self.assertRaises(subprocess.TimeoutExpired):
                        worker.wait(timeout=1)
                finally:
                    if worker.poll() is None:
                        worker.kill()
                    worker.wait(timeout=4)
            checkpoint = json.loads(state.read_text())
            self.assertEqual(checkpoint["in_flight"], "A")
            self.assertEqual(checkpoint["failures"], {"A": 1})
            acq = Mock()
            acq.acquire.return_value = {"ok": True, "profile": {"coordinates": {"lat": 16, "lon": 108}}}
            with patch.object(sync, "OUT", out), patch.object(sync, "STATE", state), \
                 patch.object(sync, "targets", return_value=["A", "B"]), \
                 patch.object(sync, "SmartKnowledgeAcquirer", return_value=acq), \
                 patch.object(sys, "argv", ["sync", "--limit", "1"]):
                sync.main()
            acq.acquire.assert_called_once()
            self.assertEqual(acq.acquire.call_args.args[0], "A")
            self.assertEqual(json.loads(state.read_text())["failures"], {})
            self.assertEqual(json.loads(out.read_text())["last_run"]["resumed_interrupted_target"], "A")

    def test_exhausted_target_recovers_after_persisted_cooldown(self):
        import scripts_smart_knowledge_sync as sync
        with tempfile.TemporaryDirectory() as tmp:
            out, state = Path(tmp)/"cache.json", Path(tmp)/"state.json"
            acq = Mock()
            acq.acquire.side_effect = [
                ConnectionError(), ConnectionError(), ConnectionError(),
                {"ok": True, "profile": {"coordinates": {"lat": 16, "lon": 108}}},
            ]
            with patch.object(sync, "OUT", out), patch.object(sync, "STATE", state), \
                 patch.object(sync, "targets", return_value=["A"]), \
                 patch.object(sync, "SmartKnowledgeAcquirer", return_value=acq), \
                 patch.object(sys, "argv", ["sync", "--limit", "1"]), \
                 patch.object(sync, "epoch_now", return_value=100) as clock:
                for _ in range(4):
                    sync.main()
                self.assertEqual(acq.acquire.call_count, 3)
                checkpoint = json.loads(state.read_text())
                self.assertEqual(checkpoint["cooldown_until"], {"A": 100 + sync.RETRY_COOLDOWN_SECONDS})
                clock.return_value = 100 + sync.RETRY_COOLDOWN_SECONDS
                sync.main()
            self.assertEqual(acq.acquire.call_count, 4)
            checkpoint = json.loads(state.read_text())
            self.assertEqual(checkpoint["failures"], {})
            self.assertEqual(checkpoint["cooldown_until"], {})
            self.assertIn("a", json.loads(out.read_text())["profiles"])

    def test_partial_success_preserves_richer_reference_and_retries(self):
        import scripts_smart_knowledge_sync as sync
        with tempfile.TemporaryDirectory() as tmp:
            out, state = Path(tmp)/"cache.json", Path(tmp)/"state.json"
            old = {"coordinates": {"lat": 16, "lon": 108},
                   "knowledge_blocks": [{"domain": "history", "extract": "reference"}],
                   "confidence": "MEDIUM"}
            out.write_text(json.dumps({"profiles": {"a": old}}))
            acq = Mock()
            acq.acquire.return_value = {"ok": True, "profile": {"coordinates": {"lat": 16, "lon": 108}}}
            with patch.object(sync, "OUT", out), patch.object(sync, "STATE", state), \
                 patch.object(sync, "targets", return_value=["A"]), \
                 patch.object(sync, "SmartKnowledgeAcquirer", return_value=acq), \
                 patch.object(sys, "argv", ["sync", "--limit", "1"]):
                sync.main()
            snapshot = json.loads(out.read_text())
            self.assertEqual(snapshot["profiles"]["a"], old)
            self.assertEqual(snapshot["checkpoint"]["failures"], {"A": 1})
            self.assertEqual(snapshot["last_run"]["ok"], 0)
            self.assertEqual(snapshot["publication_policy"], "REFERENCE_ONLY")


class AcquisitionPriorityTests(unittest.TestCase):
    def test_requested_domain_precedes_generic_domains_in_deep_mode(self):
        from smart_knowledge_acquisition import ALL_DOMAINS, ordered_research_domains
        selected=ordered_research_domains(["lễ hội", "people", "festival"], "deep")
        self.assertEqual(selected[:2], ["festival", "people"])
        self.assertEqual(set(selected), set(ALL_DOMAINS))
        self.assertEqual(len(selected), len(set(selected)))
        self.assertEqual(ordered_research_domains(["food","history"], "bounded"), ["food","history"])
        self.assertEqual(ordered_research_domains(["unknown"], "bounded"), ["history","culture","food","tourism"])
