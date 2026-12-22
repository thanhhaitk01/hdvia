"""Public reference discovery only. Retain page identifiers, never claims."""
import hashlib
import json
import os
from pathlib import Path
import re
import time
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import build_opener, HTTPRedirectHandler, Request

URL = "https://vi.wikipedia.org/w/api.php"
TOPICS = ("lịch sử", "di tích", "lễ hội", "ẩm thực")
FIRST = ("Phố cổ Hội An", "Quần thể di tích Cố đô Huế", "Thánh địa Mỹ Sơn",
         "Điện Huệ Nam", "Cầu ngói Thanh Toàn", "Mân Thái Đà Nẵng", "Thai Dương Thuận An")
LIMIT = 262144


class Direct(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def topics(catalog):
    names = [re.sub("^(Tỉnh|Thành phố) ", "", row["name"]) for row in catalog["provinces"]]
    if len(names) != 34 or len(set(names)) != 34 or not all(
            name and all(c.isalpha() or c in " -" for c in name) for name in names):
        raise ValueError("Invalid public catalog")
    return [*FIRST, *(name + " " + topic for topic in TOPICS for name in names)]


def lookup(query):
    params = dict(action="query", list="search", srsearch=query, srnamespace=0,
                  srlimit=3, srprop="", format="json", maxlag=5)
    req = Request(URL + "?" + urlencode(params), headers={
        "User-Agent": "HDVIA-ReferenceDiscovery/1.0 (https://hdvia.vn; public tourism research)"})
    with build_opener(Direct).open(req, timeout=8) as response:
        raw = response.read(LIMIT + 1)
        if len(raw) > LIMIT or response.status != 200:
            raise ValueError("Response limit")
        return parse(json.loads(raw))


def parse(payload):
    if "error" in payload:
        raise ValueError("Provider unavailable")
    rows = payload["query"]["search"]
    if not isinstance(rows, list) or len(rows) > 3:
        raise ValueError("Invalid search response")
    return sorted({r["pageid"] for r in rows if r.get("ns") == 0
                   and type(r.get("pageid")) is int and 0 < r["pageid"] < 10**12})


def cycle(previous, queries, now, fetch=lookup):
    digest = hashlib.sha256(json.dumps(queries).encode()).hexdigest()
    state = dict(previous) if previous is not None else dict(
        catalog=digest, cursor=0, next_at=0, pages={}, attempts=0, published=0)
    if (state["catalog"] != digest or state["published"] != 0 or
            type(state["cursor"]) is not int or not 0 <= state["cursor"] < len(queries)):
        raise ValueError("Review changed scope or invalid checkpoint")
    if state.get("blocked"):
        return state, "BLOCKED"
    if now < state["next_at"]:
        return state, "COOLDOWN"
    i = state["cursor"]
    state["attempts"] += 1
    try:
        ids = fetch(queries[i])
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        delay = 3600
        if isinstance(exc, HTTPError):
            retry = exc.headers.get("Retry-After", "")
            delay = max(delay, int(retry) if retry.isascii() and retry.isdigit() and len(retry)<12 else 86400)
            if exc.code in (401, 403) or (retry and not retry.isdigit()):
                state["blocked"] = True
        state["next_at"] = now + delay
        return state, "SOURCE_HOLD"
    pages = dict(state["pages"])
    old = pages.get(queries[i])
    pages[queries[i]] = ids
    state.update(pages=pages, cursor=(i+1) % len(queries), next_at=now+1200)
    return state, "NO_MATCH" if not ids else "UNCHANGED" if ids == old else "REVIEW"


def main():
    if not (os.getenv("GITHUB_REPOSITORY") == "thanhhaitk01/hdvia" and
            os.getenv("GITHUB_REF") == "refs/heads/main" and
            os.getenv("GITHUB_RUN_ATTEMPT") == "1" and
            os.getenv("HDVIA_AUTOMATION_STOP") == "0" and os.getenv("PUBLIC_REPO") == "public"):
        raise RuntimeError("Refuse non-public or stopped research")
    path = Path("qa-results/b09-shadow-state.json")
    old = json.loads(Path("restored-b09/b09-shadow-state.json").read_text())
    current = json.loads(path.read_text())
    if current["mode"] != "LIVE" or current["new_attempts"] or current["total_attempts"] != 16:
        raise RuntimeError("Keep old batch separate")
    queries = topics(json.loads((Path(__file__).resolve().parents[1] / "data/province_catalog_2026.json").read_text()))
    previous = old.get("public_reference_rotation")
    before = previous["cursor"] if previous else 0
    state, outcome = cycle(previous, queries, int(time.time()))
    current["public_reference_rotation"] = state
    raw = json.dumps(current, ensure_ascii=False).encode()
    if len(raw) > 1048576:
        raise ValueError("Checkpoint size")
    path.write_bytes(raw)
    label = queries[before]
    print("REFERENCE_DISCOVERY", outcome, before, len(queries), state["attempts"])
    with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as report:
        report.write(f"### Tra cứu nguồn chưa xác minh — {outcome}\n{label} ({before+1}/{len(queries)})\n")
        if outcome in ("REVIEW", "UNCHANGED"):
            for page in state["pages"][label]:
                report.write(f"- https://vi.wikipedia.org/?curid={page}\n")


if __name__ == "__main__":
    main()
