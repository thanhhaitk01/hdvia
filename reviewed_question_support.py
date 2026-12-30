"""Disambiguate an exact reviewed FAQ from its approved scope and answer.

The match has already retained all words and punctuation, and rejected
collisions. No new entity, alias, geographic association or claim is stored.
"""
import re
import unicodedata
from datetime import date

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
    if _craft_order(row):
        return True
    if requested_details(q) or re.search(r"\b(?:va|hoac|hay|gia|lien he|dien thoai)\b", normalize(q, fold=True)):
        return False
    if row["domain"] == "PEOPLE":
        return row["topic_id"] in {"topic:15", "topic:17", "topic:25"} and not row["entity_id"].startswith("person:")
    from answer_focus import food_serving_request, required_food_checks, split_food_request
    request, excluded = split_food_request(q)
    return (row["topic_id"] == "topic:26" and not excluded and not required_food_checks(request)
            and not food_serving_request(request, culinary_context=True))


def _craft_order(row):
    """A named village's two steps in an explicitly documented order."""
    if (row["domain"] != "PEOPLE" or row["topic_id"] not in {"topic:17", "topic:25"}
            or row["entity_id"].startswith("person:") or requested_details(row["question"])):
        return False
    # "hay" is a sequencing choice here. Require the same worker group
    # and both operations in the answer, separated by an ordering marker.
    match = re.fullmatch(
        r"(?P<artisan>(?:thợ|nghệ nhân) (?P<craft>\w+(?: \w+){0,2}) làng) "
        r"(?P<name>\w+) (?P<a>\w+(?: \w+){0,3}) trước hay (?P<b>\w+(?: \w+){0,3}) trước",
        normalize(row["question"]))
    if not match or match["a"] == match["b"]:
        return False
    assertion = normalize(row["value"])
    who = f'{match["artisan"]} {match["name"]} ở {normalize(row["entity"])} '
    return (_contains(row["scope"], match["craft"] + " " + match["name"])
            and not re.search(r"\b(?:không|chưa|hoặc|hay|có thể)\b", assertion)
            and any(assertion.startswith(who + first + " ") and _contains(assertion, order + second)
                    for first, second in ((match["a"], match["b"]), (match["b"], match["a"]))
                    for order in ("rồi mới ", "sau đó ")))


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


def _proper_tail(text):
    tail = re.match(r"(?: +[^\W_]+)+", text)
    words = tail[0].split() if tail else []
    for i, word in enumerate(words):
        if not (word[0].isupper() or (word in {"đá", "tháp", "hoa", "tòa", "khắc"}
                                      and i+1 < len(words) and words[i+1][0].isupper())):
            return words[:i]
    return words


def _matches_title(words, text, localities):
    given = _proper_tail(text)
    if not given:
        return False
    title = normalize(" ".join(words))
    observed = normalize(" ".join(given))
    if observed == title:
        return True
    return any(title == observed + " " + normalize(place)
               and re.match(re.escape(observed + " " + prep + " " + normalize(place)) + r"\b",
                            normalize(text))
               for place in localities for prep in ("ở", "tại"))


def _common_noun(question, match, value, localities):
    """A category in a title or subordinate clause is not a second site."""
    prefix = normalize(question[:match.start()])
    noun = normalize(match[0])
    suffix = normalize(question[match.end():])
    # A conversion, e.g. becoming a museum, must repeat the building name.
    if prefix.endswith("trở thành"):
        return any(_contains(value, "trở thành " + noun + " " + " ".join(suffix.split()[:3]))
                   and _contains(" ".join(suffix.split()[:3]), pair)
                   for pair in _named_pairs(question) & _named_pairs(value))
    # Compound category with its modifier first and a fully named landmark.
    if prefix.endswith("thái") and noun == "miếu" and _contains(value, "thái miếu"):
        return any(_contains(question, "chính điện " + city) and _contains(value, "chính điện " + city)
                   for city in localities)
    # Subordinate building inside an independently identified named property.
    if suffix.startswith(("chính của ", "phụ của ")):
        return any(_contains(" ".join(suffix.split()[:6]), pair)
                   and _contains(value, noun + " " + " ".join(suffix.split()[:6]))
                   for pair in _named_pairs(question) & _named_pairs(value)
                   if not any(_contains(city, pair) for city in localities))
    return False


def _same_sites(question, value, unknown, localities=()):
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
            # Match an entire proper name, not just its first syllable. A
            # geographical qualifier may take a preposition in normal speech.
            words = _proper_tail(question[match.end():])
            if words:
                hits = re.finditer(r"\b" + re.escape(match[0]) + r"\b", value, re.I)
                if not any(_matches_title(words, value[hit.end():], localities) for hit in hits):
                    return False
            elif not _common_noun(question, match, value, localities):
                return False
    return True


def _same_entity(entity, row):
    return entity.get("entity_id") == row["entity_id"] and entity.get("name") == row["entity"]


def _role_pair(entities, targets, row):
    """Recognized names used as titles must have identical roles in both texts."""
    if len(entities) != 2 or len(targets) != 2:
        return False
    keys = {(x["entity_id"], x["name"]) for x in entities}
    if (len(keys) != 2 or keys != {(x["entity_id"], x["name"]) for x in targets}
            or not any(_same_entity(x, row) for x in entities)):
        return False
    extra = next(x for x in entities if not _same_entity(x, row))
    name = normalize(extra["name"])
    q, value = normalize(row["question"]), normalize(row["value"])
    if not name or any(text.count(name) != 1 for text in (q, value)):
        return False
    if (name in {"vườn quốc gia", "ruộng bậc thang", "khu bảo tồn", "khu du lịch"}
            and extra.get("entity_type") == "LANDMARK"):
        return all(_contains(text, name + " " + row["entity"]) for text in (q, value))
    if row["domain"] == "HISTORY" and all(_contains(text, "chiến dịch " + name)
                                          for text in (q, value)):
        return any(_contains(row["scope"], p) and not _contains(name, p)
                   and not _contains(row["entity"], p) for p in _named_pairs(row["question"])
                   & _named_pairs(row["value"]))
    return (row["domain"] in {"HERITAGE", "CULTURE"}
            and all(_contains(text, "bảo tàng") for text in (q, value))
            and _contains(q, "phòng mang tên " + name) and _contains(value, "phòng " + name))


def _locality(entities, targets, row):
    """A named town may be catalogued under its explicit parent province."""
    if len(entities) != 1 or len(targets) != 2:
        return False
    child = entities[0]
    parent = next((t for t in targets if _same_entity(t, row)), None)
    code = child.get("admin_code")
    if not parent or not child.get("name"):
        return False
    child_name, province_name = re.escape(child["name"]), re.escape(parent["name"])
    qualified = rf"\b{child_name}(?:, +| (?:ở|thuộc|tại) )(?:tỉnh |thành phố )?{province_name}\b"
    return (bool(code) and code == parent.get("admin_code")
            and parent.get("is_geographic") and child.get("is_geographic")
            and child.get("entity_id") != parent.get("entity_id")
            and parent.get("province") == child.get("province")
            and normalize(parent["name"]) == re.sub(r"^(?:tỉnh|thành phố) ", "", normalize(child.get("province")))
            and any(t.get("entity_id") == child["entity_id"] and t.get("name") == child["name"]
                    and t.get("admin_code") == code and t.get("province") == parent.get("province")
                    for t in targets)
            and _contains(row["scope"], child["name"]) and _contains(row["question"], child["name"])
            and re.search(qualified, unicodedata.normalize("NFC", row["value"]), re.I) is not None)


def _historical_visit(entities, targets, row, recognize):
    """Separate two explicit route endpoints from a dated local visit."""
    year = row.get("event_year")
    if (len(entities) != 1 or len(targets) != 4 or row["domain"] != "HISTORY"
            or row["topic_id"] != "topic:12" or type(year) is not int or not 1000 <= year < date.today().year):
        return False
    # The two cities belong to a historical route, never to the visit. Each
    # segment must reproduce its own identities from the original recognition.
    parts = re.fullmatch(
        rf"Năm {year}, [^,.;!?\n]{{1,80}} trên tuyến (?:tàu|đường sắt|hàng hải) "
        r"(?P<route>[\w ]{2,60} [–—-] [\w ]{2,60}), (?P<visit>[^,;!?\n]+,.{1,160}\.)",
        unicodedata.normalize("NFC", row["value"]))
    if not parts:
        return False
    route, visit = (recognize(parts[k]) for k in ("route", "visit"))
    if not _clean(route) or not _clean(visit) or not _locality(entities, visit["entities"], row):
        return False
    endpoints = route["entities"]
    if (len(endpoints) != 2 or not all(e.get("is_geographic") for e in endpoints)
            or [(e["entity_id"], e["name"]) for e in [*endpoints, *visit["entities"]]]
            != [(e["entity_id"], e["name"]) for e in targets]
            or len({e["entity_id"] for e in targets}) != 4):
        return False
    city = normalize(entities[0]["name"])
    question, assertion = normalize(row["question"]), normalize(parts["visit"])
    if (re.search(r"\b(?:không|chưa|có thể|dự kiến|nghe nói|hoặc)\b", assertion)
            or question.partition(" " + city + " ")[0] != assertion.partition(" " + city + " ")[0]):
        return False
    return any(_contains(question, actor + " " + verb + " " + city)
               and _contains(assertion, actor + " " + verb + " " + city)
               and _contains(row["scope"], actor.split()[-1])
               for actor in _named_pairs(row["question"]) & _named_pairs(parts["visit"])
               if not _contains(city, actor)
               for verb in ("ghé", "đến", "thăm", "dừng chân tại"))


def _answer_context(entities, targets, row):
    if len(entities) != 1 or len(targets) != 2 or not _same_entity(entities[0], row):
        return False
    if not any(_same_entity(t, row) for t in targets):
        return False
    other = next((t for t in targets if not _same_entity(t, row)), None)
    if not other:
        return False
    value = normalize(row["value"])
    if other.get("entity_type") == "PERSON":
        return (row["domain"] in {"HERITAGE", "HISTORY", "CULTURE"}
                and _contains(row["question"], "danh nhân nào") and _contains(value, "danh nhân")
                and _contains(value, other["name"]))
    return (row["domain"] == "FOOD" and entities[0].get("admin_code")
            and entities[0]["admin_code"] == other.get("admin_code")
            and value.startswith("báo " + normalize(other["name"]) + " ")
            and value.count(normalize(other["name"])) == 1)


def contextual_subject(rec, row, recognize):
    """Require independent support in approved text for any fallback identity."""
    if not _clean(rec) or not scoped_record(row) or len(claim_source_urls(row)) < 2:
        return False
    entities = rec.get("entities", ())
    value = row["value"]
    evidence = recognize(value)
    targets = evidence.get("entities", ())
    if not _clean(evidence):
        return False
    if not entities and (len(targets) != 1 or not _place(targets, row)):
        return False
    if not entities and row.get("domain") == "HERITAGE" and targets[0].get("is_geographic"):
        from reviewed_rank_groups import ranked_pair
        if ranked_pair(row, rec.get("unresolved_specific", ())):
            return True
    if entities and not ((_place(entities, row) and _place(targets, row))
                         or _role_pair(entities, targets, row)
                         or _locality(entities, targets, row)
                         or _historical_visit(entities, targets, row, recognize)
                         or _answer_context(entities, targets, row)):
        return False
    # Implicit locality and unresolved site nouns require a shared proper
    # name spanning at least two words in the curated question and answer.
    q = row["question"]
    anchors = _named_pairs(q) & _named_pairs(value)
    if not entities and not _craft_order(row) and not any(
            _contains(row["scope"], pair) and not _contains(row["entity"], pair) for pair in anchors):
        return False
    return bool(anchors) and _same_sites(unicodedata.normalize("NFC", q), value,
                                         rec.get("unresolved_specific", ()),
                                         [x["name"] for x in entities if x.get("is_geographic")])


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
