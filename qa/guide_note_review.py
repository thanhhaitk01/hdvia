"""Offline review only. Run python -m qa.guide_note_review [--as-of YYYY-MM-DD] FILE...
The date option evaluates the end of that Vietnam calendar day. No publishing or fetching.
"""
import argparse
import json
import re
import unicodedata
from collections import defaultdict
from datetime import date, datetime, time, timedelta
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from guide_source_cycle import START, discovery_plan
from official_source_discovery import seeds
from province_data import CURRENT_BY_CODE
from source_reference_catalog import reference_locator

VN = ZoneInfo("Asia/Ho_Chi_Minh")
PENDING = "PENDING_REVIEW"
PRIORITY = ["EXPIRED", "RECHECK_EACH_TIME", "FULL_TEXT_REQUIRED", "RECHECK_REQUESTED"]
STUDY_FIELDS = frozenset(("history", "geography", "culture", "why", "observe", "caution"))


class Invalid(ValueError):
    pass


def require(ok, code):
    if not ok:
        raise Invalid(code)


def unique(pairs):
    row = dict(pairs)
    require(len(row) == len(pairs), "DUPLICATE_JSON_KEY")
    return row


def instant(raw):
    stamp = datetime.fromisoformat(raw)
    require(stamp.tzinfo is not None, "TIMEZONE_REQUIRED")
    return stamp.astimezone(VN)


def batch(path, now):
    doc = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique)
    require(isinstance(doc, dict) and doc.get("state") == PENDING and doc.get("publication_authorized") is False,
            "INVALID_BATCH_STATE")
    day = date.fromisoformat(doc["day"])
    require(START <= day <= now.date() and doc["timezone"] == VN.key and day.isoformat() == doc["day"], "BATCH_DAY")
    if path.name.startswith("HDVIA-nguon-"):
        require(path.name == f"HDVIA-nguon-{day}.json", "FILENAME_DAY")
    require(re.fullmatch("[a-f0-9]{40}", doc["baseline"]) and isinstance(doc["notes"], list), "BATCH_FORMAT")
    return day, doc["notes"]


def check_study(study, sources):
    """Check links to the note's validated sources, never infer verified provenance."""
    require(isinstance(study, dict) and study.keys() == STUDY_FIELDS | {"source_map"}
            and all(isinstance(study[key], str) and study[key].strip() for key in STUDY_FIELDS),
            "STUDY_FIELDS")
    mapping = study["source_map"]
    require(isinstance(mapping, dict) and mapping.keys() == STUDY_FIELDS, "STUDY_SOURCE_MAP")
    cited = set()
    for value in mapping.values():
        links = [value] if isinstance(value, str) else value
        require(isinstance(links, list) and links and all(isinstance(url, str) and url.strip()
                                                        for url in links), "STUDY_SOURCE_MAP")
        cited.update(links)
    require(cited <= {source["url"] for source in sources}, "STUDY_UNDECLARED_SOURCE")
    articles = {}
    for source in sources:
        if source["url"] not in cited:
            continue
        # reference_locator already checked the syntax and normalizes host and default port.
        article = reference_locator(source["url"])[0].rstrip("/")
        require(urlsplit(article).path, "STUDY_ARTICLE_REQUIRED")
        name = unicodedata.normalize("NFKD", source["organization"].casefold()).replace("đ", "d")
        publisher = "".join(c for c in name if c.isalnum())
        require(publisher, "STUDY_PUBLISHER")
        require(articles.setdefault(article, publisher) == publisher, "STUDY_PUBLISHER_CONFLICT")
    require(len(articles) >= 2, "STUDY_MORE_ARTICLES_REQUIRED")
    require(len(set(articles.values())) >= 2, "STUDY_MORE_PUBLISHERS_REQUIRED")


def check(row, day, now, catalog):
    require(isinstance(row, dict) and row.get("status") == PENDING
            and row.get("publication_authorized") is False, "INVALID_NOTE_STATE")
    seed = catalog.get(row["scope"])
    require(seed is not None, "SCOPE")
    code = seed["province_code"]
    require(row["province"] in (seed["province_name"], CURRENT_BY_CODE[code]["name"]), "PROVINCE")
    require(re.fullmatch(fr"vn-{day}-{code}-[0-9]{{2}}", row["id"]), "ID_DATE_OR_CODE")
    require(isinstance(row["review_criteria"], list) and row["review_criteria"]
            and all(isinstance(s, str) and s.strip() for s in (
                row["place"], row["topic"], row["proposed_answer"], row["question"],
                row["variant"], *row["review_criteria"])), "MISSING_FIELDS")
    require(isinstance(row["sources"], list) and row["sources"], "MISSING_SOURCES")
    for src in row["sources"]:
        ref = reference_locator(src["url"])
        require(ref and ref[0].startswith("https://") and not ref[2]
                and not re.search(r"[@=;]|/(?:token|password|secret|api[-_]?key|session|auth)(?:/|$)", ref[0], re.I),
                "UNSAFE_URL")
        require(isinstance(src["organization"], str) and src["organization"].strip(), "PUBLISHER")
        checked = instant(src["checked_at"])
        require(checked.date() == day and checked <= now, "CHECK_DATE")
        if src["published_on"] is not None:
            require(date.fromisoformat(src["published_on"]) <= day, "PUBLICATION_DATE")
    kind = row["source_type"]
    require(kind in ("STATIC", "VERIFY_EACH_TIME", "DYNAMIC", "EXCERPT")
            and type(row["recheck_before_use"]) is bool, "SOURCE_TYPE")
    if "study" in row:
        check_study(row["study"], row["sources"])
    warnings = []
    if row["expires_at"] is not None and instant(row["expires_at"]) <= now:
        warnings.append("EXPIRED")
    if kind in ("DYNAMIC", "VERIFY_EACH_TIME"):
        warnings.append("RECHECK_EACH_TIME")
    elif kind == "EXCERPT":
        warnings.append("FULL_TEXT_REQUIRED")
    elif row["recheck_before_use"]:
        warnings.append("RECHECK_REQUESTED")
    return {"id": row["id"], "scope": row["scope"], "province": seed["province_name"], "day": str(day),
            "source_type": kind, "warnings": warnings, "status": PENDING, "publication_authorized": False}


def review(paths, as_of=None):
    now = (as_of or datetime.now(VN)).astimezone(VN)
    catalog, errors = seeds(), []
    groups, versions, duplicates = defaultdict(list), defaultdict(set), 0
    for index, path in enumerate(paths, 1):
        try:
            day, rows = batch(Path(path), now)
        except (OSError, ValueError, KeyError, TypeError, OverflowError, RecursionError) as exc:
            errors.append({"file": index, "code": str(exc) if isinstance(exc, Invalid) else "INVALID_FILE"})
            continue
        for number, row in enumerate(rows, 1):
            try:
                item = check(row, day, now, catalog)
            except (ValueError, KeyError, TypeError, OverflowError) as exc:
                errors.append({"file": index, "row": number, "code": str(exc) if isinstance(exc, Invalid) else "INVALID_ROW"})
                continue
            versions[item["id"]].add(json.dumps(row, sort_keys=True))
            key = tuple(" ".join(row[k].casefold().split()) for k in ("scope", "place", "question"))
            groups[key].append((item, row["proposed_answer"].strip()))

    notes = []
    for group in groups.values():
        # Quarantine conflicting IDs or divergent answers. A repeated check of
        # the same proposal counts only once and uses the most recent receipt.
        ids = {item["id"] for item, _ in group}
        if any(len(versions[key]) > 1 for key in ids) or len({answer for _, answer in group}) > 1:
            errors.append({"code": "CONFLICT", "ids": sorted(ids)})
            continue
        duplicates += len(group) - 1
        notes.append(max((item for item, _ in group), key=lambda r: r["id"]))
    notes.sort(key=lambda r: r["id"])
    revisit = sorted((r for r in notes if r["warnings"] or r["day"] < str(now.date())),
                     key=lambda r: PRIORITY.index(r["warnings"][0]) if r["warnings"] else len(PRIORITY))
    from guide_travel import review_focus, START as field_start
    tomorrow = now.date() + timedelta(days=1)
    return {"as_of": now.isoformat(), "state": PENDING, "publication_authorized": False,
            "scopes_with_notes": len({r["scope"] for r in notes}), "verified_scopes": 0,
            "unique_notes": len(notes), "duplicates": duplicates,
            "expired_notes": sum("EXPIRED" in r["warnings"] for r in notes),
            "notes": notes, "errors": errors, "revisit": revisit[:2], "next_day": str(tomorrow),
            "field_focus": review_focus(tomorrow) if tomorrow >= field_start else None,
            "next_plan": [dict(r, status=PENDING) for r in discovery_plan(tomorrow)]}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--as-of", type=date.fromisoformat)
    parser.add_argument("files", nargs="+", type=Path)
    args = parser.parse_args(argv)
    if args.as_of is not None and not START <= args.as_of < date.max:
        parser.error(f"--as-of must be between {START} and 9999-12-30")
    report = review(args.files, datetime.combine(args.as_of, time.max, VN) if args.as_of else None)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return int(bool(report["errors"]))


if __name__ == "__main__":
    raise SystemExit(main())
