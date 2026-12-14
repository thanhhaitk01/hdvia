import unittest
from datetime import datetime,timezone,timedelta
from tempfile import TemporaryDirectory
from pathlib import Path
from official_source_discovery import seeds,parse_directory,empty,cycle,save,load,reference_leads
from selfqa_feedback_loop import offline

class OfficialSourceDiscoveryTests(unittest.TestCase):
    def page(self,seed):
        return ('<h2>'+seed["province_name"]+'</h2>'
          '<a href="https://local.gov.vn/">https://local.gov.vn</a>'
          '<a href="https://local.gov.vn/history">Giới thiệu</a>'
          '<a href="https://museum.local.gov.vn/">Bảo tàng</a>'
          '<a href="https://evil.gov.vn/">Du lịch</a>'
          '<a href="https://local.gov.vn/?token=x">Du lịch</a>'
          '<a href="https://mail.local.gov.vn/">Giới thiệu</a>')
    def test_scope_and_link_filter(self):
        seed=seeds()["adm:48"]
        with offline():
            rows=parse_directory(self.page(seed),seed)
        self.assertEqual(len(rows),3)
        self.assertTrue(all(not r["read_authorized"] and not r["publication_authorized"] for r in rows))
        with self.assertRaises(ValueError):
            parse_directory(self.page(seeds()["adm:01"]),seed)
    def test_rotation_persistence_and_holds(self):
        clock=datetime(2026,12,14,tzinfo=timezone.utc)
        calls=[]
        by_url={r["url"]:r for r in seeds().values()}
        def reader(url,limit):
            calls.append(url)
            if url.endswith("robots.txt"):
                return "User-agent: *\nAllow: /"
            return self.page(by_url[url])
        with offline(),TemporaryDirectory() as tmp:
            state,result=cycle(empty(),clock=clock,reader=reader)
            self.assertEqual(result["external_calls"],2)
            self.assertEqual(len(state["provinces"]),1)
            eid=result["entity_id"]
            save(state,tmp)
            self.assertEqual(load(tmp),state)
            self.assertEqual(len(reference_leads(eid,"HISTORY",tmp)),3)
            self.assertEqual(reference_leads(eid,"WEATHER",tmp),[])
            state,next_result=cycle(load(tmp),clock=clock+timedelta(hours=1),reader=reader)
            self.assertNotEqual(next_result["entity_id"],eid)
            self.assertEqual(len(state["provinces"]),2)
            self.assertEqual(len(calls),4)
    def test_robots_hold(self):
        clock=datetime(2026,12,14,tzinfo=timezone.utc)
        with offline():
            state,result=cycle(empty(),clock=clock,reader=lambda *_:"User-agent: *\nDisallow: /")
        self.assertEqual(result["external_calls"],1)
        self.assertEqual(result["state"],"SOURCE_UNAVAILABLE_OR_HELD")
        self.assertEqual(result["new_reference_count"],0)

    def test_existing_media_import_and_free_discovery_without_keys(self):
        import official_source_discovery as module
        from unittest.mock import patch
        from media_acquisition import discover_official_sources as media_discovery
        self.assertIs(media_discovery,module.discover_official_sources)
        with offline(),patch.dict(module.os.environ,{},clear=True):
            self.assertEqual(module.discover_official_sources("Chùa Cầu"),[])
            rows=module.discover_official_sources("Hà Nội")
            self.assertTrue(rows)
            self.assertTrue(all(not r["verified"] and not r["image_url"]
                                and not r["publication_authorized"] for r in rows))
            self.assertEqual(rows[0]["scope_entity_id"],"adm:01")
        self.assertTrue(module._allowed("https://dt.gov.vn/applications/tourism"))
        self.assertTrue(module._allowed("https://nentangso.vietnamtourism.gov.vn/x"))
        self.assertFalse(module._allowed("https://example.com/x"))

    def test_paid_search_requires_explicit_enable(self):
        from unittest.mock import patch
        import official_source_discovery as module
        with offline(),patch.dict(module.os.environ,{"GOOGLE_CSE_API_KEY":"fixture",
                         "GOOGLE_CSE_CX":"fixture"},clear=True):
            with patch("data_acquisition.google_cse_search") as search:
                self.assertEqual(module.discover_official_sources("Chùa Cầu"),[])
                search.assert_not_called()

if __name__=="__main__":
    unittest.main()
