import hashlib
from qa.media_original_receipt import integrity_matches, NoRedirect


def test_sample_integrity_checks_actual_bytes_and_mime():
    raw = b"\xff\xd8\xffsynthetic-jpeg-marker\xff\xd9"
    expected = {"size":len(raw),"sha1":hashlib.sha1(raw).hexdigest()}
    assert integrity_matches(raw,"image/jpeg",**expected)
    assert not integrity_matches(raw,"text/html",**expected)
    assert not integrity_matches(raw+b"x","image/jpeg",**expected)
    assert not integrity_matches(raw.replace(b"synthetic",b"different"),"image/jpeg",**expected)
    assert not integrity_matches(b"x"*1_000_001,"image/jpeg",size=1_000_001,sha1="x")
    assert NoRedirect().redirect_request(None,None,302,"",{}, "https://example.invalid") is None


def test_retained_integrity_is_bound_to_reference_but_not_publication():
    import json
    from pathlib import Path
    from copy import deepcopy
    from media_warehouse import retained_original_integrity, media_is_publishable
    doc=json.loads((Path(__file__).resolve().parents[1]/"data/warehouse/media_index.json").read_text(encoding="utf-8"))
    row=next(r for r in doc["records"] if r["media_id"]=="media-review-dragon-bridge-20260430")
    assert retained_original_integrity(row)
    assert not media_is_publishable(row)
    # Integrity alone cannot confer permission, even with approval flags.
    pre_visual={**row,"evidence":{},"verified":True,"status":"VERIFIED"}
    assert not media_is_publishable(pre_visual)
    for key,value in (("original_url","https://example.invalid/replaced.jpg"),
                      ("source_revision_url","https://example.invalid/changed"),
                      ("sha1","f"*40),("bytes",1)):
        changed=deepcopy(row)
        changed["original_file_reference"][key]=value
        assert not retained_original_integrity(changed)
    changed=deepcopy(row)
    changed["original_integrity_receipt"]["publication_authorized"]=True
    assert not retained_original_integrity(changed)


def test_dragon_bridge_recognition_does_not_equate_landmark_and_city():
    import json
    from pathlib import Path
    from knowledge_recognition import recognize
    from media_warehouse import media_is_publishable, retained_original_integrity
    for q in ("Ảnh Cầu Rồng Đà Nẵng", "Ảnh Cầu Rồng ở Đà Nẵng", "Dragon Bridge Da Nang"):
        result=recognize(q)
        assert not result["ambiguities"]
        assert [r["entity_id"] for r in result["entities"]]==["poi:dragon-bridge-da-nang"]
    city=recognize("Đà Nẵng")
    assert all(r["entity_id"]!="poi:dragon-bridge-da-nang" for r in city["entities"])
    doc=json.loads((Path(__file__).resolve().parents[1]/"data/warehouse/media_index.json").read_text(encoding="utf-8"))
    row=next(r for r in doc["records"] if r["media_id"]=="media-review-dragon-bridge-20260430")
    assert row["subject_review_reference"]["candidate_subject_id"]=="poi:dragon-bridge-da-nang"
    assert row["subject_review_reference"]["related_destination_id"]=="dst:da-nang"
    assert row["subject_review_reference"]["image_identity_approved"] is False
    assert retained_original_integrity(row)
    assert not media_is_publishable(row)


def test_real_reviewed_dragon_bridge_image_answer_in_isolated_qa(tmp_path, monkeypatch):
    """The actual source remains held; synthetic approval tests the answer route."""
    import json
    from pathlib import Path
    from copy import deepcopy
    import media_warehouse as warehouse
    from conversation_engine import ConversationIntelligenceEngine
    doc=json.loads((Path(__file__).resolve().parents[1]/"data/warehouse/media_index.json").read_text(encoding="utf-8"))
    original=next(r for r in doc["records"] if r["media_id"]=="media-review-dragon-bridge-20260430")
    assert original["status"]=="CANDIDATE" and original["verified"] is False
    assert original["qa_visual_review"]["publication_authorized"] is False
    assert warehouse.retained_original_integrity(original)
    assert warehouse.pixel_verification_passes(original)
    assert not warehouse.media_is_publishable(original)
    held=deepcopy(original)
    held.update(verified=True,status="VERIFIED")
    assert not warehouse.media_is_publishable(held)
    # Use a distinct artificial record to test the positive read path.
    # No flags or provenance of the real source are changed.
    approved=warehouse.build_media_record(
        entity_id="poi:dragon-bridge-da-nang",entity_name="Cầu Rồng",
        candidate={"url":"https://example.invalid/qa-bridge.jpg",
                   "source_url":"https://example.invalid/qa-file",
                   "license":"CC0","artist":"QA fixture creator"},
        score=95,confidence="HIGH",
        evidence={"visual_verification":{"status":"VERIFIED","score":95,"verdict":"MATCH",
                  "observed_subjects":["Cầu Rồng"],"contradictions":[]}})
    assert warehouse.media_is_publishable(approved)
    path=tmp_path/"media-index.json"
    path.write_text(json.dumps({"records":[held]}),encoding="utf-8")
    monkeypatch.setattr(warehouse,"MEDIA_INDEX",path)
    engine=ConversationIntelligenceEngine()
    def denied(*args,**kwargs):
        raise AssertionError("external request forbidden in image QA")
    import socket
    monkeypatch.setattr(socket.socket,"connect",denied)
    monkeypatch.setattr(socket,"getaddrinfo",denied)
    assert warehouse.verified_images_for_entity("poi:dragon-bridge-da-nang","Cầu Rồng")["images"]==[]
    path.write_text(json.dumps({"records":[approved]}),encoding="utf-8")
    answer=engine.answer("Ảnh đại diện Cầu Rồng Đà Nẵng",allow_inline_research=False)
    assert answer["intent"]=="MEDIA" and answer["data_status"]=="VERIFIED"
    assert answer["media_evidence"][0]["entity_id"]=="poi:dragon-bridge-da-nang"
    assert answer["media_evidence"][0]["url"]==approved["url"]
    assert "QA fixture creator" in answer["answer"]
    latest=engine.answer("Ảnh đại diện mới nhất Cầu Rồng Đà Nẵng",allow_inline_research=False)
    assert latest["data_status"]=="PARTIAL" and latest["media_freshness_verified"] is False
    assert latest["answer_scope_gaps"]
    assert warehouse.verified_images_for_entity("dst:da-nang","Đà Nẵng")["images"]==[]
    # A temporary revocation must prevent the very same image from being selected.
    path.write_text(json.dumps({"records":[{**approved,"status":"REVOKED","verified":False}]}))
    assert warehouse.verified_images_for_entity("poi:dragon-bridge-da-nang","Cầu Rồng")["images"]==[]
