"""Match a historical question to a subject, event and requested field.

The entity index supplies the parent identity. A province or dynasty alone
does not identify a monument or artefact. Each requested field is a separate
job, so missing and conflicting evidence only hold that field.
"""
import re

from knowledge_recognition import normalize


def _fold(text):
    return normalize(text, fold=True)


_PERIOD = re.compile(r"\bton tai (?:tu )?(?:nam )?(\d{3,4}) (?:den |toi )?(?:nam )?(\d{3,4})\b")
_LIFETIME = re.compile(r"\(\s*(\d{3,4})\s*[-–—]\s*(\d{3,4})\s*\)")
_YEAR = r"(?:nam |ngay \d{1,2} \d{1,2} )([1-9]\d{3})\b"
_RANK = r"(?:xep hang|xep|cong nhan) (?:la |o cap )?(?:di tich )?quoc gia"
_OBJECT_FIELDS = (
    ("dating", "niên đại của hiện vật", r"\b(?:nien dai|tuoi cua)\b",
     r"\bnien dai (?:khoang |tu |vao )?(?:nam )?(?:\d{3,4}|the ky [ivxlcdm0-9]+)\b"),
    ("made", "năm chế tác hiện vật", r"\b(?:co tu nam|che tac|lam vao nam|duc vao nam)\b",
     r"\b(?:co tu|che tac|lam|duc) (?:vao )?" + _YEAR),
    ("completed", "năm hoàn thành hiện vật", r"\b(?:duc xong|hoan thanh|hoan tat)\b",
     r"\b(?:duc xong|hoan thanh|hoan tat) (?:vao )?" + _YEAR),
    ("designation", "năm công nhận bảo vật quốc gia", r"\bcong nhan (?:la )?bao vat quoc gia\b",
     r"\bcong nhan (?:la )?bao vat quoc gia (?:vao )?" + _YEAR),
    ("custody", "nơi lưu giữ hiện vật", r"\b(?:luu giu|bao quan|trung bay)\b",
     r"\b(?:luu giu|bao quan|trung bay) (?:tai|o) \w+"),
    ("material", "chất liệu của hiện vật", r"\b(?:chat lieu|lam bang|lam tu)\b",
     r"\b(?:chat lieu(?: la)?|lam bang|lam tu) \w+"),
    ("commission", "người cho đúc hiện vật", r"\b(?:vua nao|ai) (?:cho|sai|ra lenh) duc\b",
     r"\b(?:vua|hoang de) (?:\w+ ){1,5}(?:cho|sai|ra lenh) duc\b"),
)


def _object_name(masked):
    # Retain the complete residual noun phrase, including an unfamiliar name.
    phrase = re.sub(r"\bzzsubjectboundaryzz(?: zzsubjectboundaryzz)*\b", "@", _fold(masked))
    phrase = re.sub(r"^(?:thoi |duoi )?@ ", "", phrase)
    phrase = re.split(r" (?:duoc|co|voi|va|lam|luu giu|bao quan|trung bay|hoan thanh)\b| @", phrase)[0]
    phrase = re.split(r"\b(?:nao cho(?: duc)?|nao cua|tuoi cua|cho duc|sai duc|ra lenh duc) ", phrase)[-1]
    return re.sub(r"^(?:bo|chiec|cai|hien vat) ", "", phrase).strip()


def _site_name(query, recognition):
    """Keep the full noun phrase rather than using its last place name."""
    spans = recognition.get("mention_spans", ())
    if len(spans) != 1:
        return ""
    words = normalize(query).split()[:spans[0]["end"]]
    prefix = _fold(" ".join(words[:spans[0]["start"]])) + " "
    prefix = re.sub(r"^(?:phan biet |cho biet )?(?:nam (?:nao )?)?", "", prefix)
    prefix = re.sub(r"^(?:unesco (?:ghi danh|cong nhan)|quyet dinh nao xep(?: hang)?) ", "", prefix)
    count = len(prefix.split()) + spans[0]["end"] - spans[0]["start"]
    return " ".join(words[-count:])


def heritage_plan(query, masked, recognition):
    entities = recognition.get("entities", ())
    if (len(entities) != 1 or recognition.get("purpose") != "LOOKUP"
            or recognition.get("unresolved_specific") or recognition.get("ambiguities")
            or entities[0].get("recognition_status") == "PENDING_OFFICIAL_RECONCILIATION"):
        return None
    entity = entities[0]
    text = _fold(query)
    jobs = []

    def add(facet, field, label, pattern, subject=""):
        jobs.append(dict(entity=entity, facet=facet, strict=True, label=label,
                         history_field=field, assertion=pattern, history_subject=subject))

    if entity.get("entity_type") == "DYNASTY":
        obj = _object_name(masked)
        if re.search(r"\bton tai\b", text):
            duration = bool(re.search(r"\b(?:bao nhieu|may) nam\b", text))
            add("topic:11", "duration" if duration else "period",
                "số năm tồn tại của triều đại" if duration else "thời gian tồn tại của triều đại", _PERIOD.pattern)
        if re.search(r"\b(?:dong do|kinh do)\b", text) and re.search(r"\b(?:o dau|tai dau|noi nao)\b", text):
            add("topic:11", "capital", "nơi đóng đô", r"\b(?:dong do|dat kinh do) (?:tai|o) \w+")
        for field, label, cue, pattern in _OBJECT_FIELDS:
            if re.search(cue, text):
                add("topic:11", field, label, pattern, obj or "@")
    elif entity.get("is_geographic"):
        national = re.search(r"\b(?:di tich quoc gia|xep hang quoc gia|cap quoc gia)\b", text)
        unesco = "unesco" in text and re.search(r"\b(?:ghi danh|cong nhan|ghi vao|dua vao)\b", text)
        if not (national or unesco) or not re.search(
                r"\b(?:nam|khi nao|bao gio|thoi diem nao|quyet dinh)\b", text):
            return None
        site = _site_name(query, recognition)
        if unesco:
            add("topic:16/inscription", "unesco", "năm UNESCO ghi danh", None, site)
        if national:
            rank = _RANK + (r" dac biet" if "quoc gia dac biet" in text else r"(?: dac biet)?")
            decision = "quyet dinh" in text
            if decision:
                add("topic:16", "decision", "số quyết định xếp hạng trong nước", rank, site)
            if not decision or re.search(r"\b(?:nam nao|nam may|khi nao|thoi diem nao)\b", text):
                add("topic:16", "rank", "năm xếp hạng di tích quốc gia", rank, site)
            # A recognized span can be a prefix of another site. Limit the
            # active decision shortcut to complete single-field requests.
            title = re.escape(_fold(site))
            designation = r"di tich quoc gia dac biet"
            direct = rf"{title} duoc xep hang {designation} "
            for job in jobs:
                if job["history_field"] == "decision":
                    job["active_rank_query"] = bool(re.fullmatch(
                        rf"(?:quyet dinh nao xep hang {title} la {designation}|{direct}theo quyet dinh nao)", text))
                elif job["history_field"] == "rank":
                    job["active_rank_query"] = bool(re.fullmatch(
                        direct + r"(?:vao )?(?:nam nao|nam may|khi nao)", text))
    if not jobs:
        return None
    if re.search(r"\b(?:(?:khong|chua) (?:duoc|phai|ghi|co|xep)|truoc nam|sau nam)\b|\b\d{4}\b", text):
        for job in jobs:
            job["hold"] = True
    return {"action": "LOOKUP", "scope_mode": "HISTORICAL_FIELDS", "duration_minutes": None,
            "topics": list(dict.fromkeys(j["facet"] for j in jobs)), "excluded_topics": [],
            "specialist_detail_scope": True, "shared_qualified_gap_scope": True, "jobs": jobs}


def historical_safety_name_rank_request(query, recognition):
    """An exact historical designation of an An toàn khu is not a safety ask.

    Keep compound questions, actual safety requests and unresolved places on
    their existing routes.  Admission depends on an exact, single rank field
    recognized independently of the warehouse.
    """
    if not re.search(r"\ban toan khu\b", _fold(query)):
        return False
    plan = heritage_plan(query, "", recognition)
    if not plan or len(plan["jobs"]) != 1:
        return False
    job = plan["jobs"][0]
    return (job.get("active_rank_query") is True and not job.get("hold")
            and job.get("history_field") in {"rank", "decision"}
            and _fold(job["history_subject"]).startswith("an toan khu ")
            and _fold(job["entity"].get("name")).startswith(("atk ", "an toan khu ")))


def _reviewed_period(value, dynasty):
    # Preserve parentheses and dash while reading dates. A number in a
    # biography, secondary sentence or competing date range is not a reign.
    first = re.split(r"[.;!?\n]", value, maxsplit=1)[0]
    spans = _PERIOD.findall(_fold(value)) + _LIFETIME.findall(value)
    if len(spans) != 1:
        return None
    if parens := _LIFETIME.search(first):
        prefix = _fold(first[:parens.start()])
        if not re.fullmatch(
                rf"(?:vuong )?{dynasty}"
                r"(?: la (?:mot )?(?:vuong trieu|trieu dai)(?: quan chu)?"
                r"(?: dau tien| cuoi cung)?(?: cua \w+(?: \w+)?)?)?", prefix):
            return None
    elif not re.match(rf"^(?:vuong )?{dynasty} (?:dat kinh do (?:tai|o) (?:\w+ ){{1,5}}va )?"
                      + _PERIOD.pattern, _fold(first)):
        return None
    start, end = map(int, spans[0])
    return (start, end) if start < end else None


def _active_rank_decision(row, job):
    """Admit a single dated domestic decision with the issuer before the site."""
    from datetime import date
    from unicodedata import normalize as unicode_normalize
    from knowledge_claims import has_public_evidence

    entity = job["entity"]
    name = entity.get("name")
    if (job.get("hold") or job.get("active_rank_query") is not True
            or job.get("facet") != "topic:16" or row.get("topic_id") != "topic:16"
            or entity.get("is_geographic") is not True or row.get("domain") != "HERITAGE"
            or row.get("entity_id") != entity.get("entity_id") or row.get("related_entity_id")
            or not isinstance(name, str) or not name or row.get("entity") != name
            or job["history_subject"] != normalize(name)
            or any(row.get(key, name) != name for key in ("claim_subject", "heritage_subject"))
            or type(row.get("revision")) is not int or row["revision"] < 1
            or type(row.get("event_year")) is not int or not has_public_evidence(row)):
        return False
    # Match the whole canonical name, retaining diacritics and compound names.
    # A list or an embedded second sentence is not a single site.
    site = unicode_normalize("NFC", name).replace("–", "-")
    if not re.fullmatch(r"[^\W_]+(?:[ -]+[^\W_]+)*", site) or re.search(r"\b(?:và|hoặc)\b", site.casefold()):
        return False
    match = re.fullmatch(
        r"Ngày ([0-9]{2})/([0-9]{2})/([1-9][0-9]{3}), Thủ tướng Chính phủ xếp hạng "
        r"([^.,;!?\n]+) là di tích quốc gia đặc biệt theo Quyết định ([1-9][0-9]{0,5}/QĐ-TTg)\.",
        unicode_normalize("NFC", row["value"]))
    if not match or match[4].replace("–", "-").casefold() != site.casefold():
        return False
    try:
        issued = date(int(match[3]), int(match[2]), int(match[1]))
    except ValueError:
        return False
    return _dated_decision_provenance(row, issued, match[5])


def _dated_decision_provenance(row, issued, decision):
    from datetime import date
    from knowledge_claims import claim_citations
    from source_freshness import temporal_status

    if issued > date.today() or row["event_year"] != issued.year or row.get("event_date") != issued.isoformat():
        return False

    def consistent(record):
        return (not record.get("conflicts") and not record.get("conflict_count")
                and record.get("decision_date", issued.isoformat()) == issued.isoformat()
                and record.get("decision_number", decision) == decision
                and temporal_status(record) == "CURRENT_OR_UNDATED")

    if not consistent(row):
        return False
    # Validate every record for the cited revision before URL deduplication.
    # The order of conflicting copies must never select an official date.
    cited = {(item.get("url") or item.get("source_url")): item for item in claim_citations(row)}
    if any(not isinstance(url, str) or url not in cited for url in row["sources"]):
        return False
    if any(item.get("revision") != row["revision"] for item in cited.values()):
        return False
    dated = False
    for item in row["provenance"]:
        if not isinstance(item, dict):
            return False
        url = item.get("url") or item.get("source_url")
        if not isinstance(url, str) or url not in row["sources"]:
            continue
        if url not in cited or type(item.get("revision")) is not int:
            return False
        if item["revision"] < row["revision"]:
            continue
        if (not consistent(item) or item.get("status") != "VERIFIED"
                or item.get("related_entity_id") or item.get("publication_authorized", True) is not True
                or any(item.get(k) != row[k] for k in ("entity_id", "topic_id", "revision"))
                or any(item.get(k) != cited[url].get(k) for k in ("date_issued", "source"))):
            return False
        if item.get("date_issued") is not None:
            if item["date_issued"] != issued.isoformat() or item.get("source") != "Thủ tướng Chính phủ":
                return False
            dated = True
    return dated


def _passive_rank_decision(row, job):
    """A dated passive decision must be bound to the full requested site."""
    from datetime import date
    from unicodedata import normalize as unicode_normalize
    from knowledge_claims import has_public_evidence

    entity = job["entity"]
    name = entity.get("name")
    if (job.get("hold") or job.get("active_rank_query") is not True
            or job.get("facet") != "topic:16" or row.get("topic_id") != "topic:16"
            or entity.get("is_geographic") is not True or row.get("domain") != "HERITAGE"
            or row.get("entity_id") != entity.get("entity_id") or row.get("related_entity_id")
            or not isinstance(name, str) or not name or row.get("entity") != name
            or type(row.get("revision")) is not int or row["revision"] < 1
            or type(row.get("event_year")) is not int or not has_public_evidence(row)):
        return False
    match = re.fullmatch(
        r"([^.,;!?\n]+) được xếp hạng di tích quốc gia đặc biệt theo Quyết định "
        r"([1-9][0-9]{0,5}/QĐ-TTg) ngày ([0-9]{2})/([0-9]{2})/([1-9][0-9]{3})\.",
        unicode_normalize("NFC", row["value"]))
    if not match:
        return False
    site, decision = match[1], match[2]
    title = normalize(site)
    requested = job["history_subject"]
    if (requested not in (title, _fold(title)) or not re.search(r"(?<!\w)" + re.escape(normalize(name)) + r"(?!\w)", title)
            or re.search(r"\b(?:va|hoac)\b", _fold(site))
            or any(normalize(row.get(key, site)) not in (title, normalize(name))
                   for key in ("claim_subject", "heritage_subject"))):
        return False
    try:
        issued = date(int(match[5]), int(match[4]), int(match[3]))
    except ValueError:
        return False
    return _dated_decision_provenance(row, issued, decision)


def historical_assertion(row, job):
    """Check an affirmative source sentence, not a nearby bare number."""
    value = row.get("value")
    field = job["history_field"]
    # The legacy seed has already passed has_public_evidence in _typed_value.
    # Its manually approved dynasty rows predate the optional boolean.
    legacy = (field in {"period", "duration", "capital"}
              and "publication_authorized" not in row
              and row.get("verification_method") == "MANUAL_AUTHORITATIVE_SOURCE_REVIEW"
              and row.get("evidence_grade") == "AUTHORITATIVE_SOURCE_SCOPED")
    if (not isinstance(value, str) or (row.get("publication_authorized") is not True and not legacy)
            or row.get("publication_status") != "APPROVED_FOR_PUBLICATION"
            or re.search(r"[?？]", value) or re.search(
                r"\b(?:khong|chua (?:duoc|co|ghi|xep)|du kien|co the|dinh chinh|thu hoi|hoac)\b", _fold(value))):
        return False
    subject = _fold(job["history_subject"])
    if field in {"decision", "rank"}:
        if not subject:
            return False
        if "thu tuong chinh phu xep hang" in _fold(value):
            return _active_rank_decision(row, job)
        if (job.get("active_rank_query") is True and re.search(
                r"\btheo quyet dinh\b.*\bngay \d{1,2} \d{1,2} \d{4}\b", _fold(value))):
            return _passive_rank_decision(row, job)
    if job["entity"].get("entity_type") == "DYNASTY":
        # A named artefact stored under its dynasty must still agree with
        # the owner. The reverse holds for period and capital questions.
        name = _fold(job["entity"]["name"])
        owner = re.escape(re.sub(r"^(?:nha|trieu) ", "", name))
        dynasty = rf"(?:trieu|nha) {owner}"
        if subject and row.get("claim_subject"):
            object_title = re.sub(rf" (?:cua )?{dynasty}$", "", _fold(row["claim_subject"]))
            if object_title != subject:
                return False
        if not subject and not re.search(rf"^(?:vuong )?{dynasty}\b", _fold(value)):
            return False
        if field in {"period", "duration"}:
            return _reviewed_period(value, dynasty) is not None
        if field == "capital":
            return bool(re.search(job["assertion"], _fold(re.split(r"[.;!?\n]", value)[0])))
    for sentence in re.split(r"[.;!?\n]", value):
        text = _fold(sentence)
        if subject and f" {subject} " not in f" {text} ":
            continue
        if field in {"decision", "rank"}:
            if "unesco" in text or "di san the gioi" in text:
                continue
            target = re.escape(subject)
            rank = job["assertion"]
            if not re.search(rf"\b{target} (?:da )?(?:duoc )?{rank}\b", text):
                continue
            if field == "decision":
                return bool(re.search(r"\bquyet dinh (?:so )?\d+\b", text))
            match = re.search(rank + r" (?:vao )?" + _YEAR, text)
            if not match:
                match = re.search(r"\bquyet dinh (?:so )?\d+(?: \w+){0,4} " + _YEAR, text)
            return bool(match and row.get("event_year") in (None, int(match[1])))
        if subject:
            target = re.escape(subject)
            if field == "commission":
                if not re.search(rf"{job['assertion']} (?:bo )?{target}\b", text):
                    continue
            else:
                # Do not attach an adjacent object's date to a bare mention.
                linked = rf"\b{target}(?: (?:cua )?{dynasty})?(?: (?:duoc|co|da|va|la)){{0,3}} "
                if not re.search(linked + job["assertion"], text):
                    continue
        if not (match := re.search(job["assertion"], text)):
            continue
        if field in {"made", "completed", "designation"}:
            return (not re.match(r" (?:den |toi |hoac )?(?:nam )?\d{3,4}\b", text[match.end():])
                    and row.get("event_year") in (None, int(match[1])))
        return True
    return False


def elapsed_years(value, entity):
    owner = re.escape(re.sub(r"^(?:nha|trieu) ", "", _fold(entity["name"])))
    if span := _reviewed_period(value, rf"(?:trieu|nha) {owner}"):
        start, end = span
        return f"Tính theo hai mốc năm, {end} − {start} = {end - start} năm."


def inscription_fact(job, rows):
    # Compound and plain-text questions must pass the exact same WHC checks
    # as a standalone inscription question. Preserve the selected excerpt.
    from answer_recovery import select_heritage_inscription

    if not job["history_subject"]:
        return None
    recognition = {"purpose": "LOOKUP", "entities": [job["entity"]]}
    title = job["history_subject"]
    result = select_heritage_inscription(f"{title} được UNESCO ghi danh năm nào?", recognition, rows)
    if result:
        evidence, = result["knowledge_evidence"]
        return dict(slot="inscription", subject=evidence["subject"], value=evidence["fact"], event_year=None,
                    claim_ids=evidence["claim_ids"], claim_revisions=evidence["claim_revisions"],
                    source_urls=evidence["source_urls"], source=evidence["source"])
