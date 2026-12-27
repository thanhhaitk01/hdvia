import unittest
from media_warehouse import (
    build_media_record, license_reuse_allowed, media_is_publishable,
    pixel_verification_passes,
)


def visual(**changes):
    value={"status":"VERIFIED","score":95,"verdict":"MATCH",
           "observed_subjects":["Imperial City of Hue"],"contradictions":[]}
    value.update(changes)
    return value


class MediaTruthPublicationGateTests(unittest.TestCase):
    def test_license_policy_allows_reusable_cc_and_public_domain(self):
        for license_name in ("CC BY 4.0","CC BY-SA 2.0","CC0","Public Domain Mark"):
            self.assertTrue(license_reuse_allowed(license_name), license_name)

    def test_license_policy_rejects_nc_nd_and_unknown(self):
        for license_name in ("CC BY-NC 4.0","CC BY-ND 4.0","REVIEW_REQUIRED",""):
            self.assertFalse(license_reuse_allowed(license_name), license_name)

    def test_pixel_verification_requires_explicit_match_and_observed_subject(self):
        self.assertTrue(pixel_verification_passes({"visual_verification":visual()}))
        self.assertFalse(pixel_verification_passes({"visual_verification":visual(score=84)}))
        self.assertFalse(pixel_verification_passes({"visual_verification":visual(verdict="MISMATCH")}))
        self.assertFalse(pixel_verification_passes({"visual_verification":visual(observed_subjects=[])}))
        self.assertFalse(pixel_verification_passes({"visual_verification":visual(contradictions=["wrong place"])}))

    def test_media_record_is_not_verified_by_confidence_alone(self):
        candidate={"url":"https://img.example/hue.jpg","source_url":"https://commons.wikimedia.org/wiki/File:Hue.jpg",
                   "license":"CC BY-SA 2.0","_source":"wikimedia","artist":"QA fixture creator"}
        record=build_media_record(entity_id="hue",entity_name="Huế",candidate=candidate,
                                  score=96,confidence="HIGH",evidence={})
        self.assertFalse(record["verified"])
        self.assertEqual(record["status"],"CANDIDATE")

    def test_media_record_requires_pixel_https_and_reusable_rights(self):
        candidate={"url":"https://img.example/hue.jpg","source_url":"https://commons.wikimedia.org/wiki/File:Hue.jpg",
                   "license":"CC BY-SA 2.0","_source":"wikimedia","artist":"QA fixture creator"}
        record=build_media_record(entity_id="hue",entity_name="Huế",candidate=candidate,
                                  score=96,confidence="HIGH",evidence={"visual_verification":visual()})
        self.assertTrue(record["verified"])
        self.assertTrue(media_is_publishable(record))
        bad=build_media_record(entity_id="hue",entity_name="Huế",
            candidate={**candidate,"license":"CC BY-NC 4.0"},score=96,confidence="HIGH",
            evidence={"visual_verification":visual()})
        self.assertFalse(bad["verified"])

    def test_publishability_rejects_http_and_unverified_records(self):
        record={"verified":True,"url":"http://img.example/hue.jpg",
                "source_url":"https://commons.wikimedia.org/wiki/File:Hue.jpg",
                "license":"CC BY-SA 2.0","visual_verification":visual()}
        self.assertFalse(media_is_publishable(record))
        record["url"]="https://img.example/hue.jpg"
        record["verified"]=False
        self.assertFalse(media_is_publishable(record))


    def test_attribution_required_licence_cannot_pass_without_creator(self):
        from media_warehouse import review_reasons
        base={"url":"https://example.invalid/qa.jpg","source_url":"https://example.invalid/source",
              "license":"CC BY-SA 4.0","_source":"qa"}
        for artist in (None,"","  ","unknown","không rõ"):
            with self.subTest(artist=artist):
                rec=build_media_record(entity_id="qa:place",entity_name="QA",candidate={**base,"artist":artist},
                    score=95,confidence="HIGH",evidence={"visual_verification":visual()})
                self.assertFalse(rec["verified"])
                self.assertIn("ATTRIBUTION_REVIEW_REQUIRED",review_reasons(rec))
                self.assertFalse(media_is_publishable({**rec,"verified":True}))
        for licence in ("CC0","Public Domain Mark"):
            rec=build_media_record(entity_id="qa:place",entity_name="QA",candidate={**base,"license":licence},
                score=95,confidence="HIGH",evidence={"visual_verification":visual()})
            self.assertTrue(media_is_publishable(rec))

    def test_acquisition_preserves_creator_and_blocks_missing_creator(self):
        from unittest.mock import patch, Mock
        import media_acquisition
        base={"ok":True,"image_url":"https://example.invalid/qa.jpg","source_url":"https://example.invalid/source",
              "entity_id":"Q36167","source":"qa","score":95,"confidence":"HIGH",
              "visual_verification":visual(observed_subjects=["Huế"]),"provenance":{"license":"CC BY 4.0"}}
        for artist,expected in (("QA creator",1),(None,0)):
            adapter=Mock()
            adapter.geocode.return_value={"ok":False}
            entity=Mock()
            entity.resolve.return_value={"confidence":"HIGH","wikidata":{"id":"Q36167","label":"Huế"}}
            resolver=Mock()
            resolver.resolve.return_value={**base,"artist":artist}
            with patch.object(media_acquisition,"OpenAPIAdapter",return_value=adapter), patch.object(media_acquisition,"EntityResolver",return_value=entity), patch.object(media_acquisition,"VerifiedImageResolver",return_value=resolver), patch.object(media_acquisition,"upsert_records",return_value={"changed":expected}) as store:
                result=media_acquisition.run(["Huế"])
                self.assertEqual(result["verified"],expected)
                self.assertEqual(result["errors"],[])
                if expected:
                    self.assertEqual(store.call_args.args[0][0]["artist"],artist)
                    self.assertEqual(store.call_args.args[0][0]["entity_id"],"dst:hue")
                    self.assertEqual(store.call_args.args[0][0]["provider_entity_id"],"Q36167")
                else:
                    store.assert_not_called()


    def test_media_requires_entity_identifier(self):
        from media_warehouse import review_reasons
        candidate={"url":"https://example.invalid/qa.jpg","source_url":"https://example.invalid/source",
                   "license":"CC BY 4.0","artist":"QA creator"}
        for missing in ("", "  ", "unknown", "none", "unresolved"):
            with self.subTest(entity_id=missing):
                rec=build_media_record(entity_id=missing,entity_name="QA",candidate=candidate,
                    score=95,confidence="HIGH",evidence={"visual_verification":visual()})
                self.assertFalse(rec["verified"])
                self.assertFalse(media_is_publishable({**rec,"verified":True}))
                self.assertIn("ENTITY_ID_MISSING",review_reasons(rec))
        rec=build_media_record(entity_id="qa:place",entity_name="QA",candidate=candidate,
            score=95,confidence="HIGH",evidence={"visual_verification":visual()})
        self.assertTrue(media_is_publishable(rec))

    def test_pixel_score_and_subject_payload_are_bounded(self):
        for invalid in (101, -1, float("inf"), float("nan"), "Infinity", "not-a-number"):
            with self.subTest(score=invalid):
                self.assertFalse(pixel_verification_passes({"visual_verification":visual(score=invalid)}))
        for invalid in ([None],[{}],[123],[" "],[]):
            with self.subTest(observed=invalid):
                self.assertFalse(pixel_verification_passes({"visual_verification":visual(observed_subjects=invalid)}))
        for score in (85,100):
            self.assertTrue(pixel_verification_passes({"visual_verification":visual(score=score)}))


    def test_explicit_manual_hold_survives_top_level_flag_changes(self):
        candidate={"url":"https://example.invalid/a.jpg","source_url":"https://example.invalid/file",
                   "license":"CC0","artist":"QA"}
        record=build_media_record(entity_id="qa:place",entity_name="QA",candidate=candidate,
                                  score=95,confidence="HIGH",evidence={"visual_verification":visual()})
        self.assertTrue(media_is_publishable(record))
        for key in ("manual_source_review","identity_binding","qa_visual_review"):
            self.assertFalse(media_is_publishable({**record,key:{"publication_authorized":False}}))
        self.assertFalse(media_is_publishable({**record,"publication_authorized":False}))
        self.assertFalse(media_is_publishable({**record,"evidence":{
            "visual_verification":visual(publication_authorized=False)}}))

    def test_blocked_status_overrides_positive_visual_evidence(self):
        candidate = {"url": "https://example.invalid/a.jpg",
                     "source_url": "https://example.invalid/file",
                     "license": "CC BY 4.0", "artist": "QA creator"}
        rec = build_media_record(entity_id="qa:place", entity_name="QA",
            candidate=candidate, score=95, confidence="HIGH",
            evidence={"visual_verification": visual()})
        self.assertTrue(media_is_publishable(rec))
        for status in ("REJECTED", "REVOKED", "QUARANTINED", "CANDIDATE"):
            self.assertFalse(media_is_publishable({**rec, "status": status}))

    def test_automated_upsert_retains_blocked_record_and_source(self):
        import json
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        import media_warehouse as warehouse
        old = {"media_id": "blocked", "entity_id": "qa:place",
               "source_url": "https://example.invalid/file", "status": "REJECTED",
               "verified": False, "reason": "wrong entity"}
        incoming = {**old, "status": "VERIFIED", "verified": True}
        alternate = {**incoming, "media_id": "alternate"}
        other = {**incoming, "media_id": "other",
                 "source_url": "https://example.invalid/other"}
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "media.json"
            path.write_text(json.dumps({"records": [old]}))
            with patch.object(warehouse, "MEDIA_INDEX", path):
                result = warehouse.upsert_records([incoming, alternate, other])
            self.assertEqual(result["blocked"], 2)
            self.assertEqual(result["changed"], 1)
            self.assertEqual(json.loads(path.read_text())["records"], [old, other])

    def test_corrupt_index_and_interrupted_replace_preserve_bytes(self):
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        import media_warehouse as warehouse
        record = {"media_id": "new", "status": "CANDIDATE"}
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "media.json"
            with patch.object(warehouse, "MEDIA_INDEX", path):
                path.write_text("{broken")
                with self.assertRaises(ValueError):
                    warehouse.upsert_records([record])
                self.assertEqual(path.read_text(), "{broken")
                original = '{"records": []}'
                path.write_text(original)
                with patch.object(Path, "replace", side_effect=OSError("fixture")):
                    with self.assertRaises(OSError):
                        warehouse.upsert_records([record])
                self.assertEqual(path.read_text(), original)
                self.assertEqual(list(Path(directory).iterdir()), [path])


    def test_inventory_audit_counts_exact_records_and_never_infers_pixel_match(self):
        import json
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        import media_warehouse as warehouse
        records = [
            {"media_id":"held","entity_name":"Huế","status":"REJECTED","verified":False},
            {"media_id":"pending","entity_name":"Huế","status":"CANDIDATE","verified":False},
            {"media_id":"other","entity_name":"Hà Nội","status":"REJECTED","verified":False},
        ]
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/"index.json"
            path.write_text(json.dumps({"records":records}),encoding="utf-8")
            with patch.object(warehouse,"MEDIA_INDEX",path):
                audit=warehouse.audit_inventory("Huế")
                self.assertEqual(audit["total"],2)
                self.assertEqual(audit["blocked"],1)
                self.assertEqual(audit["publishable"],0)
                self.assertEqual(audit["issue_counts"]["PIXEL_PROOF_MISSING_OR_FAILED"],2)
                self.assertEqual(audit["pixel_checks_performed"],0)
                self.assertEqual(warehouse.audit_inventory("Đà Lạt")["total"],0)
                path.write_text("{broken",encoding="utf-8")
                self.assertIsNone(warehouse.audit_inventory("Huế"))

    def test_conversation_audit_is_scoped_and_does_not_claim_latest_images(self):
        from unittest.mock import patch
        from conversation_engine import ConversationIntelligenceEngine
        engine=ConversationIntelligenceEngine()
        places=[{"name":"Huế"}]
        rec={"entities":[{"name":"Huế","is_geographic":True,"entity_id":"dst:hue"}]}
        audit={"total":2,"blocked":1,"publishable":0,"inventory_sha256":"a"*64,
               "issue_counts":{"PIXEL_PROOF_MISSING_OR_FAILED":2},
               "pixel_checks_performed":0}
        with patch("knowledge_recognition.recognize",return_value=rec), \
                patch("media_warehouse.read_inventory_audit",return_value=("READ", audit)) as inspect, \
                patch.object(engine,"_answer_scope",return_value={}), \
                patch.object(engine,"_query_contract",return_value={}):
            result=engine._media_inventory_answer("Kiểm tra kho ảnh Huế có ảnh thiếu nguồn không?",
                                                 "MEDIA",["MEDIA"],places)
            self.assertEqual(result["data_status"], "REFERENCE")
            self.assertEqual(result["knowledge_evidence"], [])
            self.assertTrue(result["answer_scope_gaps"])
            self.assertIn("2 hồ sơ thiếu hoặc không đạt xác minh trực quan",result["answer"])
            self.assertEqual(result["media_inventory_audit"]["pixel_checks_performed"],0)
            self.assertIsNone(engine._media_inventory_answer("Ảnh mới nhất Huế?",
                                                             "MEDIA",["MEDIA"],places))
            inspect.assert_called_once_with("Huế")

if __name__ == "__main__":
    unittest.main()


def test_media_url_and_license_text_do_not_bypass_gate():
    from media_warehouse import review_reasons
    base={"url":"https://img.example/a.jpg","source_url":"https://example.invalid/source",
          "license":"CC BY 4.0","artist":"QA creator"}
    for bad in ("https://","https://user:pass@example.invalid/a","https://example.invalid:bad/a",
                "https://example.invalid/a b","https://example.invalid\\a"):
        for key in ("url","source_url"):
            rec=build_media_record(entity_id="qa:place",entity_name="QA",candidate={**base,key:bad},
                score=95,confidence="HIGH",evidence={"visual_verification":visual()})
            assert not rec["verified"]
            assert not media_is_publishable({**rec,"verified":True,"status":"VERIFIED"})
            assert review_reasons(rec)
    assert not license_reuse_allowed("Not public domain")
    assert not license_reuse_allowed("Public domain claim unconfirmed")


def test_approved_image_consumer_uses_exact_id_and_retains_freshness_gap(tmp_path,monkeypatch):
    import json
    import media_warehouse as warehouse
    from conversation_engine import ConversationIntelligenceEngine
    from self_qa_loop import evaluate_case
    base={"url":"https://img.example/a.jpg","source_url":"https://example.invalid/source",
          "license":"CC BY 4.0","artist":"QA creator","title":"QA image"}
    def rec(eid,**changes):
        return build_media_record(entity_id=eid,entity_name="Huế",candidate={**base,**changes},
            score=95,confidence="HIGH",evidence={"visual_verification":visual()})
    good=rec("dst:hue")
    other=rec("dst:other",url="https://img.example/b.jpg")
    blocked={**rec("dst:hue",url="https://img.example/c.jpg",source_url="https://example.invalid/revoked-source"),"status":"REVOKED"}
    candidate={**rec("dst:hue",url="https://img.example/d.jpg"),"verified":False,"status":"CANDIDATE"}
    path=tmp_path/"index.json"
    path.write_text(json.dumps({"records":[good,other,blocked,candidate]}),encoding="utf-8")
    monkeypatch.setattr(warehouse,"MEDIA_INDEX",path)
    result=warehouse.verified_images_for_entity("dst:hue","Huế")
    assert [r["media_id"] for r in result["images"]]==[good["media_id"]]
    assert not result["freshness_verified"] and not result["external_calls"]
    engine=ConversationIntelligenceEngine()
    entity={"entity_id":"dst:hue","name":"Huế","is_geographic":True}
    monkeypatch.setattr(engine,"recognition",lambda q:{"entities":[entity]})
    monkeypatch.setattr(engine,"_answer_scope",lambda *a:{})
    monkeypatch.setattr(engine,"_query_contract",lambda *a:{})
    answer=engine._verified_media_answer("Ảnh đại diện Huế","MEDIA",["MEDIA"],[entity])
    assert answer["data_status"]=="VERIFIED" and len(answer["media_evidence"])==1
    assert "QA creator" in answer["answer"]
    latest=engine._verified_media_answer("Ảnh đại diện chính xác và cập nhật nhất của Huế là những ảnh nào?","MEDIA",["MEDIA"],[entity])
    assert latest["data_status"]=="PARTIAL" and latest["answer_scope_gaps"]
    assert not evaluate_case(latest["query"],"MEDIA",latest)["ok"]
    both=engine._verified_media_answer("Ảnh/video đại diện nào xác thực đúng Huế và có nguồn rõ ràng?","MEDIA",["MEDIA"],[entity])
    assert both["data_status"]=="PARTIAL" and "video đã xác minh" in both["answer_scope_gaps"]
    assert engine._verified_media_answer("Ảnh Huế","MEDIA",["MEDIA"],[{**entity,"entity_id":"dst:other"}]) is None
    # Distinct file URLs on a revoked source must also remain blocked.
    revoked_same_source={**rec("dst:hue",url="https://img.example/replacement.jpg"),"status":"REVOKED"}
    path.write_text(json.dumps({"records":[good,revoked_same_source]}))
    assert not warehouse.verified_images_for_entity("dst:hue","Huế")["images"]
    path.write_text(json.dumps({"records":[good,{**good,"media_id":"qa-revocation","status":"REVOKED"}]}))
    assert not warehouse.verified_images_for_entity("dst:hue","Huế")["images"]
    path.write_text("{bad")
    assert warehouse.verified_images_for_entity("dst:hue","Huế") is None


def test_media_identity_binding_holds_conflicting_or_generic_subjects():
    from media_acquisition import canonical_media_subject
    provider={"confidence":"HIGH","wikidata":{"id":"Q36167","label":"Huế"}}
    result={"entity_id":"Q36167","visual_verification":visual(observed_subjects=["Huế"])}
    binding=canonical_media_subject("Huế",provider,result)
    assert binding["entity_id"]=="dst:hue" and binding["provider_entity_id"]=="Q36167"
    assert canonical_media_subject("Huế",provider,{**result,"entity_id":"Q1858"}) is None
    assert canonical_media_subject("Huế",{**provider,"wikidata":{"id":"Q36167","label":"Hà Nội"}},result) is None
    assert canonical_media_subject("Huế",provider,{**result,"visual_verification":visual(observed_subjects=["Một tòa nhà"])}) is None
    assert canonical_media_subject("Huế",{**provider,"confidence":"MEDIUM"},result) is None
    assert canonical_media_subject("Thành phố Huế",provider,result) is None


def test_external_id_revocation_blocks_canonical_reacquisition(tmp_path,monkeypatch):
    import json
    import media_warehouse as warehouse
    candidate={"url":"https://img.example/a.jpg","source_url":"https://example.invalid/source",
               "license":"CC0","title":"QA image"}
    def record(eid):
        return build_media_record(entity_id=eid,entity_name="Huế",candidate=candidate,
                   score=95,confidence="HIGH",evidence={"visual_verification":visual()})
    blocked={**record("Q36167"),"status":"REVOKED","verified":False}
    canonical={**record("dst:hue"),"provider_entity_id":"Q36167"}
    path=tmp_path/"index.json"
    monkeypatch.setattr(warehouse,"MEDIA_INDEX",path)
    path.write_text(json.dumps({"records":[blocked,canonical]}))
    assert warehouse.verified_images_for_entity("dst:hue","Huế")["images"]==[]
    path.write_text(json.dumps({"records":[blocked]}))
    assert warehouse.upsert_records([canonical])["blocked"]==1
    assert len(json.loads(path.read_text())["records"])==1


def test_manual_preview_reference_cannot_bypass_image_publication_gate():
    rec=build_media_record(entity_id="dst:hue",entity_name="Huế",
        candidate={"url":"https://img.example/a.jpg","source_url":"https://example.invalid/source",
                   "license":"CC0"},score=95,confidence="HIGH",evidence={})
    rec["manual_source_review"]={"status":"REVIEWED_REFERENCE_ONLY",
                                 "original_bytes_checked":False,"publication_authorized":False}
    assert not media_is_publishable(rec)
    assert not media_is_publishable({**rec,"verified":True,"status":"VERIFIED"})


def test_commons_file_variants_are_deduplicated_and_revocation_propagates(tmp_path,monkeypatch):
    import json
    import media_warehouse as warehouse
    source="https://commons.wikimedia.org/wiki/File:Huế_view.jpg"
    alias="https://commons.wikimedia.org/wiki/File%3AHu%E1%BA%BF%20view.jpg"
    def rec(url, page):
        return build_media_record(entity_id="dst:hue",entity_name="Huế",
            candidate={"url":url,"source_url":page,"license":"CC0"},score=95,
            confidence="HIGH",evidence={"visual_verification":visual()})
    a=rec("https://img.example/a.jpg",source)
    b=rec("https://img.example/b.jpg",alias)
    assert warehouse.commons_file_key(source)==warehouse.commons_file_key(alias)
    assert warehouse.commons_file_key("https://commons.wikimedia.org/wiki/Category:Huế") is None
    path=tmp_path/"index.json"
    monkeypatch.setattr(warehouse,"MEDIA_INDEX",path)
    path.write_text(json.dumps({"records":[a,b]}))
    assert len(warehouse.verified_images_for_entity("dst:hue","Huế")["images"])==1
    path.write_text(json.dumps({"records":[a,{**b,"status":"REVOKED","verified":False}]}))
    assert warehouse.verified_images_for_entity("dst:hue","Huế")["images"]==[]
    path.write_text(json.dumps({"records":[{**b,"status":"REVOKED","verified":False}]}))
    assert warehouse.upsert_records([a])["blocked"]==1
