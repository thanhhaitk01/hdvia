"""Offline repair search. Pipe the learning_replay JSON snapshot to stdin.
Run HDVIA_AUTOMATION_STOP=0 python -S learning_repair.py > proposal.diff
Diagnostics go to stderr. Only a reviewed diff may enter the release process.
"""
import difflib
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent
ENGINE = "conversation_engine.py"
ANCHOR = '        if (primary in {"GENERAL_QA", "DESTINATION", "CULTURE", "ARCHITECTURE"}\n'
RULE = '''        # A reviewed title following a ticket request identifies the subject.
        ticket = re.fullmatch(r"giá vé (.{1,136}) hôm nay[?]?", q.strip(), re.I)
        if (ticket and primary in TOPICS and entities and not compared
                and _published_cognition_enabled() and os.getenv("HDVIA_AUTOMATION_STOP") == "0"):
            from learning_recheck import introduction
            from knowledge_layer import load_typed_claims
            if introduction(ticket[1], dict(recognition, purpose="LOOKUP"), load_typed_claims()):
                primary = "PRICE"
                return response("Chưa có giá vé được xác minh cho hôm nay. Bạn nên kiểm tra với đơn vị quản lý điểm tham quan trước khi chốt tour.", subjects=entities)

'''


def enabled():
    return os.getenv("HDVIA_AUTOMATION_STOP") == "0" and not any(
        os.path.lexists(path / "STOP") for path in (ROOT, Path.cwd(), ROOT.parent))


def measure(source, raw):
    # No snapshot content is interpolated into executable code.
    with tempfile.TemporaryDirectory() as tmp:
        (Path(tmp) / ENGINE).write_text(source, encoding="utf8")
        child = subprocess.run([sys.executable, "-B", "-S", "-c",
                                "import sys; sys.path.insert(0, sys.argv[1]); "
                                "import learning_repair as lr, json; "
                                "print(json.dumps(lr.evaluate(json.load(sys.stdin))))", tmp],
                               cwd=ROOT, input=raw, capture_output=True, timeout=120, check=True)
        return json.loads(child.stdout)


def evaluate(rows):
    from learning_replay import run
    from selfqa_feedback_loop import offline
    with offline():
        out = {}
        for r in rows:
            if not enabled():
                raise SystemExit("STOP")
            p = r["payload"]
            if (p.get("origin_candidate_ids") and p.get("publication_authorized") is True
                    and p.get("publication_status") == "APPROVED_FOR_PUBLICATION"
                    and p.get("question", "").startswith("Giới thiệu về ")):
                key = r["claim_id"]
                if key in out:
                    raise ValueError("Duplicate claim")
                out[key] = run(rows, key)
        return out


def improves(before, after):
    if len(before) < 2 or before.keys() != after.keys():
        return False
    if not any(v["state"] == "TRACE_OK" for v in before.values()):
        return False
    fixed = False
    for key, old in before.items():
        new = after[key]
        if old == new:
            continue
        if not (old["state"] == "RECHECK_FAILED" and old.get("wrong_price_evidence") is True
                and old.get("hits") == [True]*3 and
                new == dict(old, state="TRACE_OK", wrong_price_evidence=False)):
            return False
        fixed = True
    return fixed


def propose(source, raw):
    if not enabled() or source.count(ANCHOR) != 1:
        return ""
    before = measure(source, raw)
    print("baseline", len(before), sum(x["state"] == "TRACE_OK" for x in before.values()),
          hashlib.sha256(source.encode()).hexdigest(), file=sys.stderr)
    if not any(x.get("wrong_price_evidence") for x in before.values()):
        return ""
    for topic in ("ARCHITECTURE", "CULTURE", "DESTINATION", "GENERAL_QA"):
        if not enabled():
            return ""
        trial = source.replace(ANCHOR, RULE.replace("TOPICS", repr({topic})) + ANCHOR)
        after = measure(trial, raw)
        if improves(before, after) and enabled():
            print("REVIEW_REQUIRED", topic, sum(x["state"] == "TRACE_OK" for x in after.values()), file=sys.stderr)
            return "".join(difflib.unified_diff(source.splitlines(True), trial.splitlines(True),
                                                "a/"+ENGINE, "b/"+ENGINE))
    return ""


if __name__ == "__main__":
    if not enabled():
        raise SystemExit("STOP")
    sys.stdout.write(propose((ROOT / ENGINE).read_text(encoding="utf8"), sys.stdin.buffer.read()))
