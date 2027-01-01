"""A bounded fallback for an *exact* reviewed stable question.

Only the current publication ledger is an authority. A presentation retry is
accepted only if the unchanged answer pipeline produces the exact claim and
revision. The optional active lane may select a uniquely curated question
with unambiguous existing subject identity. No fuzzy restoration, new source,
ledger mutation, or broadening of compound/operational requests.
"""
from __future__ import annotations

import os
import re
import unicodedata
from knowledge_claims import has_public_evidence, validate_ledger_record
from knowledge_recognition import normalize
from reviewed_static_fields import museum_intro, museum_evidence
from learning_recheck import reviewed_answer, traceable
from answer_requirements import requested_details, unsupported_details
from reviewed_question_support import (additional_domain, consistent_citations, contextual_subject,
                                       reviewed_excerpt, retryable_details, scoped_record)

ENVELOPES=frozenset(("mot vi khach dat cau hoi", "khach dang tham quan thac mac",
                     "anh chi trong doan muon biet", "xin giai thich va cho biet nguon tham khao"))
STABLE_DOMAINS=frozenset(("DESTINATION","HERITAGE","HERITAGE_INSCRIPTION","HISTORY",
                          "ARCHITECTURE","CULTURE","RELIGION","GEOGRAPHY","PEOPLE","FOOD"))
# Explicit allowlist, never operational/calendar/incident/route/booking.
STABLE_INTENTS=frozenset(("HISTORY","CULTURE","HERITAGE","PEOPLE","RELIGION",
                          "ARCHITECTURE","TOURISM","DESTINATION","GEOGRAPHY","GENERAL_QA","FOOD","NATURE"))
# No broad introduction automatically rendered from a single reviewed field.
DIRECT_DOMAINS=STABLE_DOMAINS-{"FOOD","PEOPLE"}


def reviewed_question_key(query):
    if (not isinstance(query,str) or not 0<len(query)<=400 or "\n" in query or "\r" in query
            or any(unicodedata.category(c).startswith("C") for c in query)):
        return ""
    value=" ".join(unicodedata.normalize("NFC",query).casefold().split())
    return value[:-1].rstrip() if value.endswith("?") else value


def _body(query):
    if not isinstance(query,str) or len(query)>260 or "\n" in query or "\r" in query:
        return None
    prefix,sep,body=query.partition(":")
    prefix=unicodedata.normalize("NFC",prefix.strip())
    if (not sep or not body.strip() or not prefix
            or any(not (c.isalpha() or c==" ") for c in prefix)
            or normalize(prefix,fold=True) not in ENVELOPES):
        return None
    return body.strip()


def _plain_key(value):
    # Keep word order, punctuation and every token. Only strip marks used in
    # Vietnamese. This key is a retrieval hint, never an identity or evidence.
    key = unicodedata.normalize("NFD", reviewed_question_key(value))
    return key.translate(_VI_PLAIN)


_VI_PLAIN = str.maketrans("đ", "d", "\u0300\u0301\u0303\u0309\u0323\u0302\u0306\u031b")


def _match(question, rows, *, plain=False):
    key=reviewed_question_key(question)
    if not key:
        return None
    # Include competing/held records in the uniqueness check, not just
    # eligible candidates. The caller supplies the current public view.
    candidate_key = _plain_key if plain else reviewed_question_key
    matches=[r for r in rows if isinstance(r,dict) and candidate_key(r.get("question"))==key]
    if len(matches)!=1:
        return None
    row=matches[0]
    try:
        validate_ledger_record(row)
        if (row.get("manual_hold") or row.get("conflicts") or row.get("conflict_count")
                or row.get("domain") not in STABLE_DOMAINS or row.get("publication_authorized") is not True
                or row.get("publication_status")!="APPROVED_FOR_PUBLICATION"
                or type(row.get("revision")) is not int or row.get("related_entity_id")
                or not isinstance(row.get("value"),str) or not row["value"].strip()
                or not has_public_evidence(row)):
            return None
    except (TypeError,ValueError,KeyError,AttributeError):
        return None
    return row


def _same_subject(recognition, row):
    entities = recognition.get("entities", ())
    return (recognition.get("purpose") == "LOOKUP" and not recognition.get("ambiguities")
            and not recognition.get("unresolved_geographic_mentions")
            and not recognition.get("unresolved_specific") and len(entities) == 1
            and entities[0].get("recognition_status") != "PENDING_OFFICIAL_RECONCILIATION"
            and entities[0].get("entity_id") == row.get("entity_id")
            and entities[0].get("name") == row.get("entity"))


def _supported_subject(question, row, recognize):
    recognition = recognize(question)
    if museum_intro(row) and not museum_evidence(row, recognition):
        return False
    return _same_subject(recognition, row) or contextual_subject(recognition, row, recognize)


def _specific_replay(base, row):
    # Only retry a single explicit, stable attribute. A successful replay
    # must supply the fully verified answer for the exact reviewed question.
    gaps = base.get("answer_scope_gaps")
    if (base.get("scope_incomplete") or not scoped_record(row)
            or not isinstance(gaps, list) or len(gaps) != 1):
        return False
    labels = {"trình tự các phần diễn xướng": ("topic:22", r"những chặng nào$"),
              "các bộ phận của công trình": ("topic:27", r"những bộ phận nào$"),
              "tên các dòng sông được hỏi": ("topic:01", r"giữa hai (?:dòng|con) sông nào$")}
    rule = labels.get(gaps[0])
    return bool(rule and row["topic_id"] == rule[0]
                and re.search(rule[1], normalize(row["question"])))


def _retry_plain(query, base, row, answer, recognize, confirm):
    # One ordinary, research-disabled replay. Fail closed on homographs,
    # conflicting place recognition, incomplete evidence or another revision.
    from reviewed_static_fields import legacy_site_scope
    specific = _specific_replay(base, row)
    if not consistent_citations(row) or not (retryable_details(query, base) or specific):
        return None
    legacy = legacy_site_scope(query, row, recognize)
    if museum_intro(row) and not museum_evidence(row, recognize(query), recognize(row["question"])):
        return None
    if legacy and os.getenv("HDVIA_ANSWER_RECOVERY", "1") != "1":
        return None
    if not legacy and (not _supported_subject(query, row, recognize)
                       or not _supported_subject(row["question"], row, recognize)):
        return None
    result = answer(row["question"])
    if (specific or legacy) and (not isinstance(result, dict) or not traceable(result, row)):
        return None
    if eligible_base(result):
        result = _curated_exact(row["question"], result, row, recognize, confirm)
    elif reviewed_excerpt(result, row):
        result = _curated_exact(row["question"], base, row, recognize, confirm)
    if (not isinstance(result, dict) or result.get("ok") is not True
            or result.get("scope_incomplete") or result.get("answer_scope_gaps")
            or result.get("operational_evidence") or result.get("route_alternatives")
            or (result.get("cognition") or {}).get("synthesis", {}).get("conflicts")
            or not traceable(result, row)
            or (base.get("answer_scope_gaps")
                and unsupported_details(requested_details(query), result["knowledge_evidence"]))):
        return None
    if legacy and (len(result["knowledge_evidence"]) != 1
                   or not confirm(row["entity_id"], row["topic_id"], result["knowledge_evidence"][0])):
        return None
    return {**result, "query": query, "adaptive_route": {
        "strategy": "REVIEWED_UNACCENTED_RETRY", "previous_status": "UNKNOWN",
        "jobs": 1, "additional_plans": 1, "new_identity_created": False}}


def eligible_base(base):
    return (isinstance(base,dict) and base.get("ok") is True and base.get("data_status")=="UNKNOWN"
            and base.get("intent") in STABLE_INTENTS and not base.get("knowledge_evidence")
            and not base.get("operational_evidence") and not base.get("route_alternatives")
            and not (base.get("cognition") or {}).get("synthesis",{}).get("conflicts"))


_POLITE = re.compile(
    r"(?:(?:bạn )?(?:cho (?:tôi|mình|em|anh|chị) hỏi|xin hỏi)|"
    r"(?:ban )?(?:cho (?:toi|minh|em|anh|chi) hoi|xin hoi))(?: *[:,] *| +)(.+)", re.I)


def _polite_body(query):
    if not reviewed_question_key(query) or len(query) > 260:
        return None
    match = _POLITE.fullmatch(unicodedata.normalize("NFC", query.strip()))
    if match and len(match[1].split()) >= 4:
        return match[1].strip()
    return None


def _field_candidate(base):
    """Check the native single-field rendering before loading the ledger."""
    if (not isinstance(base, dict) or base.get("ok") is not True
            or base.get("data_status") != "VERIFIED" or base.get("intent") not in STABLE_INTENTS
            or base.get("scope_incomplete") or base.get("answer_scope_gaps")
            or base.get("operational_evidence") or base.get("route_alternatives")
            or base.get("reviewed_presentation") or base.get("adaptive_route")):
        return False
    cog = base.get("cognition")
    if (not isinstance(cog, dict) or cog.get("action") != "LOOKUP" or cog.get("complete") is not True
            or cog.get("scope_mode") != "EXACT_DETAIL" or cog.get("excluded_topics")
            or cog.get("time_scope_unresolved") or cog.get("causal_scope_unresolved")
            or cog.get("total") != 1 or cog.get("fulfilled") != 1):
        return False
    synthesis = cog.get("synthesis")
    editorial = base.get("response_editorial_contract", {})
    if (not isinstance(synthesis, dict) or synthesis.get("layout") != "SUBJECT"
            or synthesis.get("facts") != 1 or synthesis.get("conflicts") != 0
            or not isinstance(editorial, dict) or editorial.get("flags")):
        return False
    coverage, evidence = cog.get("coverage"), base.get("knowledge_evidence")
    if any(not isinstance(seq, list) or len(seq) != 1 or not isinstance(seq[0], dict)
           for seq in (coverage, evidence)):
        return False
    part, item = coverage[0], evidence[0]
    if (not part.get("entity_id") or not isinstance(part.get("subject"), str) or not part["subject"]
            or part.get("status") != "AVAILABLE" or part.get("fact_count") != 1
            or part.get("conflict_count") != 0 or part.get("unconfirmed_fact_count") != 0
            or part.get("reviewed_scope_incomplete") or item.get("status") != "VERIFIED"
            or part.get("entity_id") != item.get("entity_id") or part.get("subject") != item.get("subject")
            or part.get("topic_id") != item.get("claim_key") or cog.get("topics") != [part.get("topic_id")]):
        return False
    from reviewed_field_decomposition import parse_field
    field = parse_field(base.get("query"))
    return bool(field and field["intent"] == base["intent"] and field["facet"] == part["topic_id"]
                and field["label"] == part.get("label") and isinstance(item.get("fact"), str)
                and base.get("answer") == f'{part["subject"]}:\n• {part["label"]}: {item["fact"]}')


def _paired_presentation(query, base, rows, recognize, confirm):
    """Keep the selected field as evidence, align prose with the reviewed FAQ."""
    if (query != base.get("query") or not isinstance(rows, (tuple, list)) or not 0 < len(rows) <= 1024
            or not all(isinstance(r, dict) for r in rows)):
        return None
    from reviewed_field_decomposition import paired_field_text
    from site_event_detail import site_detail_plan, site_field_projection
    row = _match(query, rows)
    if (not row or not reviewed_excerpt(base, row)
            or _match(_plain_key(query), rows, plain=True) is not row):
        return None
    plan = site_detail_plan(query, recognize(query))
    if not plan or len(plan["jobs"]) != 1:
        return None
    job, = plan["jobs"]
    if job["site_detail"]["kind"] != "FIELD_BUNDLE":
        return None
    lead = site_field_projection(row, job)
    fact = base["knowledge_evidence"][0]
    if (not lead or fact["subject"] != row["entity"]
            or fact["fact"] != lead + f' (phạm vi: {row["scope"]}).'):
        return None
    context = paired_field_text(row, job["site_detail"]["parts"], rows)
    if not context:
        return None
    # Same scope, identity and revision recheck as the unaccented FAQ path.
    # Preserve the native projection, explanation, source list and status.
    full = _curated_exact(query, base, row, recognize, confirm)
    if not full or full["knowledge_evidence"][0]["source_urls"] != fact["source_urls"]:
        return None
    return {**base, "answer": full["answer"],
            "reviewed_presentation": {"mode": "SAME_REVISION_FIELD_PAIR",
                                     "scope": row["scope"], "context": context,
                                     "source_urls": fact["source_urls"],
                                     "claim_revisions": fact["claim_revisions"]}}


def can_review(base, *, active):
    if eligible_base(base):
        return True
    if not active or os.getenv("HDVIA_ANSWER_RECOVERY", "1") != "1":
        return False
    from reviewed_static_fields import eligible_misroute
    return eligible_misroute(base) or _field_candidate(base)


def _mixed_question(query, base, rows):
    """Locate a scoped question with some whole syllables typed plain.

    Fold for lookup only. Retain every supplied mark, every separator and
    the original word order. Even a held homograph prevents recovery.
    """
    if (not eligible_base(base) or base.get("scope_incomplete") or base.get("answer_scope_gaps")
            or not isinstance(rows, (list, tuple)) or not 0 < len(rows) <= 1024
            or not isinstance(query, str) or len(query) > 260):
        return None
    key = reviewed_question_key(query)
    folded = _plain_key(query)
    # Valid Vietnamese combining sequences have already composed under NFC.
    # Reject stray marks that tokenization could otherwise silently discard.
    if (key == folded or len(key.split()) < 4
            or any(unicodedata.category(c).startswith("M") for c in key)
            or unicodedata.normalize("NFC", query).lower()
            != unicodedata.normalize("NFC", query).casefold()
            or not re.fullmatch(r"""[a-z0-9 ,.'/()“”"–-]+""", folded)):
        return None
    row = _match(folded, rows, plain=True)
    if not row or not scoped_record(row) or row["domain"] not in DIRECT_DOMAINS:
        return None
    canonical = reviewed_question_key(row["question"])
    requested, original = (re.findall(r"[^\W_]+", s) for s in (key, canonical))
    if (key == canonical or len(requested) != len(original)
            or any(word != source and word != _plain_key(source)
                   for word, source in zip(requested, original))):
        return None

    return row


_INTRO_PHRASES = ("một vị khách đặt câu hỏi", "khách đang tham quan thắc mắc",
                  "anh chị trong đoàn muốn biết")
_NEUTRAL_INTROS = frozenset(_INTRO_PHRASES).union(map(_plain_key, _INTRO_PHRASES))


def _mixed_replay(query, row, answer, recognize, confirm, *, body=None,
                  strategy="REVIEWED_MIXED_SPELLING_RETRY"):
    """Keep the native answer and evidence. No retry on failure or selection of a second row."""
    def roles(rec):
        return [(x.get("entity_id"), x.get("name"), x.get("admin_code")) for x in rec.get("entities", ())]
    typed, stored = recognize(query), recognize(row["question"])
    if not typed.get("entities") or roles(typed) != roles(stored):
        return None
    checks = [typed]
    if body is not None:
        inner = recognize(body)
        if roles(inner) != roles(typed):
            return None
        checks.append(inner)
    if museum_intro(row) and not all(museum_evidence(row, rec, stored) for rec in checks):
        return None
    for rec in (*checks, stored):
        if not (_same_subject(rec, row) or contextual_subject(rec, row, recognize)):
            return None
    result = answer(row["question"])
    # The supplied answer callback is the native request handler, before
    # ordinary exact FAQ recovery. Apply that same check to an empty result
    # only. A partial, conflicted or different answer is never replaced.
    direct = eligible_base(result)
    if direct:
        result = _curated_exact(row["question"], result, row, recognize, confirm)
    if (not isinstance(result, dict) or result.get("ok") is not True
            or result.get("scope_incomplete") or result.get("answer_scope_gaps")
            or result.get("operational_evidence") or result.get("route_alternatives")
            or (result.get("cognition") or {}).get("synthesis", {}).get("conflicts")
            or not traceable(result, row) or len(result["knowledge_evidence"]) != 1
            or unsupported_details(requested_details(query), result["knowledge_evidence"])):
        return None
    fact = result["knowledge_evidence"][0]
    if (fact.get("claim_ids") != [row["knowledge_id"]]
            or fact.get("claim_revisions") != [{"knowledge_id":row["knowledge_id"],"revision":row["revision"]}]
            or (not direct and not confirm(row["entity_id"], row["topic_id"], fact))):
        return None
    return {**result, "query": query, "adaptive_route": {
        "strategy": strategy, "previous_status": "UNKNOWN",
        "jobs": 1, "additional_plans": 1, "new_identity_created": False}}


_FINAL_INTERROGATIVES = frozenset(("gì", "nào", "đâu", "ai", "sao", "nhiêu"))
_POLITE_END = re.compile(r" +(?:vậy +ạ|ạ|nhỉ|vay +a) *\??$", re.I)


def _suffix_match(query, lookup, base, rows):
    """One terminal particle following a reviewed interrogative, never a name."""
    if (not isinstance(query, str) or len(query) > 260 or not reviewed_question_key(query)
            or re.search("[ıİſ]", query)
            or base.get("scope_incomplete") or base.get("answer_scope_gaps")
            or not isinstance(rows, (tuple, list)) or not 0 < len(rows) <= 1024):
        return None
    text = unicodedata.normalize("NFC", lookup.strip())
    suffix = _POLITE_END.search(text)
    if not suffix or text.isascii() != suffix[0].isascii():
        return None
    stem = text[:suffix.start()].strip()
    if len(stem.split()) < 4 or any(c in stem for c in "?!:;"):
        return None
    # Even a held competing reading of either the full request or the
    # stem precludes interpreting the final words as a politeness marker.
    key = _plain_key(stem)
    row = _match(key, rows, plain=True)
    if not row or not scoped_record(row) or row["domain"] not in DIRECT_DOMAINS:
        return None
    canonical = reviewed_question_key(row["question"])
    if canonical.split()[-1] not in _FINAL_INTERROGATIVES:
        return None
    # A keyboard may supply just the final particle with accents. Test the
    # spelling of the actual question, not the combination with that particle.
    # Its plain key still has to select a unique record across the whole view.
    if not stem.isascii() and reviewed_question_key(stem) != canonical:
        # The particle may follow a partly plain question. Require the same
        # strict spelling gate as a bare mixed query, including punctuation,
        # stray marks, and whole-word substitutions only. Never infer a name.
        if _mixed_question(stem, base, rows) is not row:
            return None
    full = {_plain_key(query), _plain_key(lookup)}
    if any(_plain_key(r.get("question")) in full for r in rows if isinstance(r, dict)):
        return None
    return stem, row


def _variant_row(query, lookup, rows):
    """Find a single whole-question rewrite. Never change a name or a number."""
    from reviewed_paraphrase import _frame
    key = reviewed_question_key(lookup)
    if (not reviewed_question_key(query) or len(query) > 260 or len(key.split()) < 4
            or re.search(r"[ıİſ]", query) or re.search(r"[?!:;]", key) or not isinstance(rows, (tuple, list))
            or not 0 < len(rows) <= 1024 or not all(isinstance(r, dict) for r in rows)):
        return None
    # Only after a closed interrogative ending. Never trim a place name.
    key = re.sub(r"\b(nổi bật|gì|nào|sao|đâu|ai|nhiêu) (?:vậy ạ|ạ|nhỉ|vậy)$", r"\1", key)
    frame = _frame(key) if re.search(r"\b(?:unesco|nổi bật)\b", key) else None
    if frame and frame[0] not in {"inscription", "highlight"}:
        frame = None
    locative = " tại " in key or " ở " in key
    if not locative and not frame:
        return None
    matches = []
    target = key.split()
    full = reviewed_question_key(query)
    for row in rows:
        original = row.get("question")
        canonical = reviewed_question_key(original)
        if not canonical:
            continue
        if canonical == full or canonical == key:
            return None
        if frame and _frame(original) == frame:
            matches.append(row)
        elif locative:
            # Change exactly one free preposition before a proper noun in
            # the stored wording. In particular, "tại sao" is never a place.
            words = canonical.split()
            if len(words) != len(target):
                continue
            changed = [i for i, pair in enumerate(zip(words, target)) if pair[0] != pair[1]]
            if len(changed) == 1:
                i = changed[0]
                if (0 < i < len(words)-1 and {words[i], target[i]} == {"ở", "tại"}
                        and words[i+1] != "sao" and original.split()[i+1][0].isupper()):
                    matches.append(row)
    if len(matches) != 1:
        return None
    row = matches[0]
    spelling = _plain_key(row["question"])
    if (not consistent_citations(row) or row.get("manual_hold")
            or any(_plain_key(other.get("question")) == spelling for other in rows if other is not row)):
        return None
    # Tourism uses a separate, bound whole-question approval contract.
    if row.get("domain") == "TOURISM":
        from curated_question_scope import valid_contract
        return row if valid_contract(row) and not row.get("conflicts") and not row.get("conflict_count") else None
    return _match(row["question"], rows)


def _variant_replay(query, base, row, rows, answer, recognize, confirm):
    """Re-run only the original wording. Its native evidence must answer every requested detail."""
    from reviewed_static_fields import eligible_misroute, resolve_static
    from curated_question_scope import select
    from reviewed_question_support import _LIVE
    canonical = row["question"]
    if (base.get("scope_incomplete") or _LIVE.search(_plain_key(query))
            or (base.get("answer_scope_gaps") and not base.get("query_contract"))
            or not (eligible_base(base) or (base.get("intent") == "RELATIONSHIPS"
                     and base.get("data_status") == "UNKNOWN" and eligible_misroute(base)))):
        return None

    def roles(rec):
        if (rec.get("purpose") != "LOOKUP" or rec.get("ambiguities")
                or rec.get("unresolved_geographic_mentions")
                or any(not e.get("entity_id") or not e.get("name")
                       or e.get("recognition_status") == "PENDING_OFFICIAL_RECONCILIATION"
                       for e in rec.get("entities", ()))):
            return None
        return [(e["entity_id"], e["name"], e.get("admin_code")) for e in rec.get("entities", ())]

    typed, stored = recognize(query), recognize(canonical)
    identity = roles(typed)
    reference = roles(stored)
    if (identity is None or reference is None
            or typed.get("unresolved_specific") != stored.get("unresolved_specific")):
        return None
    if identity != reference:
        # A site alias can include its locality with one preposition but
        # resolve into two spans with the other. Require both names in the
        # approved statement and an explicit, unchanged location qualifier.
        if not (len(identity) == 2 and identity[:1] == reference
                and identity[0][:2] == (row["entity_id"], row["entity"])
                and all(e.get("is_geographic") for e in typed["entities"])
                and identity[1][2] and scoped_record(row)):
            return None
        place = r"\b(?:ở|tại) " + re.escape(identity[1][1].casefold()) + r"\b"
        if not (all(re.search(place, reviewed_question_key(s)) for s in (canonical, query, row["value"]))
                and row["entity"].casefold() in row["value"].casefold()):
            return None
    if not any(pair[:2] == (row["entity_id"], row["entity"]) for pair in identity):
        if not all(contextual_subject(rec, row, recognize) for rec in (typed, stored)):
            return None
    result = answer(canonical)
    if not isinstance(result, dict) or result.get("ok") is not True:
        return None
    # Only ordinary exact-question policies may supply a missing canonical
    # answer. Never construct an answer from an unscoped legacy row.
    confirmed = False
    if result.get("data_status") == "UNKNOWN" and not base.get("answer_scope_gaps"):
        if result.get("intent") == "RELATIONSHIPS" and scoped_record(row):
            result = resolve_static(result, row, confirm)
            confirmed = True
        elif eligible_base(result):
            result = (select(canonical, result, rows, confirm)
                      or _curated_exact(canonical, result, row, recognize, confirm))
            confirmed = True
    if (not traceable(result, row) or result.get("scope_incomplete")
            or result.get("answer_scope_gaps") or result.get("operational_evidence")
            or result.get("route_alternatives") or len(result["knowledge_evidence"]) != 1
            or (result.get("cognition") or {}).get("synthesis", {}).get("conflicts")
            or unsupported_details(requested_details(query), result["knowledge_evidence"], question=query)
            or unsupported_details(requested_details(canonical), result["knowledge_evidence"], question=canonical)):
        return None
    evidence = result["knowledge_evidence"][0]
    if (evidence.get("claim_ids") != [row["knowledge_id"]]
            or evidence.get("claim_revisions") != [{"knowledge_id":row["knowledge_id"], "revision":row["revision"]}]
            or not (confirmed or confirm(row["entity_id"], row["topic_id"], evidence))):
        return None
    return {**result, "query": query, "adaptive_route": {
        "strategy": "REVIEWED_WORDING_RETRY", "previous_status": "UNKNOWN",
        "jobs": 1, "additional_plans": 1, "new_identity_created": False}}


def retry_scoped_variant(query, base, engine):
    """The web adapter can return a scoped miss before normal FAQ recovery."""
    if (not can_review(base, active=True) or os.getenv("HDVIA_AUTOMATION_STOP") != "0"
            or os.getenv("HDVIA_ANSWER_RECOVERY", "1") != "1"
            or os.getenv("HDVIA_PUBLISHED_COGNITION", "1") != "1"
            or not reviewed_question_key(query)):
        return None
    from knowledge_layer import load_typed_claims, shared_knowledge_authority
    from knowledge_sync_engine import confirm_cognition_selection
    if not shared_knowledge_authority():
        return None
    rows = load_typed_claims()
    from curated_question_scope import select
    if curated := select(query, base, rows, confirm_cognition_selection):
        return curated
    if _match(query, rows):
        # A canonical FAQ may itself have reached this shortcut. Use
        # precisely the same recovery policy as the normal engine.
        return recover(query, base, rows, lambda text: engine._answer_request(text, allow_inline_research=False),
                       recognize=engine.recognition, active=True, confirm=confirm_cognition_selection)
    row = _variant_row(query, _polite_body(query) or query, rows)
    if row:
        return _variant_replay(query, base, row, rows,
            lambda text: engine._answer_request(text, allow_inline_research=False),
            engine.recognition, confirm_cognition_selection)
    return None


def _rephrase(query, base, rows, answer, recognize, confirm):
    """Only unambiguous whole-question equivalents may enter a single native replay."""
    from reviewed_paraphrase import _frame
    if (not eligible_base(base) or base.get("answer_scope_gaps") or base.get("scope_incomplete")
            or not isinstance(rows, (list, tuple)) or len(rows) > 1024 or not (frame := _frame(query))):
        return None
    matches = [r for r in rows if isinstance(r, dict) and _frame(r.get("question")) == frame]
    if len(matches) != 1:
        return None
    row = _match(matches[0]["question"], rows)
    if (not row or row["question"] == query or not scoped_record(row)
            or row.get("domain") not in DIRECT_DOMAINS
            or not _supported_subject(query, row, recognize)
            or not _supported_subject(row["question"], row, recognize)):
        return None
    result = answer(row["question"])
    if (not isinstance(result, dict) or result.get("ok") is not True or result.get("scope_incomplete")
            or result.get("answer_scope_gaps") or result.get("operational_evidence")
            or result.get("route_alternatives") or (result.get("cognition") or {}).get("synthesis", {}).get("conflicts")
            or not traceable(result, row) or unsupported_details(requested_details(query), result["knowledge_evidence"])
            or len(result["knowledge_evidence"]) != 1
            or not confirm(row["entity_id"], row["topic_id"], result["knowledge_evidence"][0])):
        return None
    return {**result, "query": query, "adaptive_route": {
        "strategy": "REVIEWED_EQUIVALENT_QUESTION", "previous_status": "UNKNOWN",
        "jobs": 1, "additional_plans": 1, "new_identity_created": False}}


def recover(query,base,rows,answer,*,recognize,active,confirm):
    if not can_review(base, active=active) or (not active and base.get("intent") == "NATURE"):
        return None
    if base.get('data_status') == 'VERIFIED':
        return _paired_presentation(query, base, rows, recognize, confirm)
    polite = _polite_body(query) if active else None
    body = polite or _body(query)
    lookup = body or query
    plain = (active and isinstance(lookup, str) and len(lookup) <= 260
             and len(lookup.split()) >= 4
             and re.fullmatch(r"""[a-zA-Z0-9 ,.'/()“”"–-]+[?]?""", lookup.strip()) is not None)
    row = _match(lookup, rows, plain=plain)
    if active and os.getenv("HDVIA_ANSWER_RECOVERY", "1") == "1":
        if (row is not None and body is None and scoped_record(row)
                and (not eligible_base(base) or base.get("answer_scope_gaps")
                     or (plain and row["domain"] in {"HERITAGE", "HISTORY"}))):
            from reviewed_static_fields import static_relation, resolve_static
            if (static_relation(row) is not None and _supported_subject(lookup, row, recognize)
                    and (not plain or _supported_subject(row["question"], row, recognize))):
                selected = resolve_static(base, row, confirm)
                if selected is not None:
                    return selected
        if row is None and (body is None or polite):
            variant = _variant_row(query, lookup, rows)
            if variant:
                return _variant_replay(query, base, variant, rows, answer, recognize, confirm)
        if not eligible_base(base):
            return None
        if row is None and (body is None or polite):
            selected = _suffix_match(query, lookup, base, rows)
            if selected:
                stem, original = selected
                return _mixed_replay(query, original, answer, recognize, confirm, body=stem,
                                     strategy="REVIEWED_POLITE_SUFFIX")
        if row is None and body is not None:
            # One presentation prefix only. A request for additional sources
            # is not a neutral prefix. Do not discard it or a changed mark.
            # Ignore-case matching also accepts Unicode lookalikes of i/s.
            if not reviewed_question_key(query) or re.search("[ıİſ]", query):
                return None
            if not polite and reviewed_question_key(query.partition(":")[0]) not in _NEUTRAL_INTROS:
                return None
            mixed = _mixed_question(body, base, rows)
            if mixed:
                full = _plain_key(query)
                if any(_plain_key(r.get("question")) == full for r in rows if isinstance(r, dict)):
                    return None
                return _mixed_replay(query, mixed, answer, recognize, confirm, body=body)
            return None
        if row is None and body is None:
            from reviewed_suggestions import suggest
            key = reviewed_question_key(query)
            if not any(reviewed_question_key(r.get("question")) == key
                       for r in rows if isinstance(r, dict)):
                mixed = _mixed_question(query, base, rows)
                if mixed:
                    return _mixed_replay(query, mixed, answer, recognize, confirm)
                equivalent = _rephrase(query, base, rows, answer, recognize, confirm)
                if equivalent:
                    return equivalent
            return suggest(query, base, rows, recognize, STABLE_DOMAINS)
    if row is None or (polite and (not scoped_record(row) or base.get("answer_scope_gaps")
                                   or base.get("scope_incomplete"))):
        return None
    if plain and reviewed_question_key(lookup) != reviewed_question_key(row["question"]):
        retried = _retry_plain(lookup, base, row, answer, recognize, confirm)
        return {**retried, "query": query} if retried else None
    if body is not None:
        result=answer(body)
        # Never pass a merely definitive but different answer through.
        if (isinstance(result,dict) and result.get("ok") is True and traceable(result,row)
                and not result.get("scope_incomplete") and not result.get("answer_scope_gaps")
                and not result.get("operational_evidence") and not result.get("route_alternatives")
                and not (result.get("cognition") or {}).get("synthesis",{}).get("conflicts")):
            return {**result,"adaptive_route":{"strategy":"REVIEWED_EXACT_QUESTION_RETRY",
                                               "previous_status":"UNKNOWN","jobs":1,
                                               "additional_plans":1,"new_identity_created":False}}
        if not (eligible_base(result) or (active and reviewed_excerpt(result, row))):
            return None
        if result.get("scope_incomplete") or result.get("answer_scope_gaps"):
            return None
    return _curated_exact(lookup, base, row, recognize, confirm) if active else None


def _curated_exact(question, base, row, recognize, confirm):
    if (not scoped_record(row) or base.get("scope_incomplete") or base.get("answer_scope_gaps")
            or (row["domain"] not in DIRECT_DOMAINS
                and (not additional_domain(row) or not _same_subject(recognize(row["value"]), row)))
            or not _supported_subject(question, row, recognize)):
        return None
    result=reviewed_answer(row)
    if not result or not traceable(result,row):
        return None
    evidence=result["knowledge_evidence"][0]
    if not confirm(row["entity_id"],row["topic_id"],evidence):
        return None
    merged={**base,**result,"scope_incomplete":False,"answer_scope_gaps":[],
            "knowledge_enrichment":None,"self_healing":None,
            "adaptive_route":{"strategy":"REVIEWED_EXACT_QUESTION","previous_status":"UNKNOWN",
                              "jobs":1,"additional_plans":1,"new_identity_created":False},
            "scope_resolution":{"state":"APPROVED_EXACT_REVIEWED_QUESTION_ONLY","new_identity_created":False}}
    merged.pop("cognition",None)
    return merged


def route_reviewed_inscription(query, load_rows, route):
    """Normalize only a unique, approved inscription question before public routing.

    The original web adapter may classify presentation wording before the
    native engine sees a standalone question. The ordinary bare-question
    route must itself return the same current evidence; never manufacture it.
    No context, credentials or publication changes are accepted here.
    """
    body = _body(query)
    if body is None:
        return None
    row = _match(body, load_rows())
    if row is None or row["domain"] != "HERITAGE_INSCRIPTION":
        return None
    result, error = route(body)
    if error or not isinstance(result, dict) or not traceable(result, row):
        return None
    return ({**result, "query": query, "adaptive_route": {
        "strategy": "REVIEWED_INSCRIPTION_WEB_ENVELOPE",
        "previous_status": "UNTESTED", "jobs": 1, "additional_plans": 0,
        "new_identity_created": False}}, None)


def reviewed_greeting(query, load_rows, engine):
    """Try one exact, complete FAQ before a courtesy prefix can create a trip."""
    from reviewed_question_support import _LIVE
    body = _polite_body(query)
    if (not body or re.search("[ıİſ]", query) or _LIVE.search(_plain_key(body))
            or os.getenv("HDVIA_AUTOMATION_STOP") != "0" or os.getenv("HDVIA_ANSWER_RECOVERY", "1") != "1"):
        return None
    rows = load_rows()
    row = _match(body, rows)
    if not row or not consistent_citations(row):
        return None
    full, bare = _plain_key(query), _plain_key(body)
    if any(_plain_key(r.get("question")) in (full, bare)
           for r in rows if isinstance(r, dict) and r is not row):
        return None
    # Only the presentation prefix is removed. Never compose answers, promote
    # a partial match or start a live provider when trying a bare wording.
    result = engine.answer(body, allow_inline_research=False)
    if (not traceable(result, row) or result.get("intent") not in STABLE_INTENTS
            or result.get("answer_scope_gaps") or result.get("scope_incomplete")
            or result.get("operational_evidence") or result.get("route_alternatives")
            or result.get("days") or result.get("official_alerts")
            or (result.get("cognition") or {}).get("synthesis", {}).get("conflicts")
            or len(result["knowledge_evidence"]) != 1
            or result["knowledge_evidence"][0].get("claim_ids") != [row["knowledge_id"]]
            or unsupported_details(requested_details(body), result["knowledge_evidence"], question=body)):
        return None
    return {**result, "query": query}
