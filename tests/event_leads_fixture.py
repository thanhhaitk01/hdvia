import json
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import event_reference_leads
from selfqa_feedback_loop import offline


@contextmanager
def synthetic_event_leads():
    """Temporarily load eight invented, unpublished research leads."""
    source_root = "https://hdvia-qa.invalid.gov.vn/events"
    entity_ids = [
        "dst:da-nang", "dst:hoi-an", "dst:hue", "dst:da-lat",
        "qa:place-5", "qa:place-6", "qa:place-7", "qa:place-8",
    ]
    records = [
        {
            "entity_id": entity_id,
            "subject": f"Địa điểm QA {index}",
            "title": f"Chương trình QA {index}",
            "start": "2026-12-18",
            "end": "2026-12-23",
            "scope": "Phạm vi giả lập cho kiểm thử",
            "source_urls": [f"{source_root}/{index}"],
            "observed_on": "2026-12-10",
            "review_due": "2026-12-13",
            "status": "HOLD_FULL_TEXT_REVIEW",
            "evidence_level": "SEARCH_SNIPPET_ONLY",
            "publication_authorized": False,
        }
        for index, entity_id in enumerate(entity_ids, 1)
    ]
    da_nang, hoi_an, hue, da_lat = records[:4]
    da_nang.update(start="2026-12-28", end="2027-01-02")
    index_url = f"{source_root}/plan"
    attachment_url = f"{source_root}/plan.pdf"
    for row, venue, pages in (
        (da_nang, "Sân khấu QA A", [1, 4]),
        (hoi_an, "Vườn trưng bày QA B", [2, 7]),
    ):
        row["source_urls"].extend([index_url, attachment_url])
        row["document_review"] = {
            "state": "RENDERED_PAGES_REVIEWED_BYTES_UNAVAILABLE",
            "document_number": "QA-014/KH",
            "issued_on": "2026-12-09",
            "reviewed_on": "2026-12-13",
            "index_url": index_url,
            "attachment_url": attachment_url,
            "pages": pages,
            "summary": f"Thông báo giả lập cho {venue}",
            "original_bytes_verified": False,
            "signature_verified": False,
            "latest_revision_verified": False,
            "publication_authorized": False,
        }

    for row in (da_nang, hoi_an, hue, da_lat):
        row["publisher_page_review"] = {
            "state": "PUBLISHER_PAGE_READ_ANNOUNCEMENT_ONLY",
            "reviewed_on": "2026-12-14",
            "source_url": row["source_urls"][0],
            "scope_summary": "Trang thông báo giả lập",
            "latest_revision_verified": False,
            "live_confirmed": False,
            "publication_authorized": False,
        }

    hue.update(start="2026-12-16", end="2026-12-21")
    alternative_url = "https://hdvia-alt.invalid.gov.vn/events/3"
    hue["source_urls"].append(alternative_url)
    hue["schedule_conflict"] = {
        "state": "HOLD_SCHEDULE_RECONCILIATION",
        "reviewed_on": "2026-12-13",
        "publication_authorized": False,
        "source_records": [
            {"url": alternative_url, "start": "2026-12-09", "end": "2026-12-25",
             "published_on": "2026-12-12"},
            {"url": hue["source_urls"][0], "start": "2026-12-16", "end": "2026-12-21",
             "published_on": "2026-12-10"},
        ],
    }

    snapshot = {"version": 1, "publication_authorized": False, "records": records}
    with offline(), TemporaryDirectory() as temp:
        path = Path(temp) / "events.json"
        path.write_text(json.dumps(snapshot, ensure_ascii=False), encoding="utf-8")
        with patch.object(event_reference_leads, "FILE", path):
            yield path, snapshot
