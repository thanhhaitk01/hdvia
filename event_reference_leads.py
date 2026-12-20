"""Read-only event leads from public search, never verified schedules."""
import json
from pathlib import Path
from datetime import datetime, date
import re
from zoneinfo import ZoneInfo
from functools import lru_cache
from urllib.parse import urlsplit

FILE = Path(__file__).resolve().parent / "data/acquisition/event_reference_leads_v1.json"

def _load():
    # Changes on disk, including replacement or deletion, invalidate the
    # cached snapshot. A failed read never returns the old event leads.
    try:
        stat = FILE.stat()
        if stat.st_size > 256000:
            return ()
        return _load_revision(str(FILE),stat.st_dev,stat.st_ino,stat.st_size,stat.st_mtime_ns,stat.st_ctime_ns)
    except OSError:
        return ()


@lru_cache(maxsize=1)
def _load_revision(path,device,inode,size,mtime,ctime):
    try:
        with Path(path).open("rb") as stream:
            raw=stream.read(256001)
        if len(raw)>256000:
            return ()
        stat=Path(path).stat()
        if (stat.st_dev,stat.st_ino,stat.st_size,stat.st_mtime_ns,stat.st_ctime_ns)!=(device,inode,size,mtime,ctime):
            return ()
        doc = json.loads(raw)
        if doc.get("version") != 1 or doc.get("publication_authorized") is not False:
            return ()
        rows = []
        seen = set()
        for r in doc["records"]:
            if (r.get("publication_authorized") is not False
                    or r.get("status") != "HOLD_FULL_TEXT_REVIEW"
                    or r.get("evidence_level") != "SEARCH_SNIPPET_ONLY"):
                return ()
            start, end, seen_on, due = (date.fromisoformat(r[k]) for k in
                                        ("start", "end", "observed_on", "review_due"))
            if not start <= end or not seen_on <= due <= end:
                return ()
            key = (r["entity_id"], r["title"], r["start"])
            if key in seen:
                return ()
            seen.add(key)
            urls = r["source_urls"]
            if not isinstance(urls, list) or not urls or len(urls) > 5:
                return ()
            for url in urls:
                p = urlsplit(url)
                if p.scheme != "https" or not p.hostname or p.username or p.password:
                    return ()
            row={k:r[k] for k in ("entity_id","subject","title","start","end",
                                   "scope","source_urls","observed_on","review_due")}
            # A rendered-page review is stronger research context than a
            # search snippet, but not proof of original bytes or current status.
            review=r.get("document_review")
            if review is not None:
                if (not isinstance(review,dict)
                        or review.get("state")!="RENDERED_PAGES_REVIEWED_BYTES_UNAVAILABLE"
                        or any(review.get(k) is not False for k in
                            ("original_bytes_verified","signature_verified",
                             "latest_revision_verified","publication_authorized"))
                        or review.get("index_url") not in urls
                        or review.get("attachment_url") not in urls
                        or not (urlsplit(review["index_url"]).hostname or "").endswith(".gov.vn")
                        or not isinstance(review.get("pages"),list)
                        or not 1<=len(review["pages"])<=20
                        or any(type(p) is not int or not 1<=p<=1000 for p in review["pages"])
                        or not all(isinstance(review.get(k),str) and 0<len(review[k])<=1000
                                   for k in ("document_number","summary"))
                        or not date.fromisoformat(review["issued_on"])<=date.fromisoformat(review["reviewed_on"])<=due):
                    return ()
                row["document_review"]={k:review[k] for k in
                    ("state","document_number","issued_on","reviewed_on","index_url",
                     "attachment_url","pages","summary","original_bytes_verified",
                     "signature_verified","latest_revision_verified","publication_authorized")}
            page_review=r.get("publisher_page_review")
            if page_review is not None:
                # A readable publisher page is evidence of an announcement,
                # not proof of the latest version, actual occurrence or consent
                # to publish. Do not silently extend the scheduled review date.
                if (not isinstance(page_review,dict)
                        or page_review.get("state")!="PUBLISHER_PAGE_READ_ANNOUNCEMENT_ONLY"
                        or any(page_review.get(k) is not False for k in
                               ("latest_revision_verified","live_confirmed","publication_authorized"))
                        or page_review.get("source_url") not in urls
                        or not seen_on<=date.fromisoformat(page_review["reviewed_on"])<=end
                        or not isinstance(page_review.get("scope_summary"),str)
                        or not 0<len(page_review["scope_summary"])<=1000):
                    return ()
                host=urlsplit(page_review["source_url"]).hostname or ""
                if not (host.endswith(".gov.vn") or host=="danangfantasticity.com"):
                    return ()
                row["publisher_page_review"]={k:page_review[k] for k in
                    ("state","reviewed_on","source_url","scope_summary",
                     "latest_revision_verified","live_confirmed","publication_authorized")}
            conflict=r.get("schedule_conflict")
            if conflict is not None:
                if (not isinstance(conflict,dict)
                        or conflict.get("state")!="HOLD_SCHEDULE_RECONCILIATION"
                        or conflict.get("publication_authorized") is not False
                        or not seen_on<=date.fromisoformat(conflict["reviewed_on"])<=due
                        or not isinstance(conflict.get("source_records"),list)
                        or not 2<=len(conflict["source_records"])<=5):
                    return ()
                records=[];ranges=set();sources=set()
                for item in conflict["source_records"]:
                    if (not isinstance(item,dict) or item.get("url") not in urls
                            or item["url"] in sources
                            or not (urlsplit(item["url"]).hostname or "").endswith(".gov.vn")):
                        return ()
                    a,b=date.fromisoformat(item["start"]),date.fromisoformat(item["end"])
                    published=item.get("published_on")
                    if a>b or (published is not None and
                               date.fromisoformat(published)>date.fromisoformat(conflict["reviewed_on"])):
                        return ()
                    sources.add(item["url"]);ranges.add((a,b))
                    records.append({k:item.get(k) for k in ("url","start","end","published_on")})
                if len(ranges)<2 or (start,end) not in ranges:
                    return ()
                row["schedule_conflict"]={"state":conflict["state"],
                    "reviewed_on":conflict["reviewed_on"],"source_records":records,
                    "publication_authorized":False}
            rows.append(row)
        return tuple(rows)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return ()

def event_leads_for_task(task, *, today=None):
    """Exact entity and domain only. Dates gate research leads, not truth."""
    if (str(task.get("domain") or "").upper() not in {"CURRENT", "FESTIVAL", "EVENT", "CURRENT_EVENTS"}
            or str(task.get("identity_resolution_status") or "").startswith("HOLD_")
            or str(task.get("candidate_status") or "").startswith("HOLD_")):
        return []
    today = today or datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).date()
    from tourism_temporal_policy import festival_request
    question=str(task.get("question") or "")
    stage=festival_request(question,str(task.get("domain") or "").upper())
    # These leads describe announcements, not actual occurrence, traditional
    # practices or current activity. Keep the corresponding work separate.
    if stage in {"ACTUAL_OUTCOME","IN_PROGRESS","TRADITION_OR_BACKGROUND"}:
        return []
    years={int(y) for y in re.findall(r"\b(?:19\d{2}|20\d{2})\b",question)}
    if type(task.get("edition_year")) is int:
        years.add(task["edition_year"])
    out = []
    for row in _load():
        if row["entity_id"] != task.get("entity_id"):
            continue
        last_possible_end=date.fromisoformat(row["end"])
        conflict=row.get("schedule_conflict")
        if conflict and today>=date.fromisoformat(conflict["reviewed_on"]):
            last_possible_end=max(last_possible_end,
                *(date.fromisoformat(item["end"]) for item in conflict["source_records"]))
        # Keep a conflicting schedule in research until every retained
        # candidate date range has expired; never choose one as the truth.
        if not date.fromisoformat(row["observed_on"]) <= today <= last_possible_end:
            continue
        # A cross-year programme is a lead for the intersecting calendar
        # years only. This does not infer the organizer's edition year.
        if years and not years <= set(range(date.fromisoformat(row["start"]).year,
                                             date.fromisoformat(row["end"]).year+1)):
            continue
        result_row={**row}
        if "document_review" in result_row:
            review=result_row["document_review"]
            if today<date.fromisoformat(review["reviewed_on"]):
                del result_row["document_review"]
            else:
                result_row["document_review"]={**review,"pages":list(review["pages"])}
        if "publisher_page_review" in result_row:
            review=result_row["publisher_page_review"]
            if today<date.fromisoformat(review["reviewed_on"]):
                del result_row["publisher_page_review"]
            else:
                result_row["publisher_page_review"]=dict(review)
        if "schedule_conflict" in result_row:
            conflict=result_row["schedule_conflict"]
            if today<date.fromisoformat(conflict["reviewed_on"]):
                del result_row["schedule_conflict"]
            else:
                result_row["schedule_conflict"]={**conflict,
                    "source_records":[dict(item) for item in conflict["source_records"]]}
        out.append({**result_row, "source_urls": list(row["source_urls"]),
                    "status": ("HOLD_FULL_TEXT_REVIEW" if today <= date.fromisoformat(row["review_due"])
                               else "HOLD_RECHECK_AND_FULL_TEXT_REVIEW"),
                    "evidence_level": "SEARCH_SNIPPET_ONLY", "verified": False,
                    "live_confirmed": False, "publication_authorized": False,
                    "additional_external_calls": 0})
    return out
