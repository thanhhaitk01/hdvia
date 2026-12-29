"""Shared revision and citation rules for the validated knowledge warehouse."""
import hashlib
import io
import json
import re
from pathlib import Path
from urllib.parse import urlsplit


class LedgerFormatError(ValueError):
    """A revision cannot safely participate in publication."""


LEDGER_STATUSES = frozenset({"VERIFIED", "CANDIDATE", "REFERENCE", "PENDING_REVIEW",
                            "REJECTED", "EXPIRED", "REVOKED"})


# Shared allowlist for reviewed relationship claims and their coverage checks.
# A relation kind does not publish a claim or imply a relationship by itself.
RELATION_TYPES = frozenset({
    "HISTORICAL_ASSOCIATION", "BIOGRAPHICAL_PLACE", "HISTORICAL_CAPITAL",
    "PERSON_BIRTHPLACE", "PERSON_HOMETOWN", "PERSON_MEMORIAL_SITE",
    "FOOD_ORIGIN_PLACE", "FESTIVAL_COMMUNITY", "FESTIVAL_LOCATION",
})


def validate_ledger_record(row):
    if not isinstance(row, dict):
        raise LedgerFormatError("Ledger revision must be an object")
    claim_id = row.get("knowledge_id") or row.get("record_id")
    if (not isinstance(claim_id, str) or not claim_id.strip() or len(claim_id) > 160
            or ("knowledge_id" in row and row["knowledge_id"] != claim_id)
            or not isinstance(row.get("status"), str) or row["status"] not in LEDGER_STATUSES):
        raise LedgerFormatError("Invalid ledger identity or status")
    if "revision" in row and (type(row["revision"]) is not int or not 1 <= row["revision"] <= 2147483647):
        raise LedgerFormatError("Invalid ledger revision number")
    for key in ("sources", "provenance"):
        if key in row and not isinstance(row[key], list):
            raise LedgerFormatError("Invalid ledger evidence shape")
    if any(not isinstance(item, dict) for item in row.get("provenance", [])):
        raise LedgerFormatError("Invalid ledger provenance")
    return claim_id


def claim_revision(row):
    # Legacy entries that predate explicit revisions are the first revision.
    revision = row.get("revision")
    return revision if type(revision) is int and revision > 0 else 1


def latest_claims(rows):
    latest = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        claim_id = row.get("knowledge_id") or row.get("record_id")
        if not isinstance(claim_id, str) or not claim_id.strip():
            continue
        prior = latest.get(claim_id)
        if prior is None:
            latest[claim_id] = row
            continue
        revision = row.get("revision")
        if type(revision) is not int or revision < 1:
            # Honor old unversioned withdrawals even after numbered claims.
            # A positive revision is required to explicitly restore one.
            if row.get("status") == "VERIFIED" and prior.get("revision") is not None:
                continue
            if row.get("status") != "VERIFIED":
                row = {**row, "revision": claim_revision(prior) + 1}
        if prior.get("status") == "REVOKED" and row.get("status") != "REVOKED":
            continue
        if row.get("status") == "REVOKED" or claim_revision(row) >= claim_revision(prior):
            latest[claim_id] = row
    return latest


def ledger_rows(stream):
    def unique_keys(pairs):
        row = {}
        for key, value in pairs:
            if key in row:
                raise LedgerFormatError("Duplicate ledger JSON key")
            row[key] = value
        return row

    def invalid_number(_):
        raise LedgerFormatError("Non-finite ledger value")

    seen = {}
    for number, line in enumerate(stream, 1):
        if not line.strip():
            continue
        try:
            if not line.endswith(b"\n" if isinstance(line, bytes) else "\n"):
                raise LedgerFormatError("Incomplete ledger line")
            row = json.loads(line, object_pairs_hook=unique_keys, parse_constant=invalid_number)
            claim_id = validate_ledger_record(row)
            if "revision" in row:
                key = (claim_id, row["revision"])
                if key in seen and seen[key] != row:
                    raise LedgerFormatError("Conflicting ledger revisions")
                seen[key] = row
        except (ValueError, RecursionError) as exc:
            raise LedgerFormatError(f"Invalid knowledge ledger at line {number}") from exc
        yield row


def read_packaged_ledger(path):
    snapshot = Path(path).read_bytes()
    expected = Path(str(path) + ".sha256").read_text(encoding="ascii").strip()
    return parse_packaged_ledger(snapshot, expected)


def parse_packaged_ledger(snapshot, expected):
    """Validate and parse exactly the archive bytes supplied by the caller."""
    if hashlib.sha256(snapshot).hexdigest() != expected:
        raise LedgerFormatError("Packaged knowledge ledger checksum mismatch")
    rows = tuple(ledger_rows(io.BytesIO(snapshot)))
    if not rows:
        raise LedgerFormatError("Packaged knowledge ledger is empty")
    return rows


def public_source_url(value):
    if not isinstance(value, str) or not value or "\\" in value or any(c.isspace() or ord(c) < 32 for c in value):
        return False
    try:
        url = urlsplit(value)
        return (url.scheme == "https" and bool(url.hostname) and url.username is None
                and url.password is None and url.port in (None, 443))
    except ValueError:
        return False


def _rights_compatible(item):
    # Older ledger entries have no rights field. When the field is supplied
    # it must identify the supported use, even on an individual source.
    return (isinstance(item, dict) and
            ("rights_status" not in item or
             item["rights_status"] == "ORIGINAL_FACT_SUMMARY_WITH_ATTRIBUTION"))


def citation_url(evidence, *, reviewed_official_excerpt=False, now=None):
    from source_freshness import temporal_status, evidence_instant
    if not isinstance(evidence, dict) or requires_curator_review(evidence):
        return None
    has_locator = evidence.get("source") and evidence.get("locator")
    has_archival_review = (reviewed_official_excerpt and evidence.get("review_method") in
                           ("INDEXED_PUBLISHER_EXCERPT", "PUBLISHER_PAGE_TEXT") and evidence.get("scope")
                           and re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(evidence.get("accessed_at", ""))))
    if not (has_locator or has_archival_review):
        return None
    if evidence.get("status") not in (None, "VERIFIED") or evidence.get("valid_to"):
        return None
    if temporal_status(evidence, now=evidence_instant(now)) != "CURRENT_OR_UNDATED":
        return None
    if evidence.get("publication_status") not in (None, "APPROVED_FOR_PUBLICATION"):
        return None
    if "revision" in evidence and (type(evidence["revision"]) is not int or evidence["revision"] < 1):
        return None
    url = evidence.get("url") or evidence.get("source_url")
    return url if public_source_url(url) else None


def claim_citations(row, *, reviewed_official_excerpt=False, now=None):
    """Expose only listed URLs with a claim-level provenance locator."""
    from source_freshness import evidence_instant
    instant = evidence_instant(now)
    sources = row.get("sources")
    provenance = row.get("provenance")
    if not isinstance(sources, list) or not isinstance(provenance, list):
        return []
    # A combined assertion has no per-sentence source assignment. A second
    # citation cannot authorize publishing the held contributor's text.
    if not _rights_compatible(row) or not all(map(_rights_compatible, provenance)):
        return []
    latest = {}
    for item in provenance:
        if not isinstance(item, dict) or not all(item.get(key) in (None, row.get(key))
                                                 for key in ("entity_id", "topic_id")):
            continue
        # Related-entity claims require provenance tied to that exact relation.
        # A general source about the primary entity is not relation evidence.
        if item.get("related_entity_id") != row.get("related_entity_id"):
            continue
        url = item.get("url") or item.get("source_url")
        if not public_source_url(url):
            continue
        previous = latest.get(url)
        if (previous is None or claim_revision(item) > claim_revision(previous)
                or (claim_revision(item) == claim_revision(previous)
                    and not citation_url(item, reviewed_official_excerpt=reviewed_official_excerpt, now=instant))
                or (item.get("status") == "REVOKED" and "revision" not in item)):
            latest[url] = item
    cited = {url: item for url, item in latest.items()
             if citation_url(item, reviewed_official_excerpt=reviewed_official_excerpt, now=instant)}
    return [cited[url] for url in dict.fromkeys(
        url for url in sources if isinstance(url, str) and url in cited)]


def claim_source_urls(row, *, reviewed_official_excerpt=False, now=None):
    return [item.get("url") or item["source_url"] for item in
            claim_citations(row, reviewed_official_excerpt=reviewed_official_excerpt, now=now)]


def explicit_topic_id(value):
    if isinstance(value, str) and (value == "overview" or re.fullmatch(r"topic:(?:0[1-9]|[1-3][0-9]|40)(?:/[a-z0-9_-]+)?", value)):
        return value
    return None


def has_claim_scope(row):
    return (all(isinstance(row.get(key), str) and row[key].strip() for key in ("knowledge_id", "entity_id"))
            and bool(explicit_topic_id(row.get("topic_id"))))


def requires_curator_review(task):
    """Preserve explicit review holds across both acquisition and ledger writes."""
    if (not _rights_compatible(task)
            or task.get("publication_policy") in ("REVIEW_REQUIRED", "REVIEW_BEFORE_PUBLISH")
            or task.get("publication_status") == "REVIEW_REQUIRED"
            or task.get("publication_authorized") is False
            or task.get("review_only") is True
            or task.get("execution_authorized") is False
            or task.get("source_read_authorized") is False
            or task.get("review_lane") is True):
        return True
    marked = (bool(task.get("candidate_id")) or bool(task.get("candidate_status"))
              or bool(task.get("identity_resolution_status"))
              or task.get("curator_approved_for_publication") is False)
    return marked and not (
        task.get("identity_resolution_status") in ("SAME_ENTITY_CONFIRMED", "DISTINCT_ENTITY_CONFIRMED")
        and task.get("curator_approved_for_publication") is True
    )


def has_public_evidence(row, *, now=None):
    # Keep the existing withdrawal boundary; an approved future or malformed
    # effective date is also not evidence of a currently effective fact.
    from source_freshness import temporal_status, evidence_instant
    instant = evidence_instant(now)
    return (row.get("status") == "VERIFIED" and not row.get("valid_to")
            and not requires_curator_review(row)
            and temporal_status(row, now=instant) == "CURRENT_OR_UNDATED"
            and row.get("publication_status") in (None, "APPROVED_FOR_PUBLICATION")
            and has_claim_scope(row) and bool(claim_source_urls(row, now=instant)))
