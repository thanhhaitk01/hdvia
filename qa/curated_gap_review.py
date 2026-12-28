"""Join internal review notes to gaps AFTER scoring. No answer or write path."""
from collections import Counter, defaultdict
import re
from urllib.parse import urlsplit

from qa import curated_knowledge as notes
from qa.score_policy import TOTAL, REFERENCE_TOTAL, summary
from qa.selfqa_quality_gate import _counts, _verify_content_binding, evaluation_identity
from selfqa_catalog import CATALOG_SHA, PLACES, catalog, fingerprint, reference_catalog


def _checked_gaps(score, sha, tree):
    """Consume the single in-process diagnostic without rerunning the evaluator."""
    notes._require(score.get("formal_acceptance") == "LOCKED"
                   and score.get("evaluation") == evaluation_identity()
                   and score.get("execution") == dict(executed=TOTAL, total=TOTAL,
                                                      catalog_sha=CATALOG_SHA, errors=[]))
    passed, failures = _counts(score["cases"], score["references"])
    _verify_content_binding(score["content_receipt"], score, sha, tree)
    notes._require(score["scorecard"] == summary(TOTAL, passed, REFERENCE_TOTAL - len(failures))
                   and score["content"]["evaluated"] == TOTAL and score["content"]["passed"] == passed)
    exact = defaultdict(list)
    missing = set()
    for case in score["cases"]:
        if case["diagnostic"] is not None:
            exact[case["question_sha256"]].append(("catalog", case["number"]))
            missing.add(case["number"])
    for ref in score["references"]:
        if ref["content_diagnostic"] != "PASS" and ref["context_sha256"] is None:
            exact[ref["question_sha256"]].append(("reference", ref["case_id"]))
    return exact, missing


def _editorial_groups(missing):
    """Broad editorial work lists only. Never transfer facts across scopes."""
    from question_brain import QuestionBrain
    brain = QuestionBrain()
    groups = defaultdict(list)
    count, extra = divmod(TOTAL, len(PLACES))
    prompts = []
    for i, (name, code) in enumerate(PLACES):
        owner = notes._exact_entity(name)
        for row in brain.generate({"name": name, "entity_id": "selfqa-" + code}, limit=count + (i < extra)):
            prompts.append(row["question"].strip())
            number = len(prompts)
            if owner and number in missing and row["domain"] in {"FOOD", "PEOPLE", "TOURISM", "CULTURE"}:
                groups[owner["entity_id"], row["domain"]].append(number)
    notes._require(tuple(prompts) == catalog())
    return groups


def _inscription_leads(cards, exact):
    """Match open year questions about one registered property, never the proposed answer."""
    from answer_recovery import _HERITAGE, _inscription_request
    from qa.reference_source_registry import URLS

    def property_key(question):
        request = _inscription_request(question)
        if request and request[1] is None:
            return _HERITAGE.get(request[0])

    pending = {}
    for code, question, context in reference_catalog():
        if (not context and code.startswith("unesco-")
                and exact.get(fingerprint(question)) == [("reference", code)]):
            key = property_key(question)
            if key and code == "unesco-" + key[0]:
                pending[key] = code
    matches = defaultdict(list)
    for card in cards:
        if (card["domain"] != "HERITAGE_INSCRIPTION" or card["topic_id"] != "topic:16/inscription"
                or card["event_year"] is not None):
            continue
        key = property_key(card["question"])
        if key not in pending or card["entity_id"] != key[1]:
            continue
        code = pending[key]
        urls = [row["url"] for row in card["sources"] if urlsplit(row["url"]).hostname == "whc.unesco.org"]
        if len(urls) == 1 and urls[0] in (URLS[code], URLS[code] + "/"):
            matches[code].append(card["review_id"])
    return {ids[0]: code for code, ids in matches.items() if len(ids) == 1}


def _context_leads(cards, references):
    """Route only unique, unresolved, same-place follow-ups for human review."""
    from qa.release_reference_cases import CASES, reference_followup
    from knowledge_recognition import recognize

    hits = defaultdict(list)
    for ref in references:
        code = ref["case_id"]
        case = CASES.get(code)
        if (ref["content_diagnostic"]=="PASS" or not case or not case.context_question
                or ref["context_sha256"] != fingerprint(case.context_question)
                or ref["question_sha256"] != fingerprint(case.question)
                or case.intent != "FOOD" or not case.names or len(case.names)!=1):
            continue
        owner = notes._exact_entity(case.names[0])
        prior = recognize(case.context_question)
        current = recognize(case.question)
        if (not owner or current.get("entities") or current.get("ambiguities")
                or current.get("unresolved_specific") or prior.get("ambiguities")
                or prior.get("unresolved_specific")
                or [i["entity_id"] for i in prior.get("entities",())]!=[owner["entity_id"]]):
            continue
        effective = reference_followup(case.question, dict(names=list(case.names),intent=""))
        resolution = recognize(effective)
        if (effective==case.question or resolution.get("ambiguities")
                or [i["entity_id"] for i in resolution.get("entities",())]!=[owner["entity_id"]]):
            continue
        for card in cards:
            if (card["topic_id"]=="topic:26" and card["domain"]==case.intent
                    and card["entity_id"]==owner["entity_id"] and card["event_year"] is None
                    and notes.reviewed_subject(card)==case.names[0]):
                hits[code].append(card["review_id"])
    return {ids[0]: code for code,ids in hits.items() if len(ids)==1
            and sum(ids[0] in group for group in hits.values())==1}


def _routes(cards, exact, groups, *, references=()):
    context = _context_leads(cards, references)
    inscriptions = _inscription_leads(cards, exact)
    frequencies = Counter(fingerprint(c["question"]) for c in cards)
    for card in cards:
        notes._require(notes.lookup(cards, place=card["entity"], topic=card["topic_id"],
                                    year=card["event_year"], slot=card["claim_slot"]) == [card])
        item = {"review_id": card["review_id"]}
        key = fingerprint(card["question"])
        matches = exact.get(key, ())
        if (len(matches) == 1 and frequencies[key] == 1
                and (card["event_year"] is None or re.search(r"\b%s\b" % card["event_year"], card["question"]))):
            kind, case_id = matches[0]
            yield dict(item, action="REVIEW_EXACT_QUESTION", **{kind: case_id})
            continue
        if not matches and frequencies[key] == 1 and card["review_id"] in inscriptions:
            yield dict(item, action="REVIEW_INSCRIPTION_SCOPE", reference=inscriptions[card["review_id"]])
            continue
        if not matches and frequencies[key]==1 and card["review_id"] in context:
            yield dict(item, action="REVIEW_FOLLOWUP_CONTEXT", reference=context[card["review_id"]])
            continue
        numbers = groups.get((card["entity_id"], card["domain"]))
        if (numbers and not matches and card["event_year"] is None
                and notes.reviewed_subject(card) == card["entity"]):
            yield dict(item, action="REVIEW_RELATED_DOMAIN", catalog_numbers=list(numbers))
        else:
            yield dict(item, action="REVIEW_ORIGINAL_SCOPE")


def review_queue(store, score, sha, tree):
    """Return private work identifiers only. A note cannot close a case."""
    notes._scope()
    exact, missing = _checked_gaps(score, sha, tree)
    cards = notes.reviewed_cards(store)
    items = list(_routes(cards, exact, _editorial_groups(missing), references=score["references"]))
    notes._require(notes.reviewed_cards(store) == cards)
    return dict(state="INTERNAL_QA_ONLY", review_only=True, execution_authorized=False, quality_gap_closed=False,
                publication_authorized=False, release_authorized=False, eligible=len(items),
                actions=dict(Counter(item["action"] for item in items)), items=items)
