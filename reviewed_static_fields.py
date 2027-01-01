"""Reconcile narrow, static facts that the broad intent classifier can misroute.

Only used with a unique, currently published, subject-bound question and
its reviewed value. No ledger write or external request is made here.
"""
from datetime import date
import re
import unicodedata

from knowledge_claims import claim_citations, claim_source_urls
from knowledge_recognition import normalize
from reviewed_question_support import _LIVE, _contains

_SPECIAL = re.compile(
    r"([^.;!?\n]+) được xếp hạng di tích quốc gia đặc biệt(?: trong đợt ([1-9]\d?))? theo "
    r"Quyết định ([1-9]\d{0,5}/QĐ-TTg) ngày (\d{2})/(\d{2})/(\d{4})\.")
_RANK = re.compile(
    r"Ngày (\d{2})/(\d{2})/(\d{4}), Bộ Văn hóa(?: – Thông tin|, Thể thao và Du lịch) "
    r"xếp hạng ([^.;!?\n]+) là di tích quốc gia\.")
_INAPPROPRIATE = re.compile(
    r"\b(?:tu van|xac nhan ho|dia chi|dien thoai|cuu ho|dat ve|duong di|tin tuc|nguy hiem|"
    r"toi nay|sap toi|nam nay|dang dien ra|tuan nay|gia tien|mo ban|tuong lai|lich su kien)\b")


def _date(d, m, y):
    try:
        issued = date(int(y), int(m), int(d))
    except ValueError:
        return None
    return issued if issued <= date.today() else None


def _ranked(row, question, value):
    """Compare full titles, including any other properties in a joint decision."""
    from heritage_scope import _dated_decision_provenance
    if row['topic_id'] not in {'topic:16', 'topic:12'}:
        return False
    if match := _SPECIAL.fullmatch(value):
        title, batch, decision, day, month, year = match.groups()
        issued = _date(day, month, year)
        if (not issued or row.get('domain') != 'HERITAGE' or row['topic_id'] != 'topic:16'
                or not _contains(title, row["entity"])
                or not _dated_decision_provenance(row, issued, decision)):
            return False
        suffix = (r" nằm trong đợt xếp hạng di tích quốc gia đặc biệt nào" if batch else
                  r" được xếp hạng di tích quốc gia đặc biệt (?:vào )?(?:khi nào|năm nào)")
        return bool(re.fullmatch(re.escape(title) + suffix, question, re.I))
    if not (match := _RANK.fullmatch(value)):
        return False
    issued = _date(*match.groups()[:3])
    if (not issued or row.get("event_year", issued.year) != issued.year
            or row.get("event_date", issued.isoformat()) != issued.isoformat()
            or not _contains(match[4], row["entity"])):
        return False
    asked = re.fullmatch(r"(.+) được xếp hạng di tích quốc gia (?:khi nào|vào thời điểm nào|vào năm nào)",
                         question, re.I)
    if not asked:
        return False
    if normalize(asked[1]) == normalize(match[4]):
        return True
    # Some official titles spell out the service branch and the station.
    # The named numbered unit and the province must both be identical.
    place = re.escape(row["entity"])
    unit = re.fullmatch(r"Địa điểm lưu niệm ((?:Đại đội|Tiểu đội|Trung đội) \d+) ở " + place, asked[1])
    return bool(unit and _contains(row.get("scope", ""), unit[1])
                and re.fullmatch(r"địa điểm lưu niệm thanh niên xung phong " + re.escape(unit[1])
                                 + r" hy sinh ở ga [^.,;!?]+, " + place, match[4]))


def _built(row, q, value):
    """In two adjacent sentences bind a worship assertion and its completion year."""
    match = re.fullmatch(r"([^.,;!?]+) thờ ai và được xây dựng xong vào năm nào", q, re.I)
    if not match or not _contains(match[1], row["entity"]):
        return False
    fact = re.fullmatch(re.escape(match[1]) +
                        r" thờ ([^.,;!?]+)\. Công trình được xây xong vào năm ([1-9]\d{2,3})\.", value)
    if (not fact or not 2 <= len(fact[1].split()) <= 6
            or not all(part.isalpha() and part[0].isupper() for part in fact[1].split())
            or re.search(r"\b(?:chưa|không|hoặc|có thể|chưa rõ|vô danh)\b", fact[1], re.I)):
        return False
    if row.get("event_date") is not None:
        try:
            if date.fromisoformat(row["event_date"]).year != int(fact[2]):
                return False
        except (TypeError, ValueError):
            return False
    return row.get("event_year", int(fact[2])) == int(fact[2]) <= date.today().year


def static_relation(row):
    """Return the allowed set of resolved gaps or None for an unsupported pair."""
    if (len(claim_source_urls(row)) < 2 or row.get("conflicts") or row.get("conflict_count")
            or row.get("related_entity_id")):
        return None
    q = unicodedata.normalize("NFC", row["question"]).strip().removesuffix("?")
    value = unicodedata.normalize("NFC", row["value"]).strip()
    if _LIVE.search(normalize(q, fold=True)) or _INAPPROPRIATE.search(normalize(q, fold=True)):
        return None
    if row["domain"] in {"HISTORY", "HERITAGE"} and _ranked(row, q, value):
        gaps = {"năm xếp hạng di tích quốc gia"}
        # Only a noun in the *verbatim* monument name can cause the
        # accent-insensitive date parser to misread "Mạt" as "mất".
        if re.search(r"\bMạt\b", q) and not re.search(r"\b(?:mất|qua đời)\b", q, re.I):
            gaps.add("năm mất")
        return gaps
    if row["domain"] == "HERITAGE" and _built(row, q, value):
        return {"thời điểm xây dựng"}
    if (not _contains(q, row["entity"]) or not _contains(value, row["entity"])
            or re.search(r"\b(?:chưa|không|ngoại trừ|có thể|dự kiến|hoặc|nghi là)\b", value, re.I)):
        return None
    if row["domain"] == "HISTORY" and row["topic_id"] == "topic:12":
        event_time = re.fullmatch(r"Ngày (\d{2}/\d{2}/\d{4}), (.+) ở " + re.escape(row["entity"])
                                  + r" diễn ra lúc nào và ở đâu", q)
        if event_time and re.fullmatch(r"Lúc (?:[01]?\d|2[0-3]) giờ ngày " + re.escape(event_time[1])
                                      + ", " + re.escape(event_time[2]) + r" diễn ra tại [^.;!?]+\.", value):
            event = _date(*event_time[1].split('/'))
            if (event and event.year < date.today().year and row.get("event_year", event.year) == event.year
                    and row.get("event_date", event.isoformat()) == event.isoformat()):
                return set()
        if re.search(r"\bgắn với sự kiện (?:nào|gì)(?: ngày \d{1,2}/\d{1,2}/\d{4})?$", q):
            day = re.match(r"Ngày (\d\d)/(\d\d)/(\d{4}), ", value)
            if not day or not (event := _date(*day.groups())) or event.year >= date.today().year:
                return None
            if row.get("event_year", event.year) != event.year:
                return None
            if row.get("event_date", event.isoformat()) != event.isoformat():
                return None
            site = q.partition(" gắn với sự kiện ")[0].rsplit(", ", 1)[-1]
            if normalize(site) == normalize(row["entity"]):
                site = q.partition(" gắn với sự kiện ")[0].rsplit(", ", 1)[0]
            site = normalize(site).replace("ngôi nhà nhỏ ", "ngôi nhà ")
            if (not site or normalize(site) == normalize(row["entity"])
                    or not _contains(value, site)):
                return None
            def numbers(text):
                return [int(n) for n in re.findall(r"\d+", text)]
            if " ngày " in q:
                if numbers(q) != numbers(day[0]):
                    return None
            elif numbers(q) != numbers(value[day.end():]):
                return None
            return {"sự kiện liên quan"}
        if "có liên hệ gì với chiến dịch " in q and "chiến dịch " in value.lower():
            target = q.partition("có liên hệ gì với chiến dịch ")[2]
            subject = q.partition(" có liên hệ gì với chiến dịch ")[0]
            if (target and len(subject.split()) >= 3 and _contains(value, subject)
                    and _contains(value, "chiến dịch " + target)
                    and normalize(subject) != normalize(row["entity"])
                    and re.search(r"\b(?:quyết định|mở|chuẩn bị|chỉ huy) chiến dịch ", value)):
                return set()
    if row["domain"] == "HERITAGE" and row["topic_id"] == "topic:16":
        statue = re.fullmatch(r"Ngoài (?:các )?([^,]+), trên (Tượng đài [^,]+) còn có hình ảnh ai", q)
        if (statue and _contains(statue[2], row["entity"]) and _contains(row["scope"], statue[2])
                and value.startswith(statue[2]+" thể hiện ")
                and _contains(value, statue[1]) and re.search(r" (?:cùng|và) [^.;!?]+\.$", value)):
            return set()
        trace = re.fullmatch(r"Ở (.+?) (?:tại|ở) " + re.escape(row["entity"])
                             + r", dấu (?:vết|tích) nào còn gợi (?:hình dáng )?(.+) xưa", q)
        if (trace and _contains(value, trace[1]) and _contains(row["scope"], trace[2])
                and value.endswith(f" là dấu tích của {trace[2]} cũ.")
                and re.findall(r"\d+", q) == re.findall(r"\d+", value)):
            return set()
    if (row["domain"] == "CULTURE" and row["topic_id"] == "topic:25" and q.startswith("Vì sao ")):
        statement = re.split(r"\b(?:nhờ|do|bởi vì)\b", value, maxsplit=1)
        if len(statement) == 2 and statement[1].strip() and _contains(q, row["entity"]):
            # Optional provincial qualification can appear between the
            # name and predicate, but do not discard the predicate itself.
            assertion = normalize(statement[0])
            subject, sep, predicate = assertion.partition(" có ")
            question = normalize(q).removeprefix("vì sao ")
            from knowledge_recognition import recognize
            places = recognize(q).get("entities", ())
            suffixes = {""}
            if len(places) == 2:
                site, place = places
                if (site.get("entity_id") == row["entity_id"] and site.get("admin_code")
                        and site.get("admin_code") == place.get("admin_code")
                        and place.get("is_geographic")
                        and re.sub("^(?:tỉnh|thành phố) ", "", normalize(site.get("province"))) == normalize(place["name"])):
                    suffixes.add(" ở " + normalize(place["name"]))
            if (sep and any(question == subject + tail + " có " + predicate for tail in suffixes)
                    and not re.search(r"\b(?:và|hay|không|chưa|nào|ai|gì)\b", question)):
                return set()
    return None


def eligible_misroute(base):
    if not isinstance(base, dict) or base.get("ok") is not True:
        return False
    if base.get("operational_evidence") or base.get("route_alternatives"):
        return False
    cognition = base.get("cognition") or {}
    if (not isinstance(cognition, dict) or not isinstance(cognition.get("synthesis") or {}, dict)
            or not isinstance(cognition.get("coverage", ()), (list, tuple))
            or not all(isinstance(c, dict) for c in cognition.get("coverage", ()))
            or not isinstance(base.get("knowledge_evidence") or [], (list, tuple))
            or not all(isinstance(c, dict) for c in base.get("knowledge_evidence") or [])):
        return False
    if (cognition.get("synthesis") or {}).get("conflicts") or any(
            c.get("conflict_count") or c.get("unconfirmed_fact_count") or c.get("reviewed_scope_incomplete")
            for c in cognition.get("coverage", ())):
        return False
    status = base.get("data_status")
    if base.get("intent") in {"RELATIONSHIPS", "MEDIA", "TRANSPORT", "FESTIVAL"}:
        return status == "UNKNOWN" and not base.get("knowledge_evidence")
    if base.get("intent") not in {"HISTORY", "CULTURE", "GENERAL_QA", "RELIGION", "HERITAGE",
                                  "ARCHITECTURE", "GEOGRAPHY", "DESTINATION"}:
        return False
    if status == "PARTIAL":
        return bool(cognition.get("coverage")) and len(base.get("knowledge_evidence") or []) == 1
    if status == "REFERENCE":
        return not any(x.get("claim_ids") for x in base.get("knowledge_evidence") or [])
    return status == "UNKNOWN" and not base.get("knowledge_evidence")


def resolve_static(base, row, confirm):
    from learning_recheck import reviewed_answer, traceable
    allowed = static_relation(row)
    gaps = base.get("answer_scope_gaps") or []
    if (allowed is None or not eligible_misroute(base) or set(gaps) - allowed
            or (base.get("scope_incomplete") and not gaps)):
        return None
    if base.get("data_status") == "PARTIAL":
        # A generic category can be recognized as a separate place.
        # Only a fully bound, dated designation can resolve that false split.
        if ("năm xếp hạng di tích quốc gia" not in allowed
                or not traceable({**base, "data_status": "VERIFIED"}, row)):
            return None
        for part in base["cognition"]["coverage"]:
            if part.get("status") == "AVAILABLE" and part.get("entity_id") == row["entity_id"]:
                continue
            if (part.get("status") != "MISSING" or part.get("topic_id") != row["topic_id"]
                    or normalize(part.get("subject")) not in {"vườn quốc gia", "ruộng bậc thang"}
                    or not normalize(row["question"]).startswith(normalize(part["subject"])+" ")):
                return None
    result = reviewed_answer(row)
    if not result or not traceable(result, row):
        return None
    fact = result["knowledge_evidence"][0]
    if not confirm(row["entity_id"], row["topic_id"], fact):
        return None
    out = {**base, **result, "scope_incomplete": False, "answer_scope_gaps": [],
           "knowledge_enrichment": None, "self_healing": None,
           "scope_resolution": {"state": "REVIEWED_STATIC_FIELD", "new_identity_created": False},
           "adaptive_route": {"strategy": "REVIEWED_STATIC_FIELD", "previous_status": base["data_status"],
                              "jobs": 1, "additional_plans": 1, "new_identity_created": False}}
    out.pop("cognition", None)
    return out


def _museum_by_landmark(row, site, plain, explicit):
    """Recognize a joint citation title, never infer identity from nearness alone."""
    name = row["entity"]
    if (row["domain"] != "CULTURE" or row["topic_id"] != "topic:18"
            or site != "Bảo tàng " + name):
        return False
    # Both readings must resolve the same named province/city. The caller
    # already checked ID, admin code, purpose, cardinality and ambiguity.
    parent = explicit["entities"][0]
    kind = parent.get("admin_type")
    if kind not in {"tỉnh", "thành phố"}:
        return False
    for rec in (plain, explicit):
        entity = rec["entities"][0]
        if (entity.get("admin_type") != kind
                or normalize(entity.get("province") or "") != kind + " " + normalize(name)):
            return False
    match = re.fullmatch(
        r"Bảo tàng (?:bên |ngay )?cạnh di tích ([^\W\d_]+(?: [^\W\d_]+){0,5}) "
        + re.escape(name) + r" (?:lưu giữ và )?trưng bày [^.!?;\n]+[.]?", row["value"])
    if not match or re.search(r"\b(?:không|chưa|hoặc|hay|khác|và)\b", match[1].casefold()):
        return False
    title = f"Khu di tích {match[1]} và bảo tàng {kind} {name}".casefold()
    citations = claim_citations(row)
    return bool(citations and len(citations) == len(row["provenance"]) and all(
        isinstance(item.get("locator"), str)
        and item["locator"].split(",", 1)[0].strip().casefold() == title
        for item in citations))


def museum_intro(row):
    """A museum with the same title as its parent locality needs site evidence."""
    if row.get("topic_id") != "topic:18":
        return False
    name = normalize(row.get("entity"))
    return (bool(name)
            and normalize(row.get("question")) in {
                f"giới thiệu về bảo tàng {name} ở {name}",
                f"giới thiệu về bảo tàng {name} tại {name}"})


def direct_museum_evidence(row, recognition):
    """Only a direct approved title can anchor an otherwise unnamed description.

    Do not demand that every paragraph repeat the institution. Any explicit
    site, proper name or landmark still needs the full attribution checks.
    Never use this exception for a guessed spelling or an inferred title.
    """
    text = unicodedata.normalize("NFC", row["value"])
    named = re.search(r"\b(?:bao tang|di tich|nha trung bay|phong trung bay|dinh|chua|den|"
                      r"mieu|lang|nha tho|dia dao|khu luu niem)\b", normalize(text, fold=True))
    if named or any(w[0].isupper() for w in re.findall(r"[^\W\d_]+", text)[1:]):
        return museum_evidence(row, recognition)
    if (recognition.get("unresolved_geographic_mentions")
            or row.get("conflicts") or row.get("conflict_count")
            or row.get("domain") != "CULTURE"):
        return False
    if any(key in row for key in ("scope", "curator_approved_for_publication",
                                  "identity_resolution_status", "rights_status")):
        from reviewed_question_support import scoped_record
        return scoped_record(row)
    # Older descriptions may omit optional citation fields. If present,
    # every such field must agree with the current published revision.
    citations = claim_citations(row)
    return (bool(citations) and len(citations) == len(row["provenance"])
            and all(key not in item or item[key] == row[key] for item in citations
                    for key in ("entity_id", "topic_id", "revision", "status")))


def museum_evidence(row, recognition, canonical=None):
    """Do not infer a museum from the parent locality alone, even for a direct title."""
    from reviewed_question_support import consistent_citations, scoped_record
    if (row.get("domain") != "CULTURE" or row.get("conflicts") or row.get("conflict_count")
            or not consistent_citations(row)
            or (any(key in row for key in ("scope", "curator_approved_for_publication",
                                          "identity_resolution_status", "rights_status"))
                and not scoped_record(row))):
        return False
    name = row["entity"]
    return _site_readings(row, "Bảo tàng " + name, recognition,
                          recognition if canonical is None else canonical)


def legacy_site_scope(query, row, recognize):
    """Require identical geographic roles before replaying a historical site FAQ.

    Legacy curated imports sometimes lack the newer scope metadata. Never
    render them directly. The canonical engine still has to answer in full.
    """
    if (not row.get("origin_candidate_ids") or "scope" in row
            or row.get("domain") not in {"CULTURE", "ARCHITECTURE"}
            or row.get("topic_id") not in {"topic:18", "topic:25", "topic:27"}
            or any(key in row for key in ("curator_approved_for_publication",
                                         "identity_resolution_status","rights_status"))):
        return False
    canonical, name = row["question"], row["entity"]
    asked = re.fullmatch(r"Giới thiệu về ([^,;.!?]+) ở " + re.escape(name) + r"\??", canonical)
    if not asked or not _contains(row["value"], name):
        return False
    return _site_readings(row, asked[1], recognize(query), recognize(canonical))


def _site_readings(row, site, plain, explicit):
    name = row["entity"]

    def subjects(rec):
        if (rec.get("purpose") != "LOOKUP" or rec.get("ambiguities")
                or rec.get("unresolved_geographic_mentions")):
            return []
        entities = rec.get("entities") or []
        if any(not e.get("is_geographic") or not e.get("admin_code") or not e.get("entity_id")
               or not e.get("name")
               or e.get("recognition_status") == "PENDING_OFFICIAL_RECONCILIATION" for e in entities):
            return []
        return [(e["entity_id"], e["name"], e["admin_code"]) for e in entities]
    roles = subjects(explicit)
    if (not roles or subjects(plain) != roles or roles[-1][:2] != (row["entity_id"], name)
            or len(roles) > 2):
        return False
    if site == "làng nghề":
        permitted = {"lang"}
        valid = (row["topic_id"] == "topic:25" and len(roles) == 1
                 and re.search(r"\b(?:nghề|làng)\b", normalize(row["value"])))
    else:
        permitted = {"bao tang"} if site.startswith("Bảo tàng ") else set()
        valid = (_contains(row["value"], site)
                 and (len(roles) == 2 and roles[0][1] == site and roles[0][2] == roles[1][2]
                      or len(roles) == 1 and site == "Bảo tàng " + name))
        if site == "Bảo tàng " + name:
            # A space after the locality is not a title boundary. Require a
            # predicate about this museum or the exact joint landmark record.
            text = unicodedata.normalize("NFC", row["value"])
            named = re.match(re.escape(site) + r" (?:trưng bày|lưu giữ|giới thiệu|là nơi|tọa lạc|nằm ở|nằm tại) ", text)
            if len(re.findall(r"\bbảo tàng\b", text, re.I)) != 1:
                return False
            valid = bool(valid and named)
            if not valid and len(roles) == 1:
                valid = _museum_by_landmark(row, site, plain, explicit)
    return bool(valid and all(
        normalize(tag, fold=True) in permitted
        for rec in (plain, explicit) for tag in rec.get("unresolved_specific", ())))
