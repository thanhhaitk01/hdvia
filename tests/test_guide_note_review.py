"""The QA queue counts leads, never permission, availability or verified facts."""
import json
from datetime import datetime, timedelta

import pytest

from guide_source_cycle import START, discovery_plan
from qa.guide_note_review import review, main

NOW = datetime.fromisoformat("2026-12-22T15:00+07:00")


def note(code="01", name="Thành phố Hà Nội", kind="STATIC", day=START):
    return {
        "id": f"vn-{day}-{code}-01", "scope": f"adm:{code}", "province": name,
        "place": "Điểm tham quan", "topic": "lịch sử", "question": "Kể chuyện gì?",
        "variant": "Kể lại ra sao?", "proposed_answer": "NO-REPLAY", "review_criteria": ["Đúng điểm"],
        "sources": [{"organization": "Cơ quan", "url": "https://example.org/a",
                     "published_on": None, "checked_at": f"{day}T12:20+07:00"}],
        "source_type": kind, "expires_at": None, "recheck_before_use": kind != "STATIC",
        "status": "PENDING_REVIEW", "publication_authorized": False,
    }


def batch(tmp_path, notes, name="notes.json", **extras):
    doc = {"day": str(START), "timezone": "Asia/Ho_Chi_Minh", "baseline": "a" * 40,
           "state": "PENDING_REVIEW", "publication_authorized": False, "notes": notes, **extras}
    path = tmp_path / name
    path.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    return path


def test_recheck_priority_coverage_and_next_day(tmp_path):
    old = note()
    old["expires_at"] = NOW.isoformat()
    notes = [old, note("48", "Đà Nẵng", "VERIFY_EACH_TIME"), note("24", "Bắc Ninh", "EXCERPT")]
    report = review([batch(tmp_path, notes)], NOW)
    assert not report["errors"]
    assert report["state"] == "PENDING_REVIEW" and report["publication_authorized"] is False
    assert report["scopes_with_notes"] == 3 and report["verified_scopes"] == 0
    assert report["unique_notes"] == 3 and report["expired_notes"] == 1
    assert [r["scope"] for r in report["revisit"]] == ["adm:01", "adm:48"]
    assert "FULL_TEXT_REQUIRED" in report["notes"][1]["warnings"]
    assert "NO-REPLAY" not in json.dumps(report)
    assert report["next_day"] == "2026-12-23"
    assert report["next_plan"] == [dict(r, status="PENDING_REVIEW")
                                   for r in discovery_plan(START + timedelta(days=1))]


def test_deduplication_over_several_days(tmp_path):
    first = batch(tmp_path, [note(), note()])
    tomorrow = START + timedelta(days=1)
    new = batch(tmp_path, [note(day=tomorrow)], "other.json", day=str(tomorrow))
    result = review([new, first, first], NOW + timedelta(days=1))
    assert not result["errors"] and result["duplicates"] == 4
    assert result["unique_notes"] == result["scopes_with_notes"] == 1
    assert result["notes"][0]["id"] == f"vn-{tomorrow}-01-01"


@pytest.mark.parametrize("different_id", [True, False])
def test_conflicting_versions_are_excluded(tmp_path, different_id):
    original = note()
    altered = dict(original, proposed_answer="SECOND-PROPOSAL")
    if different_id:
        altered["id"] = "vn-2026-12-22-01-02"
    result = review([batch(tmp_path, [original, altered, original])], NOW)
    assert "CONFLICT" in str(result["errors"]) and not result["notes"]
    assert result["unique_notes"] == result["verified_scopes"] == result["scopes_with_notes"] == 0


@pytest.mark.parametrize("url", ["http://example.org/", "https://example.org/#secret",
    "https://example.org/p?token=secret", "https://user:secret@example.org/path",
    "https://example.org/token/secret", "https://127.0.0.1/", "https://example.org/%2e%2e"])
def test_rejects_sensitive_or_non_public_locators(tmp_path, url):
    row = note()
    row["sources"][0]["url"] = url
    result = review([batch(tmp_path, [row])], NOW)
    assert result["errors"] and not result["notes"] and "secret" not in json.dumps(result)


@pytest.mark.parametrize("key,value", [
    ("scope", "adm:22"), ("province", "Hải Phòng"), ("id", "vn-2026-12-21-01-01"),
    ("status", "VERIFIED"), ("publication_authorized", True), ("source_type", "UNKNOWN"),
    ("expires_at", "2026-12-22T12:00"), ("sources", []), ("question", []),
])
def test_invalid_note_does_not_remove_other_scopes(tmp_path, key, value):
    invalid = {**note(), key: value}
    result = review([batch(tmp_path, [invalid, note("48", "Đà Nẵng")])], NOW)
    assert result["errors"] and [x["scope"] for x in result["notes"]] == ["adm:48"]


@pytest.mark.parametrize("meta", [
    {"checked_at": "2026-12-22T12:21"}, {"checked_at": "2026-12-22T17:01:00Z"},
    {"checked_at": "2026-12-22T16:00:00+07:00"}, {"published_on": "2026-12-23"},
])
def test_source_date_must_belong_to_local_batch_and_not_be_future(tmp_path, meta):
    record = note()
    record["sources"][0].update(meta)
    result = review([batch(tmp_path, [record])], NOW)
    assert result["errors"] and result["unique_notes"] == 0


def test_cli_returns_json_on_bad_input_and_ignores_requested_rights(tmp_path, capsys):
    bad = batch(tmp_path, [note()], publication_authorized=True)
    assert main(["--as-of", str(START), str(bad)]) == 1
    result = json.loads(capsys.readouterr().out)
    assert result["errors"] and result["publication_authorized"] is False
    bad.write_text('{"state":"VERIFIED","state":"PENDING_REVIEW"}')
    assert main(["--as-of", str(START), str(bad)]) == 1
    assert json.loads(capsys.readouterr().out)["errors"]


def test_utc_source_date_and_local_midnight(tmp_path):
    item = note()
    item["sources"][0]["checked_at"] = "2026-12-21T17:01Z"
    item["expires_at"] = "2026-12-22T17:00Z"
    path = batch(tmp_path, [item])
    assert review([path], NOW)["expired_notes"] == 0
    midnight = review([path], datetime.fromisoformat("2026-12-22T17:00Z"))
    assert midnight["expired_notes"] == 1 and midnight["next_day"] == "2026-12-24"


def study_note():
    row = note()
    row["sources"].append(dict(row["sources"][0], url="https://example.net/b", organization="Bảo tàng"))
    keys = ("history", "geography", "culture", "why", "observe", "caution")
    row["study"] = {key: f"NO-REPLAY-{key}" for key in keys}
    links = row["study"]["source_map"] = dict.fromkeys(keys, "https://example.org/a")
    links["why"] = ["https://example.org/a", "https://example.net/b"]
    return row


def test_study_pending_only(tmp_path):
    item = study_note()
    item["source_type"] = "DYNAMIC"
    result = review([batch(tmp_path, [item, item])], NOW)
    assert not result["errors"] and result["verified_scopes"] == 0 and result["duplicates"] == 1
    assert result["notes"][0]["warnings"] == ["RECHECK_EACH_TIME"]
    assert result["notes"][0]["status"] == "PENDING_REVIEW"
    assert result["notes"][0]["publication_authorized"] is False and "NO-REPLAY" not in json.dumps(result)


@pytest.mark.parametrize("key", ["history", "geography", "culture", "why", "observe", "caution"])
@pytest.mark.parametrize("mode", ["absent", "blank", "wrong_type", "uncited"])
def test_each_study_part_required(tmp_path, key, mode):
    row = study_note()
    part = row["study"]
    if mode == "absent":
        del part[key]
    elif mode == "uncited":
        del part["source_map"][key]
    else:
        part[key] = "  " if mode == "blank" else 1
    report = review([batch(tmp_path, [row, note("48", "Đà Nẵng")])], NOW)
    assert [r["scope"] for r in report["notes"]] == ["adm:48"]
    assert report["errors"][0]["code"] == ("STUDY_SOURCE_MAP" if mode == "uncited" else "STUDY_FIELDS")


@pytest.mark.parametrize("value", [None, [], "", [" "], {}, [1], [[]], ["https://undeclared.example/n"]])
def test_study_citations_must_be_declared(tmp_path, value):
    row = study_note()
    row["study"]["source_map"]["culture"] = value
    result = review([batch(tmp_path, [row])], NOW)
    assert result["errors"] and not result["notes"] and "undeclared.example" not in json.dumps(result)


@pytest.mark.parametrize("url,org,code", [
    ("https://example.org/a", "Cơ quan", "STUDY_MORE_ARTICLES_REQUIRED"),
    ("https://EXAMPLE.org:443/a/", "Bảo tàng", "STUDY_PUBLISHER_CONFLICT"),
    ("https://example.net/b", " CƠ  – QUAN ", "STUDY_MORE_PUBLISHERS_REQUIRED"),
    ("https://example.net/b", "Co Quan", "STUDY_MORE_PUBLISHERS_REQUIRED"),
    ("https://example.net/b", "...", "STUDY_PUBLISHER"),
    ("https://example.net/", "Bảo tàng", "STUDY_ARTICLE_REQUIRED"),
    ("https://example.net/b?token=secret", "Bảo tàng", "UNSAFE_URL"),
])
def test_two_distinct_study_articles_and_publishers(tmp_path, url, org, code):
    row = study_note()
    row["sources"][1].update(url=url, organization=org)
    row["study"]["source_map"]["why"] = url
    result = review([batch(tmp_path, [row])], NOW)
    assert result["errors"][0]["code"] == code and result["verified_scopes"] == 0


def test_uncited_sources_do_not_count(tmp_path):
    row = study_note()
    row["study"]["source_map"]["why"] = "https://example.org/a"
    result = review([batch(tmp_path, [row])], NOW)
    assert result["errors"][0]["code"] == "STUDY_MORE_ARTICLES_REQUIRED"
