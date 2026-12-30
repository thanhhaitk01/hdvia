"""Offline response fixtures for the local WebKit chat test. No Flask startup."""
import json
from collections import Counter

from selfqa_feedback_loop import offline


def build_cases():
    from answer_photos import CATALOGUE, illustrate, other_views

    cases = []

    def subject(p):
        return {"entity_id": p.entity_id, "name": p.name, "entity_type": "LANDMARK"}

    def request(p):
        return {"intent": "MEDIA", "answer": "Chưa đủ dữ liệu.", "data_status": "UNKNOWN",
                "places": [subject(p)], "knowledge_evidence": []}

    def add(label, question, original, expected=None, *, archived=False):
        display, photos = illustrate(question, original)
        # Archive replay is a separate gate in app._conversation_reply. Simulate
        # an old client payload that still carries the once-valid illustration.
        if archived:
            assert len(photos) == 1, "archive control needs a real photo"
        elif expected is None:
            assert photos == [], label
        else:
            assert len(photos) == 1, label
            assert photos[0]["entity_id"] == expected.entity_id, label
            assert photos[0]["asset_sha256"] == expected.asset_sha256, label
        who = (display.get("subjects") or display["places"])[0]
        # Exercise the legacy profile branch too. Neither this external URL nor
        # a name-only resolver may ever be tried in lieu of the exact photo.
        profile = {"name": who["name"], "overview": "Nội dung hồ sơ mẫu.",
                   "image_url": "https://example.invalid/wrong.jpg",
                   "image_source_url": "https://example.invalid/wrong", "image_license": "CC0"}
        cases.append({"label": label, "question": question, "visible": expected is not None,
                      "reply": {"ok": True, "answer": display["answer"], "answer_illustrations": photos,
                                "replace_workspace": False, "result": {**display, "destination_context": [profile]},
                                "adaptive_content": {"schema_version": 1, "kind": "DESTINATION_PROFILE",
                                    "state": "ARCHIVED" if archived else display["data_status"],
                                    "subjects": [{"label": who["name"], "type": "LANDMARK"}],
                                    "sections": []}}})

    names = Counter(p.name for p in CATALOGUE)
    for photo in CATALOGUE:
        name = photo.name if names[photo.name] == 1 else f"{photo.name}, {photo.locality}"
        add("exact", "Cho xem ảnh " + name, request(photo), photo)
        if views := other_views(photo):
            add("alternate", "Cho xem ảnh khác về " + name, request(photo), views[0])

    p, other = CATALOGUE[:2]
    specific = f"{p.name}, {p.locality}"
    intro = "Giới thiệu về " + specific
    fact = {"entity_id": p.entity_id, "subject": p.name, "claim_key": "overview",
            "fact": f"Tư liệu mẫu về {p.name}.", "status": "VERIFIED",
            "source_urls": ["https://example.invalid/overview"]}
    base = {**request(p), "intent": "DESTINATION", "data_status": "PARTIAL",
            "answer": fact["fact"], "knowledge_evidence": [fact]}
    add("factual", intro, base, p)
    add("revoked", intro, {**base, "knowledge_evidence": [{**fact, "status": "REVOKED"}]})
    add("other-id", intro, {**base, "places": [{**subject(p), "entity_id": other.entity_id}]})
    add("ambiguous", intro, {**base, "scope_resolution": {"state": "UNRESOLVED_IDENTITY"}})
    add("archived", intro, base, archived=True)
    add("current", "Cho xem ảnh mới nhất " + specific, request(p))
    add("two-subjects", f"Cho xem ảnh {p.name} và {other.name}",
        {**request(p), "places": [subject(p), subject(other)]})
    return cases


if __name__ == "__main__":
    with offline():
        print(json.dumps(build_cases(), ensure_ascii=False))
