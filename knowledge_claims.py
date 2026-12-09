"""Shared revision and citation rules for the validated knowledge warehouse."""
import json
import re
from urllib.parse import urlsplit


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
        if claim_revision(row) >= claim_revision(prior):
            if prior.get("status") == "REVOKED" and claim_revision(row) == claim_revision(prior):
                continue
            latest[claim_id] = row
    return latest


def ledger_rows(stream):
    for line in stream:
        try:
            yield json.loads(line)
        except (json.JSONDecodeError, UnicodeDecodeError):
            continue


def public_source_url(value):
    if not isinstance(value, str) or not value or any(c.isspace() for c in value):
        return False
    try:
        url = urlsplit(value)
        return url.scheme == "https" and bool(url.hostname) and url.username is None
    except ValueError:
        return False


def citation_url(evidence):
    if not isinstance(evidence, dict) or not evidence.get("source") or not evidence.get("locator"):
        return None
    if evidence.get("status") not in (None, "VERIFIED") or evidence.get("valid_to"):
        return None
    if evidence.get("publication_status") not in (None, "APPROVED_FOR_PUBLICATION"):
        return None
    if "revision" in evidence and (type(evidence["revision"]) is not int or evidence["revision"] < 1):
        return None
    url = evidence.get("url") or evidence.get("source_url")
    return url if public_source_url(url) else None


def claim_source_urls(row):
    """Expose only listed URLs with a claim-level provenance locator."""
    sources = row.get("sources")
    provenance = row.get("provenance")
    if not isinstance(sources, list) or not isinstance(provenance, list):
        return []
    latest = {}
    for item in provenance:
        if not isinstance(item, dict) or not all(item.get(key) in (None, row.get(key))
                                                 for key in ("entity_id", "topic_id")):
            continue
        url = item.get("url") or item.get("source_url")
        if not public_source_url(url):
            continue
        previous = latest.get(url)
        if (previous is None or claim_revision(item) > claim_revision(previous)
                or (claim_revision(item) == claim_revision(previous) and not citation_url(item))
                or (item.get("status") == "REVOKED" and "revision" not in item)):
            latest[url] = item
    cited = {url for url, item in latest.items() if citation_url(item)}
    return list(dict.fromkeys(url for url in sources if isinstance(url, str) and url in cited))


def explicit_topic_id(value):
    if isinstance(value, str) and (value == "overview" or re.fullmatch(r"topic:(?:0[1-9]|[1-3][0-9]|40)(?:/[a-z0-9_-]+)?", value)):
        return value
    return None


def has_claim_scope(row):
    return (all(isinstance(row.get(key), str) and row[key].strip() for key in ("knowledge_id", "entity_id"))
            and bool(explicit_topic_id(row.get("topic_id"))))


def has_public_evidence(row):
    return (row.get("status") == "VERIFIED" and not row.get("valid_to")
            and row.get("publication_status") in (None, "APPROVED_FOR_PUBLICATION")
            and has_claim_scope(row) and bool(claim_source_urls(row)))
