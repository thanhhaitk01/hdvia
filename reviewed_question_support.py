"""Disambiguate an exact reviewed FAQ from its approved scope and answer.

The match has already retained all words and punctuation, and rejected
collisions. No new entity, alias, geographic association or claim is stored.
"""
import re
import unicodedata

from answer_requirements import requested_details, unsupported_details
from knowledge_claims import claim_source_urls, claim_citations
from knowledge_recognition import normalize
from knowledge_synthesis import disputed_event_year

_LIVE = re.compile(
    r"\b(?:hom nay|ngay mai|hien tai|hien nay|bay gio|moi nhat|gia ve|gia ca|gia ban|bao nhieu tien|"
    r"mo cua|dong cua|con mo|an toan|di ung|dat cho|thoi tiet|bao gia|chi duong|khoang cach|"
    r"tuyen xe|lich trinh|canh bao|du bao|gio hoat dong|tu van|dieu tri|chua benh)\b"
)


def consistent_citations(row):
    citations = claim_citations(row)
    return (bool(citations) and all(c.get(key) == row[key] for c in citations
                                    for key in ("entity_id", "topic_id", "revision", "status"))
            and all(type(c.get("revision")) is int for c in citations)
            and not any(item.get(flag) for item in (row, *citations)
                        for flag in ("reference_only", "synthetic", "fixture_only")))


def scoped_record(row):
    return (row.get("topic_id") != "overview" and consistent_citations(row)
            and row.get("curator_approved_for_publication") is True
            and row.get("identity_resolution_status") == "SAME_ENTITY_CONFIRMED"
            and row.get("rights_status") == "ORIGINAL_FACT_SUMMARY_WITH_ATTRIBUTION"
            and bool(row.get("origin_candidate_ids"))
            and isinstance(row.get("scope"), str) and bool(row["scope"].strip())
            and not disputed_event_year(row) and not _LIVE.search(normalize(row["question"], fold=True)))


def additional_domain(row):
    """Keep explicit food constraints and personal/date questions on native paths."""
    if row["domain"] not in {"FOOD", "PEOPLE"} or len(claim_source_urls(row)) < 2:
        return False
    q = row["question"]
    if requested_details(q) or re.search(r"\b(?:va|hoac|hay|gia|lien he|dien thoai)\b", normalize(q, fold=True)):
        return False
    if row["domain"] == "PEOPLE":
        return row["topic_id"] in {"topic:15", "topic:17", "topic:25"} and not row["entity_id"].startswith("person:")
    from answer_focus import food_serving_request, required_food_checks, split_food_request
    request, excluded = split_food_request(q)
    return (row["topic_id"] == "topic:26" and not excluded and not required_food_checks(request)
            and not food_serving_request(request, culinary_context=True))


def retryable_details(query, base):
    """A date gap due to absent evidence can be rechecked, never erased."""
    if not base.get("scope_incomplete") and not base.get("answer_scope_gaps"):
        return True
    required = requested_details(query)
    return (base.get("scope_incomplete") is True and bool(required)
            and all(field.endswith("_date") for field in required)
            and base.get("answer_scope_gaps") == unsupported_details(required, []))


def _clean(rec):
    return (rec.get("purpose") == "LOOKUP" and not rec.get("ambiguities")
            and not rec.get("unresolved_geographic_mentions")
            and all(x.get("recognition_status") != "PENDING_OFFICIAL_RECONCILIATION"
                    for x in rec.get("entities", []))
            and all(normalize(w, fold=True) in _CATEGORIES for w in rec.get("unresolved_specific", ())))


def _named_pairs(text):
    # Keep punctuation as a boundary. A village or temple may have a
    # single-syllable name, but its category is then mandatory as well.
    pairs = set()
    for phrase in re.findall(r"[^\W_]+(?: +[^\W_]+)*", unicodedata.normalize("NFC", text)):
        words = phrase.split()
        for a, b in zip(words, words[1:]):
            if b[0].isupper() and (a[0].isupper() or a.casefold() in {"làng", "miếu", "đền", "chùa", "đình"}):
                pairs.add(normalize(a + " " + b))
    return pairs


def _contains(text, phrase):
    return " " + normalize(phrase) + " " in " " + normalize(text) + " "


def _place(entities, row):
    matches = [x for x in entities if x.get("entity_id") == row["entity_id"]
               and x.get("name") == row["entity"]]
    if len(matches) != 1 or len(entities) > 2:
        return False
    if len(entities) == 1:
        return True
    # The second mention must be the site's own named province or city.
    site = matches[0]
    parent = next(x for x in entities if x is not site)
    province = site.get("province")
    return (bool(province) and parent.get("province") == province
            and parent.get("entity_id") != site.get("entity_id")
            and parent.get("is_geographic") and site.get("is_geographic")
            and normalize(parent["name"]) == re.sub(r"^(?:tỉnh|thành phố) ", "", normalize(province))
            and _contains(row["question"], parent["name"]))


_CATEGORIES = {"chua": ("chùa",), "dinh": ("đình",), "den": ("đền",), "mieu": ("miếu",),
               "nha tho": ("nhà thờ",), "bao tang": ("bảo tàng",), "dia dao": ("địa đạo",),
               "lang": ("làng", "lăng")}


def _same_sites(question, value, unknown):
    # Preserve the actual accented name after every site noun. A common
    # city in two different temple names is insufficient. A token such as
    # "đến" is a verb, not a missing temple from the original question.
    for key in {normalize(word, fold=True) for word in unknown}:
        variants = _CATEGORIES[key]
        noun = r"(?<!\w)(?:" + "|".join(variants) + r")(?!\w)"
        mentions = list(re.finditer(noun, question, re.I))
        if not mentions:
            if not (key == "den" and _contains(question, "đến")
                    or key == "dinh" and _contains(question, "đỉnh")
                    or key == "chua" and (_contains(question, "sữa chua") or _contains(question, "đồ chua"))):
                return False
            continue
        for match in mentions:
            # Do not use an extended Unicode range for upper case. It would
            # capture lowercase prepositions such as "ở" and change the name.
            tail = re.match(r"(?: +[^\W_]+)+", question[match.end():])
            if not tail:
                return False
            words = tail[0].split()
            length = 0
            for i, word in enumerate(words):
                if word[0].isupper() or (word in {"đá", "tháp", "hoa", "tòa", "khắc"}
                                        and i+1 < len(words) and words[i+1][0].isupper()):
                    length += 1
                else:
                    break
            if not length or not _contains(value, " ".join([match[0], *words[:length]])):
                return False
    return True


def contextual_subject(rec, row, recognize):
    """Require independent support in approved text for any fallback identity."""
    if not _clean(rec) or not scoped_record(row) or len(claim_source_urls(row)) < 2:
        return False
    entities = rec.get("entities", ())
    if entities and not _place(entities, row):
        return False
    value = row["value"]
    evidence = recognize(value)
    targets = evidence.get("entities", ())
    if not _clean(evidence) or not _place(targets, row):
        return False
    if not entities and len(targets) != 1:
        return False
    # Implicit locality and unresolved site nouns require a shared proper
    # name spanning at least two words in the curated question and answer.
    q = row["question"]
    anchors = _named_pairs(q) & _named_pairs(value)
    if not entities and not any(_contains(row["scope"], pair) and not _contains(row["entity"], pair)
                                for pair in anchors):
        return False
    return bool(anchors) and _same_sites(unicodedata.normalize("NFC", q), value,
                                         rec.get("unresolved_specific", ()))


def reviewed_excerpt(result, row):
    """A verified excerpt can be completed only from the identical revision."""
    if (not isinstance(result, dict) or result.get("ok") is not True
            or result.get("data_status") != "VERIFIED" or result.get("scope_incomplete")
            or result.get("answer_scope_gaps") or result.get("operational_evidence")
            or result.get("route_alternatives") or not scoped_record(row)
            or (result.get("cognition") or {}).get("synthesis", {}).get("conflicts")):
        return False
    evidence = result.get("knowledge_evidence")
    if not isinstance(evidence, list) or len(evidence) != 1:
        return False
    item = evidence[0]
    fact = item.get("fact")
    if not isinstance(fact, str) or not isinstance(result.get("answer"), str):
        return False
    excerpt = fact.removesuffix(f' (phạm vi: {row["scope"]}).')
    revisions = item.get("claim_revisions")
    return (item.get("status") == "VERIFIED" and item.get("claim_key") == row["topic_id"]
            and item.get("entity_id") == row["entity_id"]
            and item.get("claim_ids") == [row["knowledge_id"]]
            and revisions == [{"knowledge_id": row["knowledge_id"], "revision": row["revision"]}]
            and type(revisions[0]["revision"]) is int
            and item.get("source_urls") == claim_source_urls(row)
            and excerpt.endswith(".") and excerpt in result["answer"]
            and row["value"].startswith(excerpt + " "))
