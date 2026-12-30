"""Evidence-bound synthesis for HDVIA 3.0.

Multiple independently keyed facts are not automatically contradictions.
An unkeyed legacy claim stays conservative. Counts cannot use arbitrary
claim keys to bypass conflicts. No causal relationships are inferred.
"""
from __future__ import annotations
from collections import defaultdict
import re
import unicodedata
from knowledge_claims import claim_source_urls, has_public_evidence, claim_revision
from knowledge_recognition import normalize
from source_freshness import evidence_instant

VERSION="3.0-synthesis-1"
# Only reviewed atomic facts with explicit semantic keys may compose.
# No free-text similarity is used to infer two facts are compatible.

ARCHITECTURE_SCOPE_INCOMPLETE = "__architecture_incomplete__"
_REVIEWED_ARCHITECTURE_ASSERTION = object()
_ARCHITECTURE_ASPECTS = frozenset({
    "LAYOUT", "MATERIAL", "DESIGN", "FUNCTION", "LANDSCAPE", "ARCHAEOLOGY",
    "CONSTRUCTION_DATE", "RENOVATION_DATE", "DESIGNATION_DATE",
})
_ARCHITECTURE_KEY = re.compile(r"[a-z][a-z0-9_-]{0,63}")
_ARCHITECTURE_QUANTITY = re.compile(
    r"(?<!\w)[+−-]?\d+(?:[.,/:]\d+)*(?!\w)|"
    r"\b(?:một|mốt|hai|ba|bốn|tư|năm|lăm|sáu|bảy|tám|chín|mười|mươi|trăm|nghìn|ngàn|"
    r"vạn|triệu|tỷ|tỉ)\b"
)
_ARCHITECTURE_NEGATION = re.compile(
    r"\b(?:không(?!\s+(?:gian|chỉ|những)\b)|chưa(?!\s+kể\b)|chẳng|chả|phủ nhận)\b"
)
_ROOF_MATERIAL = r"(?:ngói(?: đất nung| âm dương| đất sét nung| lưu ly| xi măng)?|tôn|lá|tranh|đá|gỗ|bê tông)"
_ROOF_JOIN = r",\s*|\s+(?:và|kết hợp)\s+"
_ROOF_COVERING = re.compile(
    rf"\b(?:mái (?:(?:được )?(?:lợp|phủ|che)(?: bằng)? |bằng )?|lợp (?:bằng )?)"
    rf"(?P<materials>{_ROOF_MATERIAL}(?:(?:{_ROOF_JOIN}){_ROOF_MATERIAL})*)\b"
)


def _architecture_excerpts(row, display):
    """Apply reviewed work, component, phase and source boundaries to existing text."""
    value = row.get("value")
    notes = row.get("architecture_annotations")
    if (row.get("topic_id") != "topic:27" or not has_public_evidence(row)
            or not isinstance(value, str) or not isinstance(notes, list) or not notes):
        return [], False
    value = value.strip()
    if not value or not display.startswith(value):
        return [], False
    suffix = display[len(value):]
    sentences = {text.strip() for text in re.split(r"(?<=[.!?])\s+|\n+", value) if text.strip()}
    allowed_urls = set(claim_source_urls(row))
    parts, covered = [], set()
    for note in notes:
        if not isinstance(note, dict) or note.get("review_status") != "ANNOTATED_EXISTING_REVIEWED_CLAIM":
            return [], False
        quote = note.get("excerpt")
        work, part, phase, assertion = (note.get(key) for key in
                                        ("work_key", "part_key", "phase_key", "assertion_key"))
        aspect = note.get("aspect")
        year = note.get("event_year", row.get("event_year"))
        urls = note.get("source_urls")
        keys = [work, part] + [key for key in (phase, assertion) if key is not None]
        if (not isinstance(quote, str) or quote not in sentences
                or not all(isinstance(key, str) and _ARCHITECTURE_KEY.fullmatch(key) for key in keys)
                or not isinstance(aspect, str) or aspect not in _ARCHITECTURE_ASPECTS
                or year is not None and (type(year) is not int or not 1 <= year <= 9999)
                or row.get("event_year") not in (None, year)
                or not isinstance(urls, list) or not urls
                or any(not isinstance(url, str) or url not in allowed_urls for url in urls)):
            return [], False
        support = {**row, "value": quote, "event_year": year, "sources": urls}
        if part in {"seat", "seats", "seating"}:
            part = "seating"
        slot = ":".join([work, part, aspect.lower(), *([phase] if phase else [])])
        text = quote + suffix
        # An explicit reviewed equivalence may align differently worded quotes.
        # Changed quantities or a negated passage still require separate review.
        key = (" ".join(text.split()), year)
        if assertion:
            normalized = " ".join(quote.casefold().split())
            quantities = tuple(_ARCHITECTURE_QUANTITY.findall(normalized))
            negated_text = normalized if _ARCHITECTURE_NEGATION.search(normalized) else None
            key = (_REVIEWED_ARCHITECTURE_ASSERTION, assertion, suffix, year, quantities, negated_text)
        parts.append((slot, text, support, key))
        covered.add(quote)
    return parts, sentences == covered

def reviewed_guide_aspects(records, value, facet):
    """Carry only reviewed interpretive labels on an already selected fact.

    A label is an editorial signal, not proof of importance, causation,
    or an answer to every question about the same facet.
    """
    roles=set()
    display=" ".join(value.split())
    for row in records:
        raw=row.get("value")
        if (row.get("topic_id")!=facet or row.get("related_entity_id")
                or not has_public_evidence(row) or not isinstance(raw,str)
                or not raw.strip() or " ".join(raw.split()) not in display
                or _excerpt_scope(row) is None):
            continue
        notes=row.get("explanation_annotations")
        if not isinstance(notes,list):
            continue
        for note in notes:
            if not isinstance(note,dict):
                continue
            role=note.get("aspect")
            target=note.get("target_key")
            keys=note.get("request_keys")
            excerpt=note.get("excerpt")
            if (isinstance(role,str) and role in EXPLANATION_ASPECTS
                    and isinstance(target,str) and target.strip()
                    and isinstance(keys,list) and any(isinstance(key,str) and key.strip() for key in keys)
                    and note.get("review_status")=="ANNOTATED_EXISTING_REVIEWED_CLAIM"
                    and isinstance(excerpt,str) and excerpt.strip() and excerpt in raw):
                roles.add(role)
    return [role for role in EXPLANATION_ASPECTS if role in roles]


def _covers_roof_materials(candidate, required):
    return all(any(detail == material or detail.startswith(material + " ") for detail in candidate)
               for material in required)


def _reviewed_architecture_variants(items):
    """Choose extractive display text while keeping each evidentiary span intact."""
    texts = defaultdict(list)
    for value, row in items:
        texts[value].append(row)

    # Use the original quotations. Display qualifiers are already part of the assertion key.
    quotes = {value: " ".join(rows[0]["value"].casefold().split()) for value, rows in texts.items()}
    roofs = {value: frozenset(material for match in _ROOF_COVERING.finditer(quote)
                              for material in re.split(_ROOF_JOIN, match["materials"]))
             for value, quote in quotes.items()}
    # Compare base materials for conflict before considering any display equivalence.
    covered_roofs = [{"ngói" if material.startswith("ngói ") else material for material in materials}
                     for materials in roofs.values() if materials]
    if any(a.isdisjoint(b) for i, a in enumerate(covered_roofs) for b in covered_roofs[i + 1:]):
        return []

    spans = {value: " " + " ".join(re.findall(r"\w+", quote)) + " " for value, quote in quotes.items()}
    frames = {value: re.sub(r"\b(?:và )?__roof__\b", "__roof__",
                            " ".join(re.findall(r"\w+", _ROOF_COVERING.sub(" __roof__ ", quote))))
              for value, quote in quotes.items()}

    def covered_by(value, other):
        common, detail = roofs[value], roofs[other]
        if common == detail:
            return len(spans[value]) < len(spans[other]) and spans[value] in spans[other]
        if not common:
            return bool(detail) and " mái " not in spans[value]
        # A more specific covering can replace a displayed quote only when
        # the rest of the quote matches. Each quote keeps its own evidence.
        return (frames[value] == frames[other] and _covers_roof_materials(detail, common)
                and not _covers_roof_materials(common, detail))

    shadows = {value: [other for other in texts if covered_by(value, other)] for value in texts}
    equivalents = defaultdict(list)
    for value in texts:
        equivalent = (roofs[value], frozenset(other for other in texts if value in shadows[other]),
                      frozenset(shadows[value]))
        equivalents[equivalent].append(value)
    representative = {value: group[0] for group in equivalents.values() for value in group}
    return [(group[0], [row for value, row in items if representative[value] == group[0]],
             list(dict.fromkeys(representative[value] for value in shadows[group[0]])))
            for group in equivalents.values()]


DATED_EVENT_FACETS = frozenset({"topic:12", "topic:20/ritual_practice"})


# Restrict matching to a leading date. A publication year, comparison or
# historical detail elsewhere in a sentence is not the event's time anchor.
_DATE_HEADING = re.compile(
    # Qualify only a leading calendar period, never dates inside source notes.
    r"^(?:(?:vào|trong|khoảng)\s+)?"
    # A part of a period can qualify a whole year, a quarter or a month.
    # Deliberately do not scan through source attribution or publication text.
    # "Nửa sau năm" identifies a half-year. "Sau năm" alone is relative.
    r"(?:(?:nửa\s+(?:đầu|sau|cuối)|(?:6|sáu)\s+tháng\s+(?:đầu|cuối))\s+"
    r"(?:của\s+)?(?=năm\b)"
    r"|(?:(?:nửa|(?:những|các)\s+(?:ngày|tuần|tháng))\s+)?(?:đầu|giữa|cuối)\s+)?"
    r"(?:"
    r"(?:(?:ngày\s+[0-9]{1,2}\s+)?tháng\s+[0-9]{1,2}\s+"
    r"|quý\s+(?:[1-4]|i{1,3}|iv)\s+|mùa\s+(?:xuân|hạ|hè|thu|đông)\s+)?"
    r"năm(?:\s*:\s*|\s+)(?P<year>[0-9]{1,4})\b"
    r"|(?:(?:ngày\s+)?[0-9]{1,2}[./-][0-9]{1,2}|tháng\s+[0-9]{1,2})[./-](?P<calendar>[0-9]{4})\b"
    r"|(?P<iso>[0-9]{4})-[0-9]{2}-[0-9]{2}\b"
    r"|(?P<label>[0-9]{4})(?=\s*[:,–—]|\s+-\s))", re.I,
)


def _opening_year(text):
    if not isinstance(text, str):
        return None
    match = _DATE_HEADING.match(unicodedata.normalize("NFC", text.strip()))
    return int(match.group(match.lastgroup)) if match else None


def disputed_event_year(row):
    year = row.get("event_year")
    return (type(year) is int and 1 <= year <= 9999
            and _opening_year(row.get("value")) not in (None, year))


def dated_event_text(value, year):
    if (type(year) is int and 1 <= year <= 9999 and _opening_year(value) != year
            and not re.match(rf"^{year}\b", value)):
        return f"{year}: {value}"
    return value


def collect_facet(rows, value_for_row, facet):
    slots=defaultdict(list)
    architecture_incomplete = False
    for row in rows:
        value=value_for_row(row)
        if not value: continue
        if facet == "topic:27" and "architecture_annotations" in row:
            parts, complete = _architecture_excerpts(row, value)
            if not parts:
                return [], ["__unreconciled__"]
            for slot, text, support, key in parts:
                slots[slot].append((text, support, key))
            architecture_incomplete |= not complete
            continue
        raw=row.get("claim_slot")
        slot=raw if isinstance(raw,str) and re.fullmatch(r"[a-z][a-z0-9_:-]{0,79}",raw) else "__legacy__"
        # Numeric/demographic claims refer to the same requested measure.
        # Different values must not escape conflict checking via a new slot.
        if facet=="topic:31" or facet.startswith("topic:31/"):
            slot="__measure__"
        event_year = row.get("event_year")
        year_key = event_year if type(event_year) is int and 1 <= event_year <= 9999 else None
        key = (" ".join(value.split()), year_key)
        if year_key and facet in DATED_EVENT_FACETS and isinstance(row.get("value"), str):
            # A display prefix must never resolve differing source text.
            key = (key, " ".join(row["value"].split()))
        if facet == "topic:31/population_total" and type(row.get("value")) is int:
            key = (key, row["value"])  # rounded presentation must not hide numeric conflicts
        slots[slot].append((value, row, key))
    if facet == "topic:27":
        # Stable selection and source ordering across inventories. Different
        # claim IDs do not share a revision sequence or ranking.
        for items in slots.values():
            items.sort(key=lambda item: (str(item[1].get("knowledge_id") or ""), item[0]))
    facts=[];conflicts=[ARCHITECTURE_SCOPE_INCOMPLETE] if architecture_incomplete else []
    # Mixing unstructured facet-level prose with keyed claims has not been
    # reconciled. Keep a conservative conflict boundary rather than claiming
    # compatibility merely because the rows have different storage keys.
    if "__legacy__" in slots and len(slots)>1:
        # Reconcile only exact duplicates of a uniquely identified, internally
        # consistent slot. Unrelated reviewed slots can then survive. Different
        # wording, years or ambiguous matching slots remain an explicit hold.
        legacy=slots["__legacy__"]
        legacy_keys={key for _, _, key in legacy}
        matching=[slot for slot,items in slots.items() if slot!="__legacy__"
                  and len(legacy_keys)==1 and {key for _, _, key in items}==legacy_keys]
        if len(matching)!=1:
            return [],["__unreconciled__"]
        # Keep both original source records and their revision IDs.
        slots[matching[0]].extend(slots.pop("__legacy__"))
    for slot,items in slots.items():
        unique=defaultdict(list)
        for value,row,key in items:
            unique[key].append((value,row))
        if len(unique)!=1 or (facet in DATED_EVENT_FACETS and any(
                disputed_event_year(row) for _, row, _ in items)):
            conflicts.append(slot)
            continue
        key, matches = next(iter(unique.items()))
        if facet == "topic:27" and key[0] is _REVIEWED_ARCHITECTURE_ASSERTION:
            variants = _reviewed_architecture_variants(matches)
        else:
            variants = [(matches[0][0], [row for _, row in matches], [])]
        if not variants:
            conflicts.append(slot)
        for value,records,shadows in variants:
            years={r.get("event_year") for r in records if type(r.get("event_year")) is int and 1<=r["event_year"]<=9999}
            event_year=next(iter(years)) if len(years)==1 else None
            roles=reviewed_guide_aspects(records,value,facet)
            start = records[0].get("valid_from")
            facts.append({"slot":slot,"value":value,"event_year":event_year,
                          **({"valid_from": start} if start and all(r.get("valid_from") == start for r in records) else {}),
                          **({"reviewed_aspects":roles} if roles else {}),
                          **({"display_covered_by":shadows} if shadows else {}),
                          "claim_ids":list(dict.fromkeys(r["knowledge_id"] for r in records if r.get("knowledge_id"))),
                          # Metadata describes actual selected records, not a
                          # propagation notification or proof of UI delivery.
                          "claim_revisions":[{"knowledge_id":kid,"revision":rev}
                              for kid,rev in dict.fromkeys((r["knowledge_id"],
                                  r["revision"] if type(r.get("revision")) is int and r["revision"]>0 else None)
                                  for r in records if r.get("knowledge_id"))],
                          "source_urls":list(dict.fromkeys(url for r in records for url in claim_source_urls(r))),
                          "source":"HDVIA Verified Knowledge Warehouse"})
    # Chronology is based only on explicitly reviewed event years, not
    # guessed from years appearing inside unrelated prose.
    facts.sort(key=lambda x:(x["event_year"] is None,x["event_year"] or 0,x["slot"]))
    return facts, sorted(conflicts) if facet == "topic:27" else conflicts

def render_rich_overview(sections):
    """Render evidence-bound overview using the shared Language Core."""
    from language_core import compose_overview
    return compose_overview(sections)


def render_sections(plan, sections):
    """Arrange by subject, or by comparable topic for comparison.
    Exact repeated text is shown once per entity, without losing coverage."""
    if plan.get("rich_overview") and plan["action"]=="LOOKUP":
        return render_rich_overview(sections)
    from response_structure import compose_scoped
    structured = compose_scoped(plan, sections)
    if structured is not None:
        return structured
    lines=[]
    script=plan["action"]=="GUIDE_SCRIPT"
    compare=plan["action"]=="COMPARE"
    if script: lines.append("Dàn ý thuyết minh theo thông tin hiện có:")
    elif compare: lines.append("Đối chiếu theo cùng các chủ đề:")
    seen={}
    grouped=defaultdict(list)
    for sec in sections:
        grouped[sec["label"] if compare else sec["entity_id"]].append(sec)
    for key,items in grouped.items():
        lines.append((key if compare else items[0]["subject"])+":")
        for sec in items:
            values=[]
            label=sec["subject"] if compare else sec["label"]
            for fact in sec["facts"]:
                norm=" ".join(fact["value"].split())
                # Identical wording at different reviewed years is not a duplicate.
                k=(sec["entity_id"],norm,fact.get("event_year"))
                if k in seen:
                    ref=seen[k]
                    if ref!=sec["label"]: values.append("Nội dung đã trình bày ở mục "+ref+".")
                    continue
                seen[k]=sec["label"]
                year=fact.get("event_year")
                # A reviewed sentence that already opens with its date does
                # not need another copy of the year in front of it.
                if sec.get("facet") in DATED_EVENT_FACETS:
                    values.append(dated_event_text(fact["value"], year))
                    continue
                prefix=(str(year)+": " if year is not None and not re.match(
                    r"^(?:năm\s+)?"+re.escape(str(year))+r"\b", fact["value"], re.I) else "")
                values.append(prefix+fact["value"])
            if values: lines.append("• "+label+": "+"\n  ".join(dict.fromkeys(values)))
            if not values and not sec["facts"] and compare:
                lines.append("• "+label+": Chưa đủ dữ liệu để đối chiếu.")
    return lines


from knowledge_claims import RELATION_TYPES

def _excerpt_scope(row):
    """Preserve reviewed qualifiers; an excerpt cannot broaden its claim."""
    year=row.get("event_year")
    if year is not None and (type(year) is not int or not 1<=year<=9999):
        return None
    scope={"event_year":year}
    for field in ("as_of","scope","valid_from","unit","time_scope"):
        value=row.get(field)
        if value is not None:
            if not isinstance(value,str) or not value.strip():
                return None
            scope[field]=value.strip()
    return scope


def scoped_excerpt_text(fact):
    """Display qualifiers without treating chronology as a causal link."""
    excerpt=fact["fact"].strip()
    qualifiers=[]
    year=fact.get("event_year")
    if year is not None:
        qualifiers.append("năm sự kiện: "+str(year))
    for field,label in (("as_of","mốc"),("scope","phạm vi"),("valid_from","hiệu lực từ"),("unit","đơn vị"),("time_scope","thời kỳ")):
        if fact.get(field) is not None:
            qualifiers.append(label+": "+fact[field])
    return excerpt+(" ("+"; ".join(qualifiers)+")" if qualifiers else "")


def requested_relation_kind(question):
    from answer_focus import request_phrase

    kinds = {key for key, cues in (
        ("PERSON_BIRTHPLACE", ("nơi sinh", "sinh ra")),
        ("PERSON_HOMETOWN", ("quê quán",)),
        ("FOOD_ORIGIN_PLACE", ("nguồn gốc món", "xuất xứ món")),
        ("HISTORICAL_CAPITAL", ("kinh đô",)),
        ("FESTIVAL_LOCATION", ("địa điểm tổ chức lễ hội",)),
    ) if request_phrase(question, *cues)}
    return next(iter(kinds)) if len(kinds) == 1 else None


def direct_relation_assertion(fact, kind, source, target):
    """Check direction and the actual reviewed proposition, then render the quote verbatim."""
    signatures = {
        "PERSON_BIRTHPLACE": ({"PERSON"}, r"(?:được sinh|sinh(?: ra)?) (?:ở|tại)", r"nơi sinh"),
        "PERSON_HOMETOWN": ({"PERSON"}, r"(?:có )?quê(?: quán)? (?:ở|tại)", r"quê quán"),
        "FOOD_ORIGIN_PLACE": ({"FOOD"}, r"(?:có nguồn gốc|xuất xứ) (?:từ|ở|tại)", r"nguồn gốc"),
        "HISTORICAL_CAPITAL": ({"DYNASTY"}, r"(?:đặt |đóng )kinh đô (?:ở|tại)", r"kinh đô"),
        "FESTIVAL_LOCATION": ({"EVENT", "FESTIVAL"}, r"(?:được )?tổ chức (?:ở|tại)", r"địa điểm tổ chức"),
    }
    if kind not in signatures or not target.get("is_geographic"):
        return False
    types, predicate, label = signatures[kind]
    if source.get("entity_type") not in types:
        return False
    a, b = (re.escape(normalize(entity["name"])) for entity in (source, target))
    return bool(re.fullmatch(rf"(?:{a} {predicate} {b}|{label} của {a} (?:là|ở|tại) {b})",
                             normalize(fact)))


def _reviewed_relation_entries(rows, endpoints, year, now):
    """Validate once, before any edge contributes to graph fan-out."""
    for row in rows:
        if not isinstance(row, dict):
            continue
        source = row.get("entity_id")
        value = row.get("value")
        annotations = row.get("relation_links")
        if (not isinstance(source, str) or not source.strip()
                or not isinstance(value, str) or not isinstance(annotations, list)):
            continue
        scope = _excerpt_scope(row)
        if scope is None or (year and str(scope["event_year"] or "") != year):
            continue
        eligible = []
        for link in annotations:
            if not isinstance(link, dict):
                continue
            target, kind, excerpt = (link.get("target_entity_id"), link.get("relation_type"),
                                     link.get("excerpt"))
            if (not isinstance(target, str) or not target.strip()
                    or not isinstance(kind, str) or kind not in RELATION_TYPES
                    or row.get("related_entity_id") not in (None, target)
                    or not (source in endpoints or target in endpoints)
                    or link.get("review_status") != "ANNOTATED_EXISTING_REVIEWED_CLAIM"
                    or not isinstance(excerpt, str) or not excerpt.strip() or excerpt not in value):
                continue
            eligible.append((source, target, kind, excerpt, row))
        if eligible and has_public_evidence(row, now=now):
            yield from eligible


def _group_reviewed_links(groups, now):
    """Materialize only compatible evidence; preserve claim revisions and scope."""
    facts=[]; conflicts=0
    for (source,target,kind),items in sorted(groups.items()):
        if len({(v,tuple(_excerpt_scope(r).items())) for v,r in items})!=1:
            conflicts+=1
            continue
        excerpt,first=items[0]
        facts.append({"entity_id":source,"related_entity_id":target,"relation_type":kind,
                      **_excerpt_scope(first),
                      "topic_id":first["topic_id"],"fact":excerpt,
                      "claim_scopes":[{"entity_id":eid,"topic_id":topic,"knowledge_id":kid,"revision":rev}
                          for eid,topic,kid,rev in dict.fromkeys(
                              (r["entity_id"],r["topic_id"],r["knowledge_id"],
                               r["revision"] if type(r.get("revision")) is int and r["revision"]>0 else None)
                              for _,r in items)],
                      "claim_ids":list(dict.fromkeys(r["knowledge_id"] for _,r in items)),
                      "claim_revisions":[{"knowledge_id": kid, "revision": rev}
                          for kid,rev in dict.fromkeys((r["knowledge_id"], claim_revision(r)) for _,r in items)],
                      "source_urls":list(dict.fromkeys(url for _,r in items for url in claim_source_urls(r, now=now)))})
    return facts,conflicts



def reviewed_pair_links(rows, left, right, year=None, *, now=None):
    """Only direct annotations of existing source-reviewed claims; no inferred edges."""
    now = evidence_instant(now)
    groups = defaultdict(list)
    endpoints = {left, right}
    for source, target, kind, excerpt, row in _reviewed_relation_entries(rows, endpoints, year, now):
        if {source, target} == endpoints:
            groups[(source, target, kind)].append((excerpt, row))
    return _group_reviewed_links(groups, now)


def reviewed_two_hop_paths(rows, left, right, year=None):
    """Find common neighbours of two exact entities using reviewed edges only.

    This bounded graph retrieval is a research lead, not a transitive
    relationship, causal explanation, or authority to publish. Each leg
    retains its independent evidence and temporal qualifiers.
    """
    if (not isinstance(left, str) or not left.strip()
            or not isinstance(right, str) or not right.strip() or left == right
            or len(rows) > 2000):
        return []
    now = evidence_instant()
    neighbours = {left: set(), right: set()}
    indexed = defaultdict(lambda: defaultdict(list))
    for source, target, kind, excerpt, row in _reviewed_relation_entries(rows, neighbours, year, now):
        if source in neighbours and target not in neighbours:
            endpoint, middle = source, target
        elif target in neighbours and source not in neighbours:
            endpoint, middle = target, source
        else:
            continue
        neighbours[endpoint].add(middle)
        if len(neighbours[endpoint]) > 128:
            return []
        indexed[endpoint, middle][source, target, kind].append((excerpt, row))
    common = neighbours[left] & neighbours[right]
    if len(common) > 32:
        return []
    paths = []
    for middle in sorted(common):
        first, first_conflicts = _group_reviewed_links(indexed[left, middle], now)
        second, second_conflicts = _group_reviewed_links(indexed[right, middle], now)
        if first and second and not (first_conflicts or second_conflicts):
            left_ids={kid for edge in first for kid in edge["claim_ids"]}
            right_ids={kid for edge in second for kid in edge["claim_ids"]}
            # A single storage record cannot establish two independently
            # selected legs. Shared provenance is not source corroboration.
            if not left_ids or not right_ids or left_ids & right_ids:
                continue
            years={edge.get("event_year") for edge in first+second}
            temporal_state=("SAME_REVIEWED_EVENT_YEAR_ONLY" if len(years)==1 and None not in years
                            else "DIFFERENT_REVIEWED_EVENT_YEARS" if None not in years
                            else "TEMPORAL_ALIGNMENT_UNCONFIRMED")
            paths.append({"intermediate_entity_id": middle,
                          "legs": [first, second],
                          "claim_ids": list(dict.fromkeys(
                              kid for edge in first + second for kid in edge["claim_ids"])),
                          "temporal_state":temporal_state,
                          "source_independence_verified":False,
                          "causal_relation_verified":False,
                          "state": "INDIRECT_EVIDENCE_REVIEW_REQUIRED",
                          "direct_relation_verified": False,
                          "publication_authorized": False})
    return paths


def compare_approved_population(jobs, claim_index, year, value_for_row, *, confirm_rows=None):
    """Narrow pilot: approved population totals only, same measurement contract.

    Candidate, ambiguous, conflicting or differently scoped numbers never enter
    the computed comparison. Do not derive comparability from prose or name.
    """
    selected=[j for j in jobs if j["facet"]=="topic:31/population_total"]
    if len(selected)!=2:
        return {"state":"NOT_APPLICABLE","text":""}
    if any(j["entity"].get("entity_type")!="PROVINCE" for j in selected):
        return {"state":"NOT_COMPARABLE","text":""}
    if len({j["entity"]["entity_id"] for j in selected})!=2:
        return {"state":"NOT_COMPARABLE","text":""}
    values=[]; selected_rows=[]
    for job in selected:
        rows=[r for r in claim_index.get((job["entity"]["entity_id"],job["facet"]),())
              if value_for_row(r,job,year)]
        if not rows:
            return {"state":"INSUFFICIENT_EVIDENCE","text":""}
        # Require every eligible record to agree; never cherry-pick a favorable
        # approved value while a conflicting record exists.
        signatures={(r.get("value"),str(r.get("as_of") or ""),str(r.get("scope") or ""),
                     str(r.get("comparison_scope_id") or ""),str(r.get("unit") or "")) for r in rows}
        if len(signatures)!=1:
            return {"state":"CONFLICT","text":""}
        if not all(r.get("human_approved") is True and r.get("knowledge_id") and
                   r.get("comparison_scope_id") and r.get("unit")=="person" and
                   claim_source_urls(r)
                   for r in rows):
            return {"state":"REVIEW_REQUIRED","text":""}
        value,as_of,scope,scope_id,unit=next(iter(signatures))
        values.append((job["entity"]["name"],value,as_of,scope,scope_id,unit))
        selected_rows.extend(rows)
    a,b=values
    if a[2:]!=b[2:]:
        return {"state":"NOT_COMPARABLE","text":""}
    if confirm_rows is not None and not confirm_rows(selected_rows):
        return {"state":"INSUFFICIENT_EVIDENCE","text":""}
    diff=abs(a[1]-b[1])
    # Present an estimate, not exact counts inferred from rounded data.
    if diff==0:
        text="Hai địa phương có cùng mức ước tính dân số theo bộ số liệu được duyệt."
    elif diff<10000:
        text="Hai mức ước tính chênh nhau dưới 10 nghìn người; không nên diễn giải quá mức."
    else:
        larger=a[0] if a[1]>b[1] else b[0]
        smaller=b[0] if a[1]>b[1] else a[0]
        rounded=(diff+5000)//10000*10000
        text=f"{larger} có mức ước tính dân số cao hơn {smaller} khoảng {rounded:,} người.".replace(",",".")
    return {"state":"COMPARABLE","text":text+" Cùng mốc "+a[2]+" và phạm vi thống kê đã duyệt."}


EXPLANATION_ASPECTS={"CAUSE":"Nguyên nhân và yếu tố góp phần",
                     "PROCESS":"Quá trình phát triển","SIGNIFICANCE":"Ý nghĩa và giá trị"}

def explanation_request(text):
    # Explicit pilot wording only; preserve general question routing.
    q=normalize(text,fold=True)
    q=" ".join(w for w in q.split() if w!="zzsubjectboundaryzz")
    if q.startswith(("phan tich nguyen nhan ","phan tich qua trinh ","phan tich y nghia ","phan tich gia tri ")) or q=="vi sao con giu duoc cau truc do thi":
        return q
    return None

def requested_explanation_aspect(key):
    if key.startswith("phan tich nguyen nhan ") or key == "vi sao con giu duoc cau truc do thi":
        return "CAUSE"
    if key.startswith(("phan tich y nghia ", "phan tich gia tri ")):
        return "SIGNIFICANCE"
    if key.startswith("phan tich qua trinh "):
        return "PROCESS"
    return None


def collect_explanation(rows, entity_id, request_key):
    """Match the exact reviewed phenomenon, never infer causation from chronology."""
    groups=defaultdict(list)
    for row in rows:
        if row.get("entity_id")!=entity_id or not has_public_evidence(row):
            continue
        # An explanation about a second entity is not a single-subject
        # explanation unless that relation is explicitly resolved.
        if row.get("related_entity_id"):
            continue
        if not isinstance(row.get("value"),str) or _excerpt_scope(row) is None:
            continue
        for note in row.get("explanation_annotations") or []:
            if not isinstance(note,dict): continue
            aspect=note.get("aspect"); target=note.get("target_key"); excerpt=note.get("excerpt")
            keys=note.get("request_keys")
            if (aspect not in EXPLANATION_ASPECTS or not isinstance(target,str) or not target
                    or not isinstance(keys,list) or request_key not in keys
                    or note.get("review_status")!="ANNOTATED_EXISTING_REVIEWED_CLAIM"
                    or not isinstance(excerpt,str) or not excerpt.strip() or excerpt not in row["value"]):
                continue
            groups[(aspect,target)].append((excerpt,row))
    # Reviewed background may accompany the requested aspect only.
    required = requested_explanation_aspect(request_key)
    if required and not any(aspect == required for aspect, _ in groups):
        return [],0
    # Multiple independently annotated aspects can explain one phenomenon.
    # Different targets or incompatible qualifiers cannot be combined.
    # Never manufacture a causal link between the excerpts.
    if len({target for _,target in groups})>1:
        return [],1
    if len({tuple(_excerpt_scope(row).items())
            for items in groups.values() for _,row in items})>1:
        return [],1
    facts=[]
    for (aspect,target),items in sorted(groups.items(),
            key=lambda group: list(EXPLANATION_ASPECTS).index(group[0][0])):
        if len({(v,r["topic_id"],tuple(_excerpt_scope(r).items())) for v,r in items})!=1:
            return [],1
        excerpt,first=items[0]
        facts.append({"entity_id":entity_id,"claim_key":first["topic_id"],"claim_slot":aspect,
                      **_excerpt_scope(first),
                      "target_key":target,"fact":excerpt,"label":EXPLANATION_ASPECTS[aspect],
                      "claim_ids":list(dict.fromkeys(r["knowledge_id"] for _,r in items)),
                      "claim_revisions":[{"knowledge_id":kid,"revision":rev} for kid,rev in dict.fromkeys((r["knowledge_id"],claim_revision(r)) for _,r in items)],
                      "source_urls":list(dict.fromkeys(url for _,r in items for url in claim_source_urls(r)))})
    return facts,0
