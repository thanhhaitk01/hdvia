import unittest
from datetime import date,datetime,timedelta,timezone
from tempfile import TemporaryDirectory
from official_heritage_catalogue import parse,cycle,empty,save,load,reference_leads,SOURCE,ROBOTS

HTML="""<table>
<tr><th>STT</th><th>Tên di sản</th><th>Quyết định</th><th>Loại hình</th><th>Tỉnh/ Thành phố</th></tr>
<tr><td>1</td><td>Di sản A</td><td>5079/QĐ - BVHTTDL Ngày 27/12/2012</td><td>Nghệ thuật trình diễn dân gian</td><td>Tỉnh Quảng Nam</td></tr>
<tr><td>2</td><td>Lễ hội B</td><td>123/QĐ-BVHTTDL ngày 9/8/2024</td><td>Lễ hội truyền thống</td><td>Tỉnh Bắc Giang Tỉnh Bắc Ninh</td></tr>
<tr><td>3</td><td>Di sản C</td><td>1234/QĐ-BVHTTDL Ngày 1/8/2026</td><td>Nghề thủ công truyền thống</td><td>Thành phố Đà Nẵng</td></tr>
<tr><td>4</td><td>Di sản D</td><td>1234/QĐ-BVHTTDL Ngày 1/8/2026</td><td>Tri thức dân gian</td><td>Xã Hà Nội, huyện A</td></tr>
<tr><td>5</td><td colspan="2">Không tự đoán ô gộp</td><td>Khác</td><td>Huế</td></tr>
</table>"""

class OfficialHeritageCatalogueTests(unittest.TestCase):
    def test_performing_art_title_does_not_imply_craft(self):
        import unicodedata
        for title in ("Nghệ thuật Tuồng xứ Quảng", "NGHỆ THUẬT   BÀI CHÒI",
                      unicodedata.normalize("NFD", "Nghệ thuật trình diễn")):
            with self.subTest(title=title):
                report=parse(HTML.replace("Di sản A",title),today=date(2026,12,14))
                record=report["records"][0]
                self.assertEqual(record["field_quality"]["category_routing"],"CANDIDATE")
                self.assertEqual(record["research_kind"],"PERFORMING_ART")
                self.assertFalse(record["publication_authorized"])
                self.assertFalse(record["independent_verification"])

    def test_title_guard_holds_ambiguous_or_conflicting_categories(self):
        for title,category in (
            ("Nghề làm bánh", "Lễ hội truyền thống"),
            ("Nghề thủ công", "Nghệ thuật trình diễn dân gian"),
            ("Nghệ thuật hát", "Lễ hội truyền thống"),
            ("Nghệ thuật hát", "Nghề thủ công truyền thống"),
            ("Nghe thuat hat", "Nghệ thuật trình diễn dân gian"),
        ):
            with self.subTest(title=title,category=category):
                page=HTML.replace("Di sản A",title).replace("Nghệ thuật trình diễn dân gian",category)
                record=parse(page,today=date(2026,12,14))["records"][0]
                self.assertEqual(record["field_quality"]["category_routing"],"HOLD")
                self.assertFalse(record["publication_authorized"])

    def test_structured_facts_and_periods(self):
        r=parse(HTML,today=date(2026,12,14))
        self.assertEqual(r["row_count"],4)
        self.assertEqual(r["skipped_rows"],1)
        a,b,c,d=r["records"]
        self.assertEqual(a["historical_scope_ids"],["province-pre-2025-06-12:Quảng Nam"])
        self.assertEqual(a["successor_entity_ids"],["adm:48"])
        self.assertEqual(b["successor_entity_ids"],["adm:24"])
        self.assertEqual(len(b["historical_scope_ids"]),2)
        self.assertEqual(c["historical_scope_ids"],[])
        self.assertEqual(c["successor_entity_ids"],["adm:48"])
        self.assertEqual(d["successor_entity_ids"],[])
        self.assertTrue(all(not x["publication_authorized"] and not x["current_status_verified"]
                            and not x["exact_subject_mapping_verified"] for x in r["records"]))
    def test_publisher_field_quality_separates_metadata_and_category(self):
        # Representative structural anomalies from the publisher's register.
        html=HTML.replace("</table>", """
<tr><td>157</td><td>Lễ hội A</td><td>829/QĐ - BVHTTDL ngày 10/3/2016</td><td>Lễ hội truyền thống</td><td>Tỉnh Bến Tre</td></tr>
<tr><td>157</td><td>Lễ hội B</td><td>829/QĐ - BVHTTDL ngày 10/3/2016</td><td>Lễ hội truyền thống</td><td>Tỉnh Tiền Giang</td></tr>
<tr><td>360</td><td>Nghề làm bánh Pía</td><td>2728/QĐ-BVHTTDL ngày 30/9/2020</td><td>Lễ hội truyền thống</td><td>Tỉnh Sóc Trăng</td></tr>
</table>""")
        report=parse(html,today=date(2026,12,14))
        self.assertEqual(report["primary_metadata_checked"],7)
        self.assertEqual(report["category_hold_rows"],1)
        self.assertEqual(report["duplicate_label_rows"],2)
        a,b,c=report["records"][-3:]
        self.assertNotEqual(a["record_id"],b["record_id"])
        self.assertNotEqual(a["source_locator"],b["source_locator"])
        self.assertIn("DUPLICATE_PUBLISHER_ROW_LABEL",a["field_quality"]["issues"])
        self.assertIn("TITLE_CATEGORY_MISMATCH",c["field_quality"]["issues"])
        self.assertFalse(c["field_quality"]["publication_authorized"])
        self.assertEqual(c["field_quality"]["decision_metadata"],"PRIMARY_REGISTER_FIELDS_CHECKED")
        with TemporaryDirectory() as tmp:
            state={**empty(),**report}
            save(state,tmp)
            self.assertTrue(any(r["record_id"]==c["record_id"] for r in reference_leads("adm:92","CULTURE",tmp)))
            self.assertFalse(any(r["record_id"]==c["record_id"] for r in reference_leads("adm:92","FESTIVAL",tmp)))

    def test_depth_leads_use_actual_register_category_not_inferred_current_facts(self):
        from official_authority_review import catalogue_depth_candidates
        state={**empty(),**parse(HTML,today=date(2026,12,14)),
               "source_sha256":"a"*64,"checked_at":"2026-12-14T00:00:00+00:00",
               "status":"REFERENCE_REVIEW_REQUIRED"}
        leads=catalogue_depth_candidates(state,"adm:48","topic:25")
        self.assertEqual(len(leads),1)
        self.assertEqual(leads[0]["metadata"]["subject"],"Di sản C")
        self.assertFalse(leads[0]["claim_verified"])
        self.assertFalse(leads[0]["publication_authorized"])
        self.assertEqual(catalogue_depth_candidates(state,"adm:24","topic:25"),[])
        self.assertEqual(catalogue_depth_candidates(state,"adm:48","topic:20"),[])
        self.assertEqual(catalogue_depth_candidates({**state,"status":"SOURCE_UNAVAILABLE_OR_HELD"},"adm:48","topic:25"),[])

    def test_manually_reviewed_metadata_is_reusable_without_network(self):
        # Isolate the legacy contract from the retired historical file. The
        # synthetic input exists only during this test and never enters storage.
        import json
        from pathlib import Path
        from unittest.mock import patch
        import reviewed_official_register_metadata as metadata
        sample={"schema":"official-register-scoped-metadata-review-v1",
                "source_url":SOURCE,"reviewed_on":"2026-12-15",
                "access_mode":"MANUAL_PUBLIC_PAGE_REVIEW",
                "scope":"HISTORICAL_DESIGNATION_EXAMPLE_ONLY",
                "automatic_collection":False,"publication_authorized":False,
                "records":[{"row_label":n,"subject":"Mẫu kiểm thử "+n,
                            "decision_number":n+"/QĐ-BVHTTDL","decision_date":"2020-02-01",
                            "publisher_category":metadata.CATEGORY,
                            "historical_province":location,"entity_id":"adm:"+code}
                           for n,location,code in (("33","Lâm Đồng","68"),("480","Cần Thơ","92"),
                                                   ("482","An Giang","91"))]}
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/"synthetic.json"
            path.write_text(json.dumps(sample),encoding="utf8")
            with patch.object(metadata,"PACKET",path):
                self._check_reviewed_metadata()

    def test_absent_historical_packet_never_grants_evidence(self):
        from pathlib import Path
        from unittest.mock import patch
        import reviewed_official_register_metadata as metadata
        from official_authority_review import review_task
        with TemporaryDirectory() as tmp, patch.object(metadata,"PACKET",Path(tmp)/"absent.json"):
            report=review_task({"entity_id":"adm:68","topic_id":"topic:25","domain":"ECONOMY"})
        self.assertEqual(report["retained_scoped_metadata_count"],0)
        self.assertFalse(report["claim_verified"])
        self.assertFalse(report["publication_authorized"])

    def _check_reviewed_metadata(self):
        from reviewed_official_register_metadata import compile_claims,retained_metadata
        from official_authority_review import review_task
        claims=compile_claims()
        self.assertEqual({r["entity_id"] for r in claims},{"adm:68","adm:91","adm:92"})
        task={"entity_id":"adm:68","topic_id":"topic:25","domain":"ECONOMY"}
        rows=retained_metadata(task)
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]["metadata"]["row_label"],"33")
        self.assertFalse(rows[0]["automatic_collection"])
        self.assertFalse(rows[0]["publication_authorized"])
        self.assertFalse(rows[0]["current_status_verified"])
        report=review_task(task)
        self.assertEqual(report["retained_scoped_metadata_count"],1)
        self.assertFalse(report["publication_authorized"])
        self.assertEqual(retained_metadata({**task,"topic_id":"topic:20"}),[])
        self.assertEqual(retained_metadata({**task,"entity_id":"adm:46"}),[])
        self.assertEqual(retained_metadata({**task,"domain":"CURRENT"}),[])

    def test_real_checkpoint_routing_and_cooldown(self):
        clock=datetime(2026,12,14,tzinfo=timezone.utc)
        calls=[]
        def reader(url,limit):
            calls.append(url)
            return "User-agent: *\nAllow: /" if url==ROBOTS else HTML
        with TemporaryDirectory() as tmp:
            state,report=cycle(empty(),clock=clock,reader=reader)
            self.assertEqual(calls,[ROBOTS,SOURCE])
            self.assertEqual(report["records_retained"],4)
            save(state,tmp)
            self.assertEqual(load(tmp),state)
            self.assertEqual(len(reference_leads("adm:48","CULTURE",tmp)),2)
            self.assertEqual(len(reference_leads("adm:24","FESTIVAL",tmp)),1)
            self.assertEqual(reference_leads("adm:48","CURRENT",tmp),[])
            self.assertEqual(reference_leads("adm:12345","CULTURE",tmp),[])
            _,report=cycle(load(tmp),clock=clock+timedelta(hours=1),reader=reader)
            self.assertEqual(report["external_calls"],0)
            retained,report=cycle(load(tmp),clock=clock+timedelta(days=7),
                                  reader=lambda *_:"User-agent: *\nDisallow: /")
            self.assertEqual(report["external_calls"],1)
            self.assertEqual(len(retained["records"]),4)
            self.assertEqual(retained["status"],"SOURCE_UNAVAILABLE_OR_HELD")

if __name__=="__main__":
    unittest.main()
