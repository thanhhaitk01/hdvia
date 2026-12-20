"""One bounded, read-only original-file integrity sample.

No model call, discovery, redirects, warehouse write, or publication authority.
This sample checks the bytes of one explicitly reviewed public Commons file.
It does not certify image identity, currentness, or legal rights independently.
"""
import hashlib
import json
import urllib.request
from pathlib import Path

MEDIA_ID = "media-review-dragon-bridge-20260430"
URL = "https://upload.wikimedia.org/wikipedia/commons/e/e1/Dragon_Bridge%2C_Da_Nang%2C_2026_04_30_Reunification_Day_anniversary.jpg"
SHA1 = "82f083c562ca19895f19f6efb9b888893197a6a8"
SIZE = 285918
CAP = 1_000_000


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def integrity_matches(raw, mime, *, size=SIZE, sha1=SHA1):
    return (isinstance(raw, bytes) and 4 <= len(raw) <= CAP
            and mime == "image/jpeg" and len(raw) == size
            and raw[:3] == b"\xff\xd8\xff" and raw[-2:] == b"\xff\xd9"
            and hashlib.sha1(raw).hexdigest() == sha1)


def run():
    receipt = {"media_id": MEDIA_ID, "state": "NOT_RUN", "requests": 0,
               "publication_authorized": False, "identity_verified": False,
               "freshness_verified": False, "paid_ai_calls": 0}
    try:
        records = json.loads(Path("data/warehouse/media_index.json").read_text(encoding="utf-8"))["records"]
        rows = [r for r in records if r.get("media_id") == MEDIA_ID]
        if len(rows) != 1:
            raise ValueError("Missing or duplicate reviewed candidate")
        row = rows[0]
        reference = row.get("original_file_reference", {})
        if (row.get("status") != "CANDIDATE" or row.get("verified") is not False
                or reference.get("original_url") != URL or reference.get("sha1") != SHA1
                or reference.get("bytes") != SIZE or reference.get("mime") != "image/jpeg"
                or reference.get("publication_authorized") is not False):
            raise ValueError("Source reference mismatch")
        request = urllib.request.Request(URL, headers={"User-Agent":
            "HDVIA-QA/1.0 (https://github.com/thanhhaitk01/hdvia; one reviewed Commons original)",
            "Accept":"image/jpeg", "Accept-Encoding":"identity"})
        opener = urllib.request.build_opener(NoRedirect())
        receipt["requests"] = 1
        with opener.open(request, timeout=8) as response:
            if response.status != 200 or response.geturl() != URL:
                raise ValueError("Unexpected response")
            mime = response.headers.get_content_type()
            length = response.headers.get("Content-Length")
            if length is not None and int(length) != SIZE:
                raise ValueError("Unexpected size")
            raw = response.read(CAP + 1)
        matched = integrity_matches(raw, mime)
        receipt.update(state="ORIGINAL_BYTES_MATCH_SOURCE" if matched else "ORIGINAL_BYTES_MISMATCH",
                       bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest() if matched else None,
                       source_sha1_matches=matched)
    except Exception as exc:
        receipt.update(state="ORIGINAL_CHECK_UNAVAILABLE", error_class=type(exc).__name__)
    print("PUBLIC_MEDIA_ORIGINAL_RECEIPT " + json.dumps(receipt, sort_keys=True))
    return receipt


if __name__ == "__main__":
    run()
