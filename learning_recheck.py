"""Retrieve only reviewed introductions and measure source-backed replay."""
import re
import unicodedata
from knowledge_claims import claim_citations, claim_source_urls, has_public_evidence


def _title(q):
    text = " ".join(unicodedata.normalize("NFC", q).casefold().split()).rstrip("?.!")
    return re.sub(r"^(?:giới thiệu (?:về )?|kể về |cho tôi biết về )", "", text)


# Exclusion check only. These are search contexts, never parent IDs, public
# evidence or permission to display a claim. The bay and destination remain
# distinct IDs. Updating or removing a seed must not silently transfer its name.
# https://ttvhda.danang.gov.vn/tin-tuc/chuong-trinh-nghe-thuat-sap-dat-chu-de-ky-uc.html
# https://baoquangninh.vn/ngay-ve-nha-moi-cua-lang-co-giua-vinh-ha-long-2231567.html
_VILLAGE_CONTEXTS = {
    "poi:man-thai-fishing-village": ("làng chài mân thái", {"dst:da-nang"}),
    "poi:cua-van-fishing-village": ("làng chài cửa vạn", {"dst:ha-long", "rec:6b47a29bc2d37589f2b7"}),
}


def village_context_matches(row, requested_ids=(), *, require_named=False):
    """Reject a known village in a conflicting single-place answer."""
    from knowledge_recognition import normalize, recognize

    requested = set(requested_ids) | {row["entity_id"]}
    target_sites = requested.intersection(_VILLAGE_CONTEXTS)
    value = row.get("value")
    if not isinstance(value, str) or not value.strip():
        return False
    words = normalize(value, fold=True)
    if not target_sites and "lang chai" not in words:
        return not require_named
    mentions = {key for key, (name, _) in _VILLAGE_CONTEXTS.items()
                if f" {normalize(name, fold=True)} " in f" {words} "}
    if not mentions:
        return not (target_sites or require_named)
    if len(mentions) != 1 or (target_sites and target_sites != mentions):
        return False
    site, = mentions
    name, contexts = _VILLAGE_CONTEXTS[site]
    # Recognition is rechecked on the current inputs. A correct label cannot
    # supply a missing name, change the subject, or suppress a different place.
    found = recognize(value)
    if found.get("ambiguities") or found.get("unresolved_specific"):
        return False
    actual = {e["entity_id"]: e for e in found["entities"] if e["is_geographic"]}
    landmark = actual.get(site, {})
    if (landmark.get("entity_type") != "LANDMARK" or normalize(landmark.get("name")) != name
            or (requested | actual.keys()) - {site} - contexts):
        return False
    if target_sites:
        return row["entity_id"] == site and normalize(row.get("entity")) == name
    # A shared context never lets a bay-scoped answer stand in for a city.
    return row["entity_id"] in contexts and set(actual) - {site} <= {row["entity_id"]}


def introduction(q, recognition, rows):
    if (recognition.get("purpose") != "LOOKUP" or recognition.get("ambiguities")
            or recognition.get("unresolved_specific") or len(q) > 180):
        return None
    ids = {e["entity_id"] for e in recognition["entities"]}
    key = _title(q)
    if not ids or not key:
        return None
    matches = []
    for row in rows:
        if (row.get("entity_id") not in ids or row.get("topic_id") not in {"topic:18", "topic:27", "topic:25", "topic:16"}
                or not row.get("origin_candidate_ids") or row.get("publication_authorized") is not True
                or row.get("publication_status") != "APPROVED_FOR_PUBLICATION"
                or not isinstance(row.get("question"), str)
                or not isinstance(row.get("value"), str) or not row["value"].strip()
                or not row.get("knowledge_id") or not row.get("revision")):
            continue
        if not unicodedata.normalize("NFC", row["question"]).casefold().startswith("giới thiệu "):
            continue
        if key == _title(row["question"]) and has_public_evidence(row):
            matches.append(row)
    if len(matches) != 1 or not village_context_matches(matches[0], ids):
        return None
    return reviewed_answer(matches[0])


def select_landmark_architecture(question, recognition, load_rows):
    """Check one approved gate description without inferring a new place relation."""
    entities = recognition.get("entities") or ()
    if (not isinstance(question, str) or len(question) > 180
            or recognition.get("purpose") != "LOOKUP" or recognition.get("ambiguities")
            or recognition.get("unresolved_specific") or recognition.get("unresolved_geographic_mentions")
            or len(entities) != 2 or any(not isinstance(e, dict) or not e.get("entity_id")
                                        or not e.get("is_geographic") for e in entities)):
        return None
    site, place = entities

    def text(value):
        if not isinstance(value, str):
            return ""
        return " ".join(unicodedata.normalize("NFC", value).casefold().split())

    name, locality = text(site.get("name")), text(place.get("name"))
    if (site.get("entity_type") != "LANDMARK" or site.get("recognition_status") != "NAME_REFERENCE"
            or place.get("entity_type") not in {"PROVINCE", "DESTINATION"}
            or place.get("recognition_status") not in {"NAME_REFERENCE", "CATALOG"}
            or site["entity_id"] == place["entity_id"] or not name or not locality
            or text(site.get("province")) != locality):
        return None
    # Require the complete title. Never use this for a location question or a visit request.
    titles = {f"giới thiệu về kiến trúc cổng {name} ở {locality}",
              f"giới thiệu về kiến trúc cổng {name} tại {locality}"}
    if text(question).rstrip("?.!") not in titles:
        return None
    matches = [r for r in load_rows() if isinstance(r, dict) and text(r.get("question")).rstrip("?.!") in titles]
    if len(matches) != 1:
        return None
    row = matches[0]
    if (row.get("entity_id") != place["entity_id"] or text(row.get("entity")) != locality
            or row.get("topic_id") != "topic:27" or row.get("domain") != "ARCHITECTURE"
            or row.get("related_entity_id") or not row.get("origin_candidate_ids")
            or row.get("publication_authorized") is not True
            or row.get("publication_status") != "APPROVED_FOR_PUBLICATION"
            or not has_public_evidence(row)):
        return None
    # The province is the stored claim identity. Never relabel it as a POI.
    if any(item.get("entity_id") != row["entity_id"] or item.get("topic_id") != row["topic_id"]
           or item.get("status") != "VERIFIED"
           for item in claim_citations(row)):
        return None
    if not re.search(r"\bcổng (?:của )?" + re.escape(name) + r"\b", text(row.get("value"))):
        return None
    result = reviewed_answer(row)
    return result if result and traceable(result, row) else None


def _valid_lineage(row):
    revision = row.get("revision")
    if type(revision) is not int or revision < 1:
        return False
    # Historical reviewed references may have no candidate. Never coerce IDs.
    if "origin_candidate_ids" not in row:
        return True
    ids = row["origin_candidate_ids"]
    return (isinstance(ids, (list, tuple)) and bool(ids)
            and all(type(i) is int and i > 0 for i in ids) and len(ids) == len(set(ids)))


def reviewed_answer(x):
    if not _valid_lineage(x):
        return None
    urls = list(claim_source_urls(x))
    if not urls:
        return None
    evidence = dict(entity_id=x["entity_id"], subject=x["entity"], claim_key=x["topic_id"],
                    fact=x["value"], source="HDVIA Verified Knowledge Warehouse", status="VERIFIED",
                    confidence="MEDIUM", claim_ids=[x["knowledge_id"]], source_urls=urls,
                    claim_revisions=[dict(knowledge_id=x["knowledge_id"], revision=x["revision"])])
    return dict(answer=x["value"], data_status="VERIFIED", confidence="MEDIUM",
                sources=urls, knowledge_evidence=[evidence])


def traceable(result, row):
    if (not isinstance(result, dict) or not _valid_lineage(row) or not has_public_evidence(row)
            or result.get("data_status") != "VERIFIED" or not row.get("value")
            or not isinstance(result.get("answer"), str) or row["value"] not in result["answer"]
            or not isinstance(result.get("knowledge_evidence"), (list, tuple))):
        return False

    allowed = set(claim_source_urls(row))
    claim_id = row["knowledge_id"]
    for evidence in result["knowledge_evidence"]:
        if (not isinstance(evidence, dict) or evidence.get("status") != "VERIFIED"
                or evidence.get("entity_id") != row["entity_id"] or evidence.get("claim_key") != row["topic_id"]):
            continue
        urls = evidence.get("source_urls")
        ids = evidence.get("claim_ids")
        revisions = evidence.get("claim_revisions")
        if (not isinstance(urls, (list, tuple)) or not urls
                or not all(isinstance(url, str) and url in allowed for url in urls)
                or not isinstance(ids, (list, tuple)) or claim_id not in ids
                or not isinstance(revisions, (list, tuple))):
            continue
        matches = [ref for ref in revisions if isinstance(ref, dict) and ref.get("knowledge_id") == claim_id]
        if (len(matches) == 1 and type(matches[0].get("revision")) is int
                and matches[0] == {"knowledge_id": claim_id, "revision": row["revision"]}):
            return True
    return False

