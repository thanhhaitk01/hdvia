"""Keep an explicit site attribute when the user adds a comparison.

City overviews are not evidence of a named site's event or inscription.
Use the existing exact field consumers, with a separate job for each side.
"""
import re

from knowledge_recognition import normalize, recognize
from reviewed_paraphrase import _frame
from site_event_detail import site_detail_plan


def _inscription(entity, title):
    return {"entity": entity, "facet": "topic:16/inscription", "strict": True,
            "label": "Năm UNESCO ghi danh", "history_field": "unesco", "history_subject": title}


def _plan(jobs):
    return {"action": "COMPARE", "scope_mode": "EXACT_DETAIL", "duration_minutes": None,
            "topics": [jobs[0]["facet"]], "excluded_topics": [], "jobs": jobs,
            "specialist_detail_scope": True, "year": None}


def comparison_plan(query, recognition):
    entities = recognition.get("entities", ())
    if (recognition.get("purpose") != "COMPARE" or len(entities) != 2 or len(query) > 360
            or recognition.get("ambiguities") or recognition.get("unresolved_specific")
            or recognition.get("unresolved_geographic_mentions")
            or any(not e.get("is_geographic") or not e.get("entity_id") for e in entities)
            or entities[0]["entity_id"] == entities[1]["entity_id"]):
        return None
    text = normalize(query)
    first, second = entities
    direct = re.fullmatch(r"(?:so sánh|đối chiếu) năm (?:được )?unesco ghi danh (.+?) (?:với|và) (.+)", text)
    appended = re.fullmatch(r"(.+?) (?:và |rồi |sau đó )?(?:so sánh|đối chiếu) với (.+)", text)
    if not direct and not appended:
        return None
    left, right = (direct or appended).groups()
    left_rec, right_rec = recognize(left), recognize(right)
    for rec, entity in ((left_rec, first), (right_rec, second)):
        if (rec.get("purpose") != "LOOKUP" or rec.get("ambiguities")
                or rec.get("unresolved_specific") or rec.get("unresolved_geographic_mentions")
                or [e["entity_id"] for e in rec.get("entities", ())] != [entity["entity_id"]]):
            return None
    if direct:
        return _plan([_inscription(first, left), _inscription(second, right)])
    frame = _frame(left)
    if frame and frame[0] == "inscription":
        return _plan([_inscription(first, dict(frame[1])["x"]), _inscription(second, right)])

    # A bare second locality does not name a second monument, person or
    # event. Keep that side missing. Do not borrow an event from the city.
    if right != normalize(second["name"]):
        return None
    # Normalize just the two grammatical particles of a site-event question.
    # The specialist validator still requires the exact site, person, city
    # and asserted historical event in a reviewed current claim.
    event = re.fullmatch(r"(núi [^,]+?) (?:tại|ở) ([^,]+?) gắn với sự kiện (?:nào|gì) của (.+)", left)
    if event and event[2] == normalize(first["name"]):
        left = f"{event[1]} ở {event[2]} gắn với sự kiện gì của {event[3]}"
    detail = site_detail_plan(left, left_rec)
    if not detail or len(detail["jobs"]) != 1:
        # A narrower designation, named event or date must not silently
        # degrade into an apparently verified comparison of two overviews.
        if re.search(r"\bunesco\b", left) and re.search(r"\b(?:ghi danh|công nhận)\b", left):
            facet, label = "topic:16", "Danh hiệu UNESCO được hỏi"
        elif re.search(r"\b(?:trận|sự kiện) (?:gì|nào)\b", left):
            facet, label = "topic:12", "Sự kiện cụ thể được hỏi"
        else:
            return None
        return _plan([{"entity": e, "facet": facet, "strict": True, "label": label, "hold": True}
                      for e in entities])
    job = detail["jobs"][0]
    return _plan([job, {"entity": second, "facet": job["facet"], "strict": True,
                        "label": job["label"], "hold": True}])
