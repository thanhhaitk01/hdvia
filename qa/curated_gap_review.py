"""Join internal review notes to gaps AFTER scoring. No answer or write path."""
from collections import Counter, defaultdict
import re

from qa import curated_knowledge as notes
from qa.score_policy import TOTAL, REFERENCE_TOTAL, summary
from qa.selfqa_quality_gate import _counts, _verify_content_binding, evaluation_identity
from selfqa_catalog import CATALOG_SHA, PLACES, catalog, fingerprint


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


def _routes(cards, exact, groups):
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
    items = list(_routes(cards, exact, _editorial_groups(missing)))
    notes._require(notes.reviewed_cards(store) == cards)
    return dict(state="INTERNAL_QA_ONLY", review_only=True, execution_authorized=False, quality_gap_closed=False,
                publication_authorized=False, release_authorized=False, eligible=len(items),
                actions=dict(Counter(item["action"] for item in items)), items=items)
