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
