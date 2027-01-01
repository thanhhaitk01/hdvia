"""Offline index of held Library pointers for the existing overview review lane.

Run python -m qa.overview_source_review SNAPSHOT SHA PACK... --output PRIVATE_FILE
from a clean checkout. Supply the actual private files, never paths from a pack.
Detached checks stay in separate_reviews. Resolve each pointer through its
section, index, field and source_index (zero based). Check the digest before opening
a pointer. A document count is not an independence or approval decision.
"""
import argparse
from collections import Counter
from datetime import date
from hashlib import sha256
import json
from pathlib import Path
import re
import unicodedata

from on_demand_guide_research import _canonical
from qa.adaptive_training import digest
from qa.overview_gap_inventory import _development, inventory, save_private
from source_independence_engine import _document_key

_HOLD = dict(review_only=True, publication_policy="REVIEW_REQUIRED", status="HOLD_REVIEW",
             publication_authorized=False, source_read_authorized=False,
             curator_approved_for_publication=False, execution_authorized=False,
             release_authorized=False)
_PACK = "HDVIA-95-research-handoff-v1"
_EXTRA = "HDVIA-95-supplement-handoff-v1"


def _require(condition):
    if not condition:
        raise ValueError("Expected held source pointers for the current development scope")


def _unique(pairs):
    obj = dict(pairs)
    _require(len(obj) == len(pairs))
    return obj


def _held(row, *, optional=False):
    _require(isinstance(row, dict))
    _require(type(row.get("score_credit", 0)) is int and row.get("score_credit", 0) == 0)
    _require(type(row.get("requires_reopen", False)) is bool)
    for field, expected in _HOLD.items():
        if optional and field not in row:
            continue
        actual = row.get(field)
        _require(type(actual) is type(expected) and actual == expected)
    for field in ("import_authorized", "claim_verified", "approved", "verified",
                  "published", "publication_approved", "automatic_collection"):
        _require(row.get(field, False) is False)


def _key(row):
    key = row.get("entity_id"), row.get("topic_id")
    _require(all(isinstance(part, str) and part for part in key))
    return key


def _hash(text):
    return sha256(text.encode("utf-8")).hexdigest()


def draft_key(row):
    """Match the existing handoff key. It is not a signature or a scope check."""
    def fold(text):
        _require(isinstance(text, str) and text.strip())
        text = unicodedata.normalize("NFKD", text.lower().replace("đ", "d"))
        return " ".join(re.findall("[a-z0-9]+", text.encode("ascii", "ignore").decode()))
    return _hash("|".join((*_key(row), fold(row.get("question")), fold(row.get("value")))))


def _same_scope(subject, draft, *, recheck=False):
    _require(isinstance(subject, dict))
    fields = ("entity_id", "entity", "domain", "topic_id", "draft_sha256", "required_claim_scopes")
    if not recheck:
        fields += ("scope",)
    for key in fields:
        _require(key not in subject or key in draft and subject[key] == draft[key])
    _require(not any(subject.get(k) for k in ("related_entity_id", "national_scope_id", "claim_slot")))


def _document_digest(ref):
    # Retain item selectors but never return raw URLs.
    identity = _document_key(ref.get("url"))
    _require(identity is not None)
    return _hash(json.dumps(identity, separators=(",", ":")))


def _pointer(pack, section, index, position, ref, draft):
    _same_scope(ref, draft)
    _held(ref, optional=True)
    _require(all(isinstance(ref.get(k), str) and ref[k].strip()
                 for k in ("source", "locator", "summary", "accessed_at")))
    relation = ref.get("relation", "UNSPECIFIED")
    _require(relation in ("UNSPECIFIED", "REVIEW_LEAD_ONLY", "CONTRARY"))
    day = date.fromisoformat(ref["accessed_at"])
    _require(day.isoformat() == ref["accessed_at"] and day <= date.today())
    return dict(pack_sha256=pack, section=section, index=index, source_index=position,
                contrary=relation == "CONTRARY",
                document_sha256=_document_digest(ref),
                excerpt_only=ref.get("read_scope") in ("INDEXED_EXCERPT_ONLY", "INDEX_SNIPPET_ONLY"))


def _sources(pack, section, index, row, draft):
    refs = row.get("provenance")
    _require(isinstance(refs, list) and refs)
    return [_pointer(pack, section, index, i, ref, draft) for i, ref in enumerate(refs)]


def _review_domain(key, slot):
    # A city overview can require scope review without a collection job.
    # Never treat a missing domain on both sides as a match.
    domain = "DESTINATION" if key[1] == "overview" else slot.get("domain")
    _require(isinstance(domain, str) and domain.strip())
    return domain


def _draft(row, key, slot, name):
    _held(row)
    _require(row.get("draft_sha256") == draft_key(row)
             and row.get("entity") == name and not row.get("related_entity_id")
             and not row.get("national_scope_id") and not row.get("claim_slot")
             and isinstance(row.get("scope"), str) and row["scope"].strip()
             and row.get("required_claim_scopes") == slot["required_claim_scopes"])
    _require(row.get("domain") == _review_domain(key, slot))
    _require(slot["action"] in ("RESEARCH_MISSING", "REVIEW_SCOPE"))
    # Recreate the public job identity from the native gap, never the draft.
    # Existing records (including domain mismatches) must go back to review.
    if slot["action"] == "RESEARCH_MISSING":
        canonical = _canonical([slot])
        _require(len(canonical) == 1 and canonical[0]["entity"] == name)
        return _hash(canonical[0]["job_question"])
    return None


def _load(packs, snapshot):
    result = {}
    for raw in packs:
        _require(isinstance(raw, bytes))
        key = sha256(raw).hexdigest()
        if key in result:
            continue
        pack = json.loads(raw, object_pairs_hook=_unique)
        _held(pack)
        _require(pack.get("private") is True)
        if pack.get("schema") == _PACK:
            _require(pack.get("development_snapshot") == snapshot and not pack.get("source_supplement"))
        else:
            _require(pack.get("schema") == _EXTRA and not pack.get("proposals")
                     and not pack.get("existing_source_recheck"))
        for field in ("proposals", "source_supplement", "existing_source_recheck"):
            _require(isinstance(pack.get(field, []), list))
        result[key] = pack
    return result


def _separate_review(file_id, index, row, ledger, slots):
    """Preserve references for review without turning them into draft sources.

    A conflicting group does not select a winner. Candidate observations and
    unpinned older conflicts remain separate from current ledger revisions.
    """
    key = _key(row)
    _require(isinstance(row.get("scope"), str) and row["scope"].strip()
             and not any(row.get(k) for k in ("related_entity_id", "national_scope_id", "claim_slot"))
             and row.get("required_claim_scopes", [dict(entity_id=key[0], topic_id=key[1])])
             == [dict(entity_id=key[0], topic_id=key[1])])
    _require(("action" in row) != ("review_route" in row))
    route = row.get("action", row.get("review_route"))
    revisions = []

    def current(claim_id):
        _require(isinstance(claim_id, str) and claim_id in ledger)
        claim = ledger[claim_id]
        _require(_key(claim) == key and not claim.get("related_entity_id")
                 and all(k not in row or row[k] == claim.get(k) for k in ("entity", "domain")))
        return claim

    if route == "RECHECK_EXISTING_ONLY":
        _require(not any(k in row for k in ("candidate_id", "claim_refs", "revision_review")))
        claim = current(row.get("existing_id"))
        _require(type(row.get("revision")) is int and row["revision"] == claim["revision"])
        # Older packs carry only the revision. Never discard a supplied content pin.
        current_digest = digest(claim)
        _require("row_digest" not in row or row["row_digest"] == current_digest)
        revisions = [current_digest]
        binding = "CURRENT_REVISION"
    elif route == "REVIEW_CONFLICT":
        _require(key in slots and slots[key][1]["action"] == "REVIEW_CONFLICT"
                 and not any(k in row for k in ("candidate_id", "existing_id", "revision")))
        ids = row.get("claim_refs")
        _require(isinstance(ids, list) and len(ids) >= 2 and all(isinstance(k, str) for k in ids)
                 and len(set(ids)) == len(ids))
        claims = {k: current(k) for k in ids}
        binding = "CONFLICT_NEEDS_PINS"
        if "revision_review" in row:
            pins = row["revision_review"]
            _require(isinstance(pins, list) and len(pins) == len(claims))
            for pin in pins:
                _held(pin)
                _same_scope(pin, row)
                ref = pin.get("claim_ref")
                _require(isinstance(ref, str) and ref in claims)
                claim = claims.pop(ref)
                _require(type(pin.get("revision")) is int and pin["revision"] == claim["revision"]
                         and pin.get("row_digest") == digest(claim))
                revisions.append(pin["row_digest"])
            binding = "CONFLICT_PINNED"
    else:
        _require(route == "RECHECK_STAGED_CANDIDATE" and key in slots
                 and not any(k in row for k in ("existing_id", "revision", "claim_refs", "revision_review"))
                 and row.get("candidate_status") == "CANDIDATE"
                 and isinstance(row.get("candidate_id"), str) and row["candidate_id"].isdigit()
                 and isinstance(row.get("candidate_value_sha256"), str)
                 and re.fullmatch(r"[0-9a-f]{64}", row["candidate_value_sha256"])
                 and row.get("entity") == slots[key][0]
                 and slots[key][1]["action"] in ("RESEARCH_MISSING", "REVIEW_SCOPE")
                 and row.get("domain") == _review_domain(key, slots[key][1]))
        binding = "STAGED_ONLY"

    pointers = []
    for field in ("provenance", "supplement"):
        refs = row.get(field, [])
        _require(isinstance(refs, list) and (refs or field == "supplement"))
        for number, ref in enumerate(refs):
            _require(isinstance(ref, dict))
            pointer = _pointer(file_id, "existing_source_recheck", index, number, ref, row)
            pointers.append(dict(pointer, field=field))
    return dict(**_HOLD, import_authorized=False, entity_id=key[0], topic_id=key[1],
                binding=binding, revision_digests=sorted(revisions), pointers=pointers,
                different_target=row.get("requested_entity_id", key[0]) != key[0])


def _draft_alerts(row):
    """Carry the original triage into the private index without exposing text.

    Notes and queued comparison indices address the original proposal. Audit
    positions refer only to its provenance, at the front of the pointer list.
    A suggested route cannot override the scope derived from the ledger.
    """
    route = row.get("review_route", "UNSPECIFIED")
    notes = row.get("review_notes", [])
    comparisons = row.get("queued_comparisons", [])
    _require(route in ("UNSPECIFIED", "CHECK_NEW_FACT", "CHECK_EXISTING_SCOPE",
                       "SAME_QUESTION_HOLD", "RECHECK_CONFLICT")
             and isinstance(notes, list) and all(isinstance(n, str) and n.strip() for n in notes)
             and isinstance(comparisons, list))
    for comparison in comparisons:
        _held(comparison, optional=True)
    alerts = dict(route=route, note_indices=list(range(len(notes))),
                  comparison_indices=list(range(len(comparisons))),
                  insufficient_at=[], overlap_at=[])
    if "source_overlap_audit" not in row:
        return alerts
    short, overlaps = _overlap_indices(row["source_overlap_audit"], len(row["provenance"]))
    alerts.update(insufficient_at=short, overlap_at=overlaps)
    return alerts


def _overlap_indices(audit, count):
    _held(audit, optional=True)
    short, pairs = audit.get("insufficient_sources"), audit.get("pairs")

    def offsets(values):
        _require(isinstance(values, list) and all(type(n) is int and 1 <= n <= count for n in values)
                 and len(values) == len(set(values)))
        return [n - 1 for n in values]

    overlaps = []
    _require(isinstance(pairs, list))
    for pair in pairs:
        _held(pair, optional=True)
        positions = offsets(pair.get("pair"))
        _require(len(positions) == 2 and type(pair.get("flag")) is bool)
        if pair["flag"]:
            overlaps.append(positions)
    return offsets(short), overlaps


def _excerpt_alerts(row, start):
    """Report offsets into this comparison only, including previously known sources.

    Keys can include omitted reprints and come in a different order from
    provenance. Older comparisons have only an ordered list of line ranges.
    Never turn comparison positions into evidence pointers.
    """
    if "excerpt_comparison" not in row:
        return []
    group = row["excerpt_comparison"]
    _held(group, optional=True)
    keyed = "source_keys" in group
    slots = group.get("source_keys" if keyed else "line_ranges")
    _require(isinstance(slots, list) and 2 <= len(slots) <= 8)
    if keyed:
        _require(all(isinstance(k, str) and k.strip() for k in slots)
                 and len(set(slots)) == len(slots))
    short, overlaps = _overlap_indices(group.get("comparison"), len(slots))
    if not short and not overlaps:
        return []
    return [dict(row_at=start, keyed=keyed, insufficient_indices=short, overlap_indices=overlaps)]


def _supplement_flags(inputs, entries):
    """Resolve separate editorial cautions even if no new URLs were added.

    A matching folded draft key cannot authenticate the original spelling.
    Require the parent bytes and the exact subject as for source supplements.
    Only export opaque positions. Notes are never evidence.
    """
    flags = {}
    for file_id, pack in sorted(inputs.items()):
        if "review_flags" not in pack:
            continue
        rows = pack["review_flags"]
        _require(pack["schema"] == _EXTRA and isinstance(rows, list))
        for index, row in enumerate(rows):
            _held(row, optional=True)
            key = _key(row)
            entry = entries.get(key)
            _require(entry and entry["draft_sha256"] == row.get("draft_sha256")
                     and isinstance(row.get("note"), str) and row["note"].strip())
            origin = entry["pointers"][0]
            parent = pack.get("base_pack")
            _require(isinstance(parent, dict) and parent.get("sha256") == origin["pack_sha256"])
            draft = inputs[origin["pack_sha256"]]["proposals"][origin["index"]]
            _require(row.get("entity") == draft["entity"])
            _same_scope(row, draft)
            flags.setdefault(key, []).append(dict(pack_sha256=file_id, section="review_flags", index=index))
    return flags


def _quality_followups(inputs, entries):
    """Pin cautions to original proposal sources. Never import replacement leads."""
    notices = {}
    for file_id, pack in sorted(inputs.items()):
        if "source_quality_followup" not in pack:
            continue
        row = pack["source_quality_followup"]
        _held(row)
        key = _key(row)
        entry = entries.get(key)
        _require(pack["schema"] == _PACK and entry and row.get("applied", False) is False)
        origin = entry["pointers"][0]
        parent = origin["pack_sha256"]
        ancestry = pack.get("prior_packs")
        name = row.get("original_pack")
        _require(isinstance(name, str) and name.strip() and isinstance(ancestry, list)
                 and all(isinstance(p, dict) for p in ancestry)
                 and [p.get("sha256") for p in ancestry if p.get("filename") == name] == [parent]
                 and row.get("original_pack_sha256", parent) == parent)
        draft = inputs[parent]["proposals"][origin["index"]]
        _same_scope(row, draft)
        pos = row.get("source_index")
        _require(row.get("draft_sha256") == entry["draft_sha256"]
                 and type(pos) is int and 0 <= pos < len(draft["provenance"])
                 and row.get("url") == draft["provenance"][pos]["url"]
                 and isinstance(row.get("summary"), str) and row["summary"].strip())
        pointer = entry["pointers"][pos]
        if "original_pointer" in row:
            _require(digest(row["original_pointer"]) == digest(pointer))
        notices.setdefault(key, []).append(dict(pack_sha256=file_id, source_index=pos))
    return notices


def _direct_read_reports(inputs, entries):
    """Locate later full reads without erasing prior failures or adding support.

    A changed URL needs a separate identity review. Only bind exact original
    URLs to existing pointers after every recheck has been indexed.
    """
    for file_id, pack in sorted(inputs.items()):
        reports = pack.get("additional_verification", [])
        _require(isinstance(reports, list))
        for index, row in enumerate(reports):
            _require(isinstance(row, dict))
            if row.get("outcome") != "DIRECT_FULL_TEXT_READ":
                continue
            _held(row)
            entry = entries.get(_key(row))
            _require(entry and row.get("draft_sha256") == entry["draft_sha256"])
            pointers = entry["pointers"]
            first = pointers[0]
            draft = inputs[first["pack_sha256"]]["proposals"][first["index"]]
            report = _pointer(file_id, "additional_verification", index, None, row, draft)
            _require(not report["excerpt_only"] and not report["contrary"])
            prior = row.get("prior_pointers")
            _require(isinstance(prior, list) and prior)
            by_digest = {digest(p): i for i, p in enumerate(pointers)}
            positions = []
            for ref in prior:
                pos = by_digest.get(digest(ref))
                _require(pos is not None and pos not in positions)
                pointer = pointers[pos]
                _require(pointer["pack_sha256"] != file_id)
                source = inputs[pointer["pack_sha256"]][pointer["section"]][pointer["index"]]
                if pointer["source_index"] is not None:
                    source = source["provenance"][pointer["source_index"]]
                _require(row["url"] == source["url"] and row["accessed_at"] >= source["accessed_at"])
                positions.append(pos)
            entry.setdefault("direct_read_reports", []).append(
                dict(pack_sha256=file_id, section="additional_verification",
                     index=index, pointer_positions=positions))


def _failed_reads(row, draft):
    """Failed attempts can flag an existing document but cannot supply evidence."""
    attempts = row.get("failed_reopens", [])
    _require(isinstance(attempts, list))
    for attempt in attempts:
        _held(attempt)
        _same_scope(attempt, draft, recheck=True)
        _require(attempt.get("outcome") == "FULL_TEXT_UNAVAILABLE"
                 and attempt.get("requires_reopen", True) is True)
        timestamp = attempt.get("attempted_at")
        _require(isinstance(timestamp, str))
        day = date.fromisoformat(timestamp)
        _require(day.isoformat() == timestamp and day <= date.today())
        yield _document_digest(attempt)


def _source_alerts(pointers, links, inputs, flags, notices):
    """Keep every locator and its role even when the document repeats.

    Compare only within this draft. Shared document keys indicate possible
    reuse. Different document keys do not establish source independence.
    """
    documents, failed = {}, set()
    origin = pointers[0]
    draft = inputs[origin["pack_sha256"]]["proposals"][origin["index"]]
    limited, reopen = [], []
    contrary = {i for link in links for i in link["contrary_at"]}
    for offset, pointer in enumerate(pointers):
        documents.setdefault(pointer["document_sha256"], []).append(offset)
        row = inputs[pointer["pack_sha256"]][pointer["section"]][pointer["index"]]
        if pointer["section"] == "existing_source_recheck" and pointer["source_index"] == 0:
            failed.update(_failed_reads(row, draft))
        ref = row if pointer["source_index"] is None else row["provenance"][pointer["source_index"]]
        if pointer["excerpt_only"] or ref.get("requires_reopen"):
            reopen.append(offset)
        if pointer["section"] == "source_supplement" and ref.get("limits"):
            limited.append(offset)
        if pointer["contrary"]:
            contrary.add(offset)
    # All rechecks have been indexed, even when pack order differs from read order.
    _require(failed.issubset(documents))
    failed_at = sorted(i for key in failed for i in documents[key])
    affected = {i for notice in notices
                for i in documents[pointers[notice["source_index"]]["document_sha256"]]}
    return dict(contrary_at=sorted(contrary), review_flags=flags, supplement_limits_at=limited,
                quality_followups=notices, quality_at=sorted(affected),
                failed_reopen_at=failed_at, reopen_at=sorted(set(reopen).union(failed_at, affected)),
                same_document_at=[group for group in documents.values() if len(group) > 1])


def _fact_links(row, start, pointers, draft, flagged):
    """Bind one-based references to this recheck only, keeping context separate.

    The first source pointer identifies the pack and row. The index identifies
    a fact within that row. These positions are leads for manual review only.
    """
    facts = row.get("fact_checks", [])
    _require(isinstance(facts, list))
    if not facts:
        return []
    refs = row["provenance"]
    for number, ref in enumerate(refs, 1):
        _require(type(ref.get("source_number")) is int and ref["source_number"] == number)

    def positions(values):
        _require(isinstance(values, list) and all(type(v) is int and 1 <= v <= len(refs)
                                                  for v in values) and len(set(values)) == len(values))
        return [start + v - 1 for v in values]

    links = []
    for index, fact in enumerate(facts):
        _held(fact, optional=True)
        # Older rechecks can omit the subject label or domain. Bind supplied
        # identifiers to the pinned original, not to a partial recheck row.
        _same_scope(fact, draft, recheck=True)
        _require(isinstance(fact.get("fact"), str) and fact["fact"].strip())
        support = positions(fact.get("source_numbers"))
        context = positions(fact.get("other_context", []))
        contrary = positions(fact.get("contrary_numbers", []))
        _require(support and set(support).isdisjoint(context)
                 and set(contrary).isdisjoint(support + context)
                 and not any(pointers[i]["contrary"] for i in support + context))
        distinct = {pointers[i]["document_sha256"] for i in support}
        snippets = [i for i in support if pointers[i]["excerpt_only"]]
        if "indexed_only_numbers" in fact:
            _require(set(positions(fact["indexed_only_numbers"])) == set(snippets))
        if "direct_section_numbers" in fact:
            _require(set(positions(fact["direct_section_numbers"])) == set(support) - set(snippets))
        reopen = [i for i in support if i in snippets or refs[i - start].get("requires_reopen")
                  or pointers[i]["document_sha256"] in flagged]
        links.append(dict(index=index, row_at=start, support_at=support, context_at=context,
                          contrary_at=contrary, distinct_support_documents=len(distinct),
                          reopen_at=reopen, requires_reopen=bool(reopen or fact.get("requires_reopen"))))
    return links


def _recheck_signals(pointers, packs, flagged):
    """Return positions in the item pointer list, never untrusted note text.

    Source additions are not reviews. A later direct read cannot clear an
    earlier caution or implicitly approve a document. Count a repeated URL
    once even when several locators refer to it.
    """
    original = pointers[0]
    draft = packs[original["pack_sha256"]]["proposals"][original["index"]]
    known = {p["document_sha256"] for p in pointers if p["section"] != "existing_source_recheck"}
    seen, documents, reopen = set(), set(), set()
    notes, attention, links, excerpts = [], [], [], []
    for offset, p in enumerate(pointers):
        if p["section"] != "existing_source_recheck":
            continue
        key = p["pack_sha256"], p["index"]
        row = packs[key[0]][p["section"]][key[1]]
        ref = row["provenance"][p["source_index"]]
        documents.add(p["document_sha256"])
        if p["excerpt_only"] or ref.get("requires_reopen") or p["document_sha256"] in flagged:
            reopen.add(p["document_sha256"])
        if key not in seen:
            seen.add(key)
            links.extend(_fact_links(row, offset, pointers, draft, flagged))
            excerpts.extend(_excerpt_alerts(row, offset))
            if row.get("notes") or row.get("review_notes"):
                notes.append(offset)
            if row.get("attention"):
                attention.append(offset)
    return dict(records=len(seen), fact_links=links, excerpt_alerts=excerpts,
                additional_documents=len(documents - known),
                documents_to_reopen=len(reopen), notes_at=notes, attention_at=attention)


def review_index(rows, sha, packs):
    rows = list(rows)
    gaps = inventory(rows, sha)
    slots = {_key(s): (group["name"], s)
             for group in gaps["entities"] for s in group["requests"]}
    inputs = _load(packs, gaps["development_snapshot"])
    entries = {}
    for file_id, pack in sorted(inputs.items()):
        for i, row in enumerate(pack.get("proposals", [])):
            _require(isinstance(row, dict))
            key = _key(row)
            _require(key in slots and key not in entries)
            name, slot = slots[key]
            job = _draft(row, key, slot, name)
            entries[key] = dict(**_HOLD, entity_id=key[0], topic_id=key[1],
                                scope_action=slot["action"], draft_sha256=row["draft_sha256"],
                                job_sha256=job, pointers=_sources(file_id, "proposals", i, row, row),
                                draft_alerts=_draft_alerts(row))

    ledger = {r["knowledge_id"]: r for r in _development(rows)}
    separate = []
    for file_id, pack in sorted(inputs.items()):
        for section in ("source_supplement", "existing_source_recheck"):
            for i, row in enumerate(pack.get(section, [])):
                _held(row)
                if section == "existing_source_recheck" and "draft_sha256" not in row:
                    # Existing claims and conflicts have separate revision reviews.
                    separate.append(_separate_review(file_id, i, row, ledger, slots))
                    continue
                key = _key(row)
                entry = entries.get(key)
                _require(entry and entry["draft_sha256"] == row.get("draft_sha256"))
                original = entry["pointers"][0]
                file_hash = original["pack_sha256"]
                draft = inputs[file_hash]["proposals"][original["index"]]
                _same_scope(row, draft, recheck=section == "existing_source_recheck")
                if section == "source_supplement":
                    base = pack.get("base_pack")
                    _require(isinstance(base, dict) and base.get("sha256") == file_hash)
                    entry["pointers"].append(_pointer(file_id, section, i, None, row, draft))
                else:
                    # A folded content key alone conflates names with different accents.
                    # Pin the original bytes. Never read a filename supplied in a pack.
                    ancestry = pack.get("prior_packs")
                    _require(isinstance(ancestry, list) and isinstance(row.get("original_pack"), str)
                             and row["original_pack"] and all(isinstance(p, dict) for p in ancestry))
                    _require([p.get("sha256") for p in ancestry if p.get("filename") == row["original_pack"]]
                             == [file_hash])
                    _require(row.get("original_pack_sha256", file_hash) == file_hash)
                    entry["pointers"].extend(_sources(file_id, section, i, row, draft))

    _direct_read_reports(inputs, entries)
    flags = _supplement_flags(inputs, entries)
    notices = _quality_followups(inputs, entries)
    items = [entries[key] for key in sorted(entries)]
    for item in items:
        followups = notices.get(_key(item), [])
        flagged = {item["pointers"][r["source_index"]]["document_sha256"] for r in followups}
        item["recheck"] = _recheck_signals(item["pointers"], inputs, flagged)
        item["source_alerts"] = _source_alerts(item["pointers"], item["recheck"]["fact_links"],
                                                inputs, flags.get(_key(item), []),
                                                followups)
        item["distinct_documents"] = len({p["document_sha256"] for p in item["pointers"]})
    pointers = [p for item in items for p in item["pointers"]]
    detached = [p for r in separate for p in r["pointers"]]
    return dict(**_HOLD, private=True, split="development", target_sha=sha, separate_reviews=separate,
                schema="hdvia-overview-review-index-v1", development_snapshot=gaps["development_snapshot"],
                summary=dict(open_scopes=len(slots), drafts_linked=len(items),
                             drafts_with_notes=sum(bool(r["draft_alerts"]["note_indices"]) for r in items),
                             drafts_with_comparisons=sum(bool(r["draft_alerts"]["comparison_indices"])
                                                         for r in items),
                             drafts_with_short_excerpts=sum(bool(r["draft_alerts"]["insufficient_at"])
                                                            for r in items),
                             drafts_with_overlap=sum(bool(r["draft_alerts"]["overlap_at"]) for r in items),
                             drafts_with_review_flags=len(flags),
                             review_flag_count=sum(map(len, flags.values())),
                             drafts_with_contrary_sources=sum(bool(r["source_alerts"]["contrary_at"])
                                                              for r in items),
                             drafts_with_document_reuse=sum(bool(r["source_alerts"]["same_document_at"])
                                                            for r in items),
                             facts_with_contrary_sources=sum(bool(f["contrary_at"]) for r in items
                                                             for f in r["recheck"]["fact_links"]),
                             fact_links=sum(len(r["recheck"]["fact_links"]) for r in items),
                             facts_to_reopen=sum(f["requires_reopen"] for r in items
                                                 for f in r["recheck"]["fact_links"]),
                             drafts_rechecked=sum(bool(r["recheck"]["records"]) for r in items),
                             drafts_to_reopen=sum(bool(r["source_alerts"]["reopen_at"])
                                                  or any(f["requires_reopen"] for f in r["recheck"]["fact_links"])
                                                  for r in items),
                             drafts_with_recheck_notes=sum(bool(r["recheck"]["notes_at"]) for r in items),
                             scopes_without_draft=len(slots) - len(items),
                             by_action=dict(Counter(r["scope_action"] for r in items)),
                             separate_claim_reviews=len(separate), pointers=len(pointers),
                             separate_pointers=len(detached),
                             separate_documents=len({p["document_sha256"] for p in detached}),
                             separate_bindings=dict(Counter(r["binding"] for r in separate)),
                             distinct_documents=len({p["document_sha256"] for p in pointers}),
                             job_keys=sum(bool(r["job_sha256"]) for r in items)),
                items=items)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("sha")
    parser.add_argument("packs", type=Path, nargs="+")
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    report = review_index(json.loads(args.snapshot.read_bytes(), object_pairs_hook=_unique),
                          args.sha, (path.read_bytes() for path in args.packs))
    save_private(report, args.output)
    print(json.dumps(report["summary"], sort_keys=True))
