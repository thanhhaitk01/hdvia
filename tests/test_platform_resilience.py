"""Offline integration tests: no real provider access or publication."""
import io
import os
import threading
import unittest
import urllib.error
from concurrent.futures import ThreadPoolExecutor
from email.message import Message
from unittest.mock import Mock, patch

import public_apis
from api_adapters import OpenAPIAdapter
from provider_budget import provider_budget, submit_with_budget
from smart_knowledge_acquisition import SmartKnowledgeAcquirer
from entity_resolution import EntityResolver


class PlatformResilience(unittest.TestCase):
    def test_offline_acquisition_does_not_use_any_provider(self):
        adapter = Mock()
        acquirer = SmartKnowledgeAcquirer(adapter)
        with patch.dict(os.environ, {"GOOGLE_CSE_API_KEY":"fixture","GOOGLE_CSE_CX":"fixture"}):
            for place in ("Đà Nẵng","Hà Nội","Huế","Hội An","Cần Thơ","Cà Mau"):
                profile = acquirer.acquire(place, include_live=False, depth="deep")["profile"]
                self.assertEqual(profile["source_count"], 0)
                self.assertEqual(profile["knowledge_blocks"], [])
                self.assertEqual(profile["domains_researched"], [])
                self.assertEqual(profile["acquisition_mode"], "OFFLINE")
                self.assertEqual(profile["status"], "CANDIDATE")
        self.assertEqual(adapter.mock_calls, [])

    def test_offline_entity_resolver_preserves_provided_evidence(self):
        adapter = Mock()
        result = EntityResolver(adapter).resolve("Đà Nẵng", include_live=False,
            wikidata_direct={"ok":True,"data":{"search":[{"id":"Q37100","label":"Đà Nẵng","description":"Vietnam"}]}})
        self.assertEqual(result["wikidata"]["id"], "Q37100")
        self.assertEqual(adapter.mock_calls, [])

    def test_parallel_selection_is_deterministic(self):
        adapter = Mock()
        adapter.wikidata.return_value = {"ok":False}
        adapter.geocode.return_value = {"ok":False}
        adapter.osm_search.return_value = {"ok":False}
        acquirer = SmartKnowledgeAcquirer(adapter)
        # English completes before Vietnamese but selection policy remains fixed.
        english_done = threading.Event()
        def wiki(name, domain, lang, learned):
            if lang == "vi":
                self.assertTrue(english_done.wait(2))
            else:
                english_done.set()
            return [{"domain":domain,"language":lang,"title":f"{lang}{i}",
                     "extract":f"{lang}{i}","source":"Wikipedia "+lang} for i in range(2)]
        with patch.object(acquirer, "_wikipedia_topic", side_effect=wiki), \
             patch.object(acquirer, "_wikidata_topic", return_value=[]), \
             patch.object(acquirer.image_resolver, "resolve", return_value={"ok":False}), \
             patch("smart_knowledge_acquisition.learned_query_terms", return_value=[]), \
             patch.dict(os.environ, {"GOOGLE_CSE_API_KEY":"","GOOGLE_CSE_CX":""}):
            profile = acquirer.acquire("Đà Nẵng", domains=["history","culture"])["profile"]
        self.assertEqual([b["language"] for b in profile["knowledge_blocks"][:3]], ["vi","vi","en"])

    def test_expired_queued_work_never_calls_provider(self):
        import provider_budget as budget
        clock = [100.0]
        start = threading.Event()
        release = threading.Event()
        call = Mock()
        with patch.object(budget.time, "monotonic", side_effect=lambda:clock[0]):
            with ThreadPoolExecutor(max_workers=1) as pool:
                def occupy():
                    start.set()
                    release.wait(2)
                pool.submit(occupy)
                self.assertTrue(start.wait(2))
                try:
                    with provider_budget(1):
                        future = submit_with_budget(pool, call)
                        clock[0] = 102.0
                        release.set()
                        with self.assertRaises(TimeoutError):
                            future.result(timeout=2)
                finally:
                    release.set()
        call.assert_not_called()

    def test_expired_cache_miss_never_calls_provider(self):
        adapter = OpenAPIAdapter()
        import provider_budget as budget
        clock = [100.0]
        fn = Mock(return_value={"ok":True})
        with patch.object(budget.time, "monotonic", side_effect=lambda:clock[0]):
            with provider_budget(1):
                clock[0] = 102.0
                result = adapter._cached("test", fn)
        self.assertFalse(result["ok"])
        fn.assert_not_called()

    def test_long_retry_after_blocks_different_paths_same_host_only(self):
        headers = Message()
        headers["Retry-After"] = "120"
        a = public_apis.PublicProvider("fixture_a","https://fixture.example","test")
        b = public_apis.PublicProvider("fixture_b","https://fixture.example","test")
        c = public_apis.PublicProvider("fixture_c","https://other.example","test")
        clock = [100.0]
        err = urllib.error.HTTPError("https://fixture.example/one",429,"fixture",headers,io.BytesIO())
        h2 = Message()
        h2["Content-Type"] = "application/json"
        class Response(io.BytesIO):
            headers = h2
            status = 200
        with patch.dict(public_apis._HOST_COOLDOWN_UNTIL, clear=True), \
             patch.object(public_apis.time,"monotonic",side_effect=lambda:clock[0]), \
             patch("urllib.request.urlopen",side_effect=[err,Response(b'{}'),Response(b'{}')]) as opener:
            self.assertEqual(a.get("one")["status_code"],429)
            hold=b.get("two")
            self.assertEqual(hold["failure_class"],"RATE_LIMIT_COOLDOWN")
            self.assertEqual(hold["attempts"],0)
            self.assertEqual(opener.call_count,1)
            self.assertTrue(c.get("three")["ok"])
            clock[0]=221.0
            self.assertTrue(b.get("two")["ok"])
            self.assertEqual(opener.call_count,3)

    def test_probe_respects_expired_request_budget(self):
        import provider_budget as budget
        adapter = OpenAPIAdapter()
        clock=[100.0]
        with patch.object(budget.time,"monotonic",side_effect=lambda:clock[0]), \
             patch("urllib.request.urlopen") as opener:
            with provider_budget(1):
                clock[0]=102.0
                out=adapter.probe_connectivity()
            self.assertEqual(out["summary"],{"live":0,"error":10,"total":10})
            opener.assert_not_called()

if __name__ == "__main__":
    unittest.main()
