"""Controlled response planning and realisation for reviewed tourism facts.

This is a deterministic NLG layer, not a semantic parser, a model, or a
publication decision. Selected evidence, scope and statuses remain upstream.
"""
import re
from collections import Counter
from language_core import response_plan, words

VERSION = "1.0-response-structure"

def build_response_structure(question, intent):
    p = response_plan(question, intent)
    return {"version": VERSION, "style": p["style"], "depth": p["depth"],
            "focus": p["question_focus"]["focus"],
            "needs_reviewed_causal_link": p["needs_reviewed_causal_link"],
            "layout": "SCOPED_PARAGRAPHS" if p["style"] in {"DETAILED", "CHRONOLOGY"}
                else "EXISTING",
            "publication_authorized": False}

def can_render(plan, sections):
    """Conservative rollout: explicit depth, ordinary same-subject lookup only."""
    p = plan.get("response_structure") or {}
    return bool(plan.get("action") == "LOOKUP"
        and not plan.get("rich_overview")
        and plan.get("scope_mode") == "SHARED"
        and not plan.get("year") and not plan.get("time_unresolved")
        and not plan.get("excluded_topics")
        and p.get("layout") == "SCOPED_PARAGRAPHS"
        and not p.get("needs_reviewed_causal_link")
        and sections and len(sections) <= 40
        and len({s["entity_id"] for s in sections}) == 1
        and all(s.get("facts") for s in sections)
        and sum(len(s["facts"]) for s in sections) <= 100)

def document_plan(sections):
    """One block per selected facet; preserve explicit order and subject."""
    blocks = []
    for section in sections:
        facts = []
        seen = set()
        for fact in section["facts"]:
            value = fact["value"]
            year = fact.get("event_year")
            key = (fact.get("slot"), year, value)
            if key in seen:
                continue
            seen.add(key)
            facts.append({"value": value, "year": year, "slot": fact.get("slot")})
        if (section["facet"] == "topic:09" and facts
                and all(type(f["year"]) is int and 1 <= f["year"] <= 9999 for f in facts)):
            facts.sort(key=lambda f: f["year"])
        if facts:
            blocks.append({"entity_id": section["entity_id"], "subject": section["subject"],
                           "facet": section["facet"], "label": section["label"], "facts": facts})
    return blocks

def sentence_text(fact):
    """Only formatting: reviewed year, exact text, and terminal punctuation."""
    value = fact["value"]
    year = fact["year"]
    if year is not None and not re.match(r"^(?:năm\s+)?" + re.escape(str(year)) + r"\b", value, re.I):
        value = str(year) + ": " + value
    return value if value.rstrip().endswith((".", "!", "?", "…", "。")) else value + "."

def realise_document(blocks):
    if not blocks:
        return []
    # Do not synthesize new sentences, causes, analogies, or references.
    # Paragraph boundaries are between complete source facts, not raw tokens.
    lines = [blocks[0]["subject"] + ":"]
    for block in blocks:
        values = [sentence_text(f) for f in block["facts"]]
        label = block["label"] + ":"
        lines.extend(["", label])
        current = []
        count = 0
        for value in values:
            size = len(words(value))
            if current and (count + size > 90 or len(current) >= 2):
                lines.extend([" ".join(current), ""])
                current, count = [], 0
            current.append(value)
            count += size
        if current:
            lines.append(" ".join(current))
    return lines

def compose_scoped(plan, sections):
    if not can_render(plan, sections):
        return None
    return realise_document(document_plan(sections))

def editorial_review(lines, plan):
    """Bounded QA signals, not grammatical or factual certification."""
    paragraphs = [line for line in lines if line.strip() and not line.rstrip().endswith(":")]
    long = sum(len(words(line)) > 120 for line in paragraphs)
    starts = Counter(tuple(words(line)[:4]) for line in paragraphs if len(words(line)) >= 8)
    flags = []
    if long:
        flags.append("REVIEW_LONG_PARAGRAPH")
    if any(n >= 3 for n in starts.values()):
        flags.append("REVIEW_REPEATED_OPENING")
    if not paragraphs:
        flags.append("REVIEW_EMPTY_BODY")
    return {"version": VERSION, "paragraphs": len(paragraphs), "long_paragraphs": long,
            "flags": flags, "style": (plan.get("response_structure") or {}).get("style"),
            "semantic_verified": False, "grammar_verified": False,
            "publication_authorized": False}
