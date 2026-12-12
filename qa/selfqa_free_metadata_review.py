"""Read metadata for retained free Wikimedia leads; never publish or inspect pixels."""
import json
import os
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit
from selfqa_research_queue import SUBJECTS, digest, require, json_bytes
from source_registry import free_reference_access, get_source
from public_apis import PublicProvider
from provider_budget import provider_budget
from media_warehouse import license_reuse_allowed, attribution_metadata_present

RECEIPT = Path("qa/fixtures/selfqa_free_reference_batch_48900562549.json")
TARGET = "e287e638612dae3655fd74b113b48f99b8febc55"
SOURCES = ("wikimedia_commons", "wikipedia")


class TextOnly(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []

    def handle_data(self, data):
        self.parts.append(data)


def clean(value):
    if not isinstance(value, str):
        return ""
    parser = TextOnly()
    parser.feed(value[:4000])
    return " ".join(" ".join(parser.parts).split())[:300]


def groups(snapshot):
    require(snapshot["producer_run_id"] == 48900562549
            and snapshot["producer_job_id"] == 150390214002, "Unexpected receipt origin")
    old = snapshot["receipt"]
    require(old["target_sha"] == TARGET and old["policy"] == "FREE_WIKIMEDIA_DISCOVERY_BATCH_V1"
            and old["attempted_calls"] == len(old["results"]) == 8
            and old["verified"] == old["published"] == old["score_delta"] == 0,
            "Unexpected discovery receipt")
    grouped = {source: {} for source in SOURCES}
    for row in old["results"]:
        source = row["source"]
        require(source in SOURCES and row["subject"] in SUBJECTS
                and row["http_status"] == 200 and row["verified"] is False
                and row["published"] is False and len(row["leads"]) <= 3,
                "Invalid reference group")
        for lead in row["leads"]:
            pid = lead["page_id"]
            require(type(pid) is int and pid > 0 and isinstance(lead["title"], str)
                    and 0 < len(lead["title"]) <= 300, "Invalid page ID")
            item = grouped[source].setdefault(pid, {"page_id":pid, "search_title":lead["title"],
                "subjects":[], "case_ids":[]})
            require(item["search_title"] == lead["title"], "Conflicting page title")
            item["subjects"] = sorted(set(item["subjects"] + [row["subject"]]))
            item["case_ids"] = sorted(set(item["case_ids"] + row["case_ids"]))
    require(all(0 < len(items) <= 12 for items in grouped.values()), "Batch capacity exceeded")
    return grouped


def provider_read(source, ids):
    require(source in SOURCES and free_reference_access(source) == "FREE_REFERENCE_CANDIDATE",
            "Unapproved provider")
    info = get_source(source)
    provider = PublicProvider(source, info["base_url"].removesuffix("/w/api.php"), info["attribution"])
    params = {"action":"query", "pageids":"|".join(str(pid) for pid in ids),
              "format":"json", "formatversion":2, "maxlag":5}
    if source == "wikimedia_commons":
        params.update(prop="info|imageinfo", iiprop="url|timestamp|sha1|extmetadata",
                      iiextmetadatafilter="Artist|LicenseShortName|LicenseUrl|DateTimeOriginal")
    else:
        params.update(prop="info|pageprops", ppprop="wikibase_item|disambiguation")
    return provider.get("/w/api.php", params, timeout=8, max_attempts=1, follow_redirects=False)


def execute(snapshot, *, collector=provider_read):
    pending = groups(snapshot)
    rows = []
    attempted = 0
    stopped = None
    with provider_budget(25):
        for source, expected in pending.items():
            attempted += 1
            payload = collector(source, sorted(expected))
            data = payload.get("data")
            query = data.get("query") if isinstance(data, dict) else None
            pages = query.get("pages", []) if isinstance(query, dict) else []
            error = data.get("error") if isinstance(data, dict) else None
            if not payload.get("ok") or error or not isinstance(pages, list):
                stopped = "PROVIDER_UNAVAILABLE_OR_LIMIT"
                break
            seen = set()
            for page in pages:
                if not isinstance(page, dict):
                    continue
                pid = page.get("pageid")
                if type(pid) is not int or pid not in expected or pid in seen:
                    continue
                seen.add(pid)
                row = {**expected[pid], "source":source, "title":clean(page.get("title")),
                       "revision":page.get("lastrevid"), "verified":False, "published":False}
                scope_ok = ("missing" not in page and page.get("ns") == (6 if source == "wikimedia_commons" else 0)
                            and row["title"] == expected[pid]["search_title"]
                            and type(row["revision"]) is int and row["revision"] > 0)
                if not scope_ok:
                    row["state"] = "HOLD_PAGE_IDENTITY_OR_REVISION"
                elif source == "wikimedia_commons":
                    images = page.get("imageinfo")
                    image = images[0] if isinstance(images, list) and images and isinstance(images[0], dict) else {}
                    metadata = image.get("extmetadata")
                    metadata = metadata if isinstance(metadata, dict) else {}
                    def val(key):
                        field = metadata.get(key)
                        return clean(field.get("value")) if isinstance(field, dict) else ""
                    license_name, artist = val("LicenseShortName"), val("Artist")
                    uri = image.get("descriptionurl")
                    url = urlsplit(uri) if isinstance(uri, str) else None
                    row.update(license=license_name, artist=artist, license_url=val("LicenseUrl"),
                               source_url=uri if url and url.scheme == "https" and url.hostname == "commons.wikimedia.org" else None,
                               capture_date_metadata=val("DateTimeOriginal"),
                               file_revision_timestamp=clean(image.get("timestamp")),
                               file_sha1=clean(image.get("sha1")), pixel_review="PENDING",
                               latest_claim=False)
                    row["state"] = ("HOLD_RIGHTS_OR_ATTRIBUTION" if not license_reuse_allowed(license_name)
                                    or not attribution_metadata_present(license_name, artist)
                                    or not row["source_url"] else "HOLD_PIXEL_AND_ENTITY_REVIEW")
                else:
                    props = page.get("pageprops")
                    props = props if isinstance(props, dict) else {}
                    row.update(wikidata_id=props.get("wikibase_item"), 
                               state="HOLD_DISAMBIGUATION" if "disambiguation" in props else "HOLD_QUESTION_SCOPE_AND_CURRENT_EVIDENCE")
                rows.append(row)
            for pid in sorted(set(expected) - seen):
                rows.append({**expected[pid], "source":source, "state":"HOLD_PAGE_UNAVAILABLE",
                             "verified":False, "published":False})
    return {"policy":"FREE_WIKIMEDIA_METADATA_REVIEW_V1", "attempted_calls":attempted,
            "max_calls":2, "unique_leads":sum(len(v) for v in pending.values()),
            "rows":rows, "stopped":stopped, "verified":0, "published":0, "score_delta":0}


def main():
    require(os.getenv("HDVIA_AUTOMATION_STOP", "0") == "0", "Paused")
    raw = RECEIPT.read_bytes()
    result = execute(json.loads(raw))
    result.update(receipt_sha256=digest(raw), target_sha=os.environ["SELFQA_TARGET_SHA"])
    path = Path("qa-results/selfqa-free-metadata-review.json")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(json_bytes(result))
    print("SELFQA_FREE_METADATA_REVIEW " + json.dumps(result, ensure_ascii=False, allow_nan=False))


if __name__ == "__main__":
    main()
