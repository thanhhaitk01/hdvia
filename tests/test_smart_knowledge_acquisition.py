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
    assert "scripts_smart_knowledge_sync.py" in workflow
    cache=root/"data/warehouse/smart_knowledge_cache.json"
    assert cache.exists()
    assert "REFERENCE_ONLY" in cache.read_text(encoding="utf-8")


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
                 patch.object(sync,"remaining",side_effect=[10,10,10,10,.5,.5]), \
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
                 patch.object(sync,"remaining",side_effect=[10,10,0,0,0,0]), \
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
                with patch.object(sync,"remaining",side_effect=[10,10,10,10,.5,.5]):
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
