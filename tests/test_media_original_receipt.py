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
    assert not media_is_publishable({**row,"verified":True,"status":"VERIFIED"})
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
