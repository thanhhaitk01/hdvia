"""Replay separately approved inputs in a stopped, offline QA session only.

The caller must pin the raw SHA-256 out of band. It covers the source lists,
receipts, checkout and time together. Computing a digest is not approval.
"""
from contextlib import ExitStack, contextmanager
from datetime import datetime
from hashlib import sha256
import json
import re

from knowledge_claims import public_source_url
from qa.media_review_scope import media_review_scope, reviewed_media_answer
from qa.operational_evidence import (_eligible, _isolated_serving_allowed, _scope,
                                     provider_review_scope)
from selfqa_catalog import catalog, fingerprint
from selfqa_feedback_loop import offline

MAX_BYTES = 8 * 1024 * 1024


def _require(condition):
    if not condition:
        raise ValueError("Invalid reviewed QA inputs")


def _unique(pairs):
    result = dict(pairs)
    _require(len(result) == len(pairs))
    return result


def _load(raw, expected_sha256, target_sha, target_tree, review_time):
    _require(_isolated_serving_allowed() and type(raw) is bytes and 0 < len(raw) <= MAX_BYTES
             and sha256(raw).hexdigest() == expected_sha256
             and all(re.fullmatch("[0-9a-f]{40}", value) for value in (target_sha, target_tree))
             and isinstance(review_time, datetime) and review_time.utcoffset() is not None)
    data = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
    # Reject nonfinite numbers, overflowing exponents and lone surrogates at any depth.
    json.dumps(data, allow_nan=False, ensure_ascii=False).encode("utf-8")
    fixed = {"schema": "hdvia-reviewed-inputs-v1", "target_sha": target_sha, "target_tree": target_tree,
             "review_time": review_time.isoformat(), "purpose": "INTERNAL_QA_ONLY"}
    lists = {"provider_sources", "media_sources", "provider_receipts", "media_receipts"}
    _require(isinstance(data, dict) and data.keys() == fixed.keys() | lists | {
        "execution_authorized", "publication_authorized"} and data["execution_authorized"] is False
        and data["publication_authorized"] is False and all(data[k] == v for k, v in fixed.items())
        and all(isinstance(data[key], list) for key in lists))
    for key in ("provider_sources", "media_sources"):
        sources = data[key]
        _require(all(map(public_source_url, sources)) and len(set(sources)) == len(sources))
    return data


@contextmanager
def reviewed_inputs(raw_bytes, *, expected_sha256, target_sha, target_tree, review_time):
    """Bind both serving and evaluation to one detached review, returning counts only."""
    with offline(), ExitStack() as scopes:
        try:
            data = _load(raw_bytes, expected_sha256, target_sha, target_tree, review_time)
            scopes.enter_context(checked_records(data, review_time))
            providers, media = data["provider_receipts"], data["media_receipts"]
        except (KeyError, TypeError, AttributeError, RecursionError, ValueError, OverflowError):
            raise ValueError("Invalid reviewed QA inputs") from None
        yield {"sha256": expected_sha256, "review_time": review_time.isoformat(),
               "provider_receipts": len(providers), "media_receipts": len(media),
               "publication_authorized": False, "execution_authorized": False}


@contextmanager
def checked_records(data, review_time):
    """Same request, place, receipt and media checks for both transports."""
    with offline(), ExitStack() as scopes:
        try:
            for key in ("provider_sources", "media_sources"):
                sources = data[key]
                _require(all(map(public_source_url,sources)) and len(set(sources))==len(sources))
            providers, media = data["provider_receipts"], data["media_receipts"]
            questions = {fingerprint(q): q for q in catalog()}
            _require((providers or media) and len(providers) <= len(questions) * 12
                     and len(media) <= len(questions))
            for row in providers + media:
                _require(isinstance(row, dict) and row.get("request_sha256") in questions)
            scopes.enter_context(provider_review_scope(providers, approved_sources=data["provider_sources"],
                                                       serving_at=review_time if providers else None))
            scopes.enter_context(media_review_scope(media, allowed_sources=data["media_sources"], instant=review_time))
            eligible = {}
            for row in providers:
                question = questions[row["request_sha256"]]
                domain = row.get("domain")
                key = question, domain
                if key not in eligible:
                    subjects = _scope(question)
                    _require(subjects)
                    eligible[key] = _eligible(question, domain, subjects, review_time,
                                              coordinates=domain in {"ROUTE", "WEATHER"})
                _require(type(row.get("transport_status")) is int and row["receipt_id"] in eligible[key])
            for row in media:
                question = questions[row["request_sha256"]]
                _require(reviewed_media_answer(question, instant=review_time) is not None)
        except (KeyError, TypeError, AttributeError, RecursionError, ValueError, OverflowError):
            raise ValueError("Invalid observation records") from None
        yield
