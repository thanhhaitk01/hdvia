"""Synthetic practice only. Never inspect conversations or change ledger state."""
import os
from time import time
from guide_practice import active
from knowledge_recognition import recognize
from province_data import PROVINCES_CURRENT

TOPICS = ("overview", "topic:09", "topic:18", "topic:26", "topic:27")


def places():
    for p in PROVINCES_CURRENT:
        name = p["aliases"][0]
        hits = recognize("Giới thiệu về " + name)["entities"]
        if len(hits) != 1:
            raise ValueError("ambiguous geography")
        yield name, hits[0]["entity_id"]


def coverage(rows):
    known = {(r["entity_id"], r["topic_id"]) for r in rows}
    gaps = [(name, t) for name, eid in places() for t in TOPICS if (eid, t) not in known]
    return {"missing": len(gaps), "next": gaps[:10]}


def admin_report(inspect_rows=None):
    from knowledge_layer import knowledge_read_scope, load_typed_claims
    with knowledge_read_scope():
        rows = load_typed_claims()
        if inspect_rows is not None:
            inspect_rows(rows)
        return dict(coverage(rows), model_ready=bool(active()), evidence_available=bool(rows))


def health():
    enabled = os.getenv("HDVIA_AUTOMATION_STOP") == "0"
    from national_practice import active as national
    from guide_language import ready
    return {"language_ready": ready(), "national_ready": bool(national()), "enabled": enabled, "model_ready": bool(active()),
            "probe": enabled and recognize("Đối sánh Hà Nội và Huế")["purpose"] == "COMPARE"}


def exercise(day):
    names = list(places())
    if len(set(eid for _, eid in names)) != 34:
        raise ValueError("check geographic identities")
    errors = []
    templates = ("Đối sánh {} và {}", "Đặt {} và {} lên bàn cân",
                 "Đối sánh {} và {} về giá vé", "Không đối sánh {} và {}",
                 "Đối sánh {} và {} về an toàn", "Tìm nơi bán cân tại {} và {}")
    for i, (a, aid) in enumerate(names):
        b, bid = names[(i + day % 33 + 1) % 34]
        for j, frame in enumerate(templates):
            r = recognize(frame.format(a, b))
            if ((r["purpose"] == "COMPARE") != (j < 2) or
                    (j < 2 and {x["entity_id"] for x in r["entities"]} != {aid, bid})):
                errors.append((a, b, j))
    return len(names)*len(templates), errors


if __name__ == "__main__":
    if not health()["model_ready"]:
        raise SystemExit("disabled or baseline fallback")
    from national_practice import active as national, evaluate
    weights = national()
    if not weights:
        raise SystemExit("national model not accepted")
    print("10000 synthetic SGD updates", evaluate(weights))
    total, failures = exercise(int((time()+25200)//86400))
    print(total, "checks", len(failures), "failures", failures[:10])
    if failures:
        raise SystemExit(1)
