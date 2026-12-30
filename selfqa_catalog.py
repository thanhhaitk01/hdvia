"""Public synthetic questions shared by the CI receipt and read-only web review."""
from functools import lru_cache
from hashlib import sha256

# Ordered questions, GitHub runs 49106443809 and 51894281267. No answers.
CATALOG_SHA = "f6b13d97e0f3362e21655370c4f04864f8e4f2d711dcb01ed79bd61093c4753a"
PLACES = (("Đà Nẵng", "danang"), ("Hội An", "hoian"), ("Huế", "hue"),
          ("Hà Nội", "hanoi"), ("Hạ Long", "halong"), ("Đà Lạt", "dalat"),
          ("Thành phố Hồ Chí Minh", "hcm"), ("Quảng Ngãi", "quangngai"))


def fingerprint(question):
    return sha256(question.encode("utf-8")).hexdigest()


@lru_cache(maxsize=1)
def catalog():
    from question_brain import QuestionBrain
    brain = QuestionBrain()
    n, extra = divmod(300, len(PLACES))
    questions = tuple(row["question"].strip() for i, (name, code) in enumerate(PLACES)
                      for row in brain.generate({"name": name, "entity_id": "selfqa-" + code},
                                                limit=n + (i < extra)))
    if len(set(questions)) != 300 or fingerprint("\n".join(questions)) != CATALOG_SHA:
        raise ValueError("Self-QA catalog changed. Review the new baseline.")
    return questions


def reference_catalog():
    """Reuse the authoritative prompts. Never run an engine or open a provider."""
    from self_qa_loop import UNESCO_INSCRIPTION_CASES
    from qa.release_reference_cases import CASES, TOUR_CASES, TOUR
    rows = [(code, definition[3], "") for code, definition in UNESCO_INSCRIPTION_CASES.items()]
    rows += [(code, case.question, case.context_question) for code, case in CASES.items()]
    rows += [(code, prompt, TOUR if code == "itinerary-day-followup" else "")
             for code, prompt in TOUR_CASES.items()]
    if len(rows) != 15 or len({r[0] for r in rows}) != 15:
        raise ValueError("Reference catalog changed")
    return rows


def review_page(records, params):
    """No semantic guesses. Duplicate and absent matches never count as web proof."""
    from collections import defaultdict
    import re
    by_question = defaultdict(list)
    for key, item in records:
        by_question[key].append(item)
    rows = []
    for i, question in enumerate(catalog(), 1):
        key = fingerprint(question)
        matches = by_question.get(key, [])
        match = matches[0] if len(matches) == 1 else None
        state = "AMBIGUOUS" if matches else "UNLINKED"
        if match:
            state = match.get("audit_state", "UNCHECKED") if match["status"] == "APPROVED" else "REVIEW"
        rows.append(dict(number=i, question=question, key=key, record=match, state=state))
    confirmed = sum(r["state"] == "CONFIRMED" for r in rows)
    mode = params.get("view", "records")
    if mode not in ("cases", "open", "references", "records", "waiting", "source"):
        mode = "cases"
    if mode == "references":
        # A matching question in practice does not establish the required context.
        rows = [dict(number=code, question=q, context=prior, key=fingerprint(q),
                     record=None, state="INDEPENDENT")
                for code, q, prior in reference_catalog()]
    if mode == "open":
        rows = [r for r in rows if r["state"] != "CONFIRMED"]
    if mode in ("records", "waiting", "source"):
        rows = [dict(record=item) for _, item in records
                if mode == "records" or (mode == "waiting" and item["status"] == "CANDIDATE")
                or (mode == "source" and item.get("state") == "ONLINE_ANSWER_ONLY")]
    raw = params.get("page", "1")
    pages = max(1, (len(rows) + 24) // 25)
    page = min(pages, int(raw)) if re.fullmatch("[1-9][0-9]{0,6}", raw) else 1
    return dict(view=mode, page=page, pages=pages, total=len(rows), confirmed=confirmed,
                catalog_sha=CATALOG_SHA, rows=rows[25*(page-1):25*page])
