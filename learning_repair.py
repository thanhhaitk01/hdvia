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
# These are constant edits. Neither a question nor a warehouse field becomes code.
INTRO = '            reviewed = introduction(q, recognition, load_typed_claims())\n'
POLITE = '''            lookup = re.fullmatch(r"(?:cho mình biết về (.+?)|bạn giới thiệu về (.+?) được không)[?.!]?", q.strip(), re.I)
            subject = (lookup[1] or lookup[2]) if lookup else q
            reviewed = introduction(subject, recognition, load_typed_claims())
'''
SERVICE = '''        # A title following a single service request is not a request for its history.
        service = re.fullmatch(r"(giá vé|giờ mở cửa) (.{1,136}) hôm nay[?]?", q.strip(), re.I)
        if (service and primary in {"ARCHITECTURE", "CULTURE", "DESTINATION", "GENERAL_QA"}
                and entities and not compared and _published_cognition_enabled()
                and os.getenv("HDVIA_AUTOMATION_STOP") == "0"):
            from learning_recheck import introduction
            from knowledge_layer import load_typed_claims
            if introduction(service[2], recognition, load_typed_claims()):
                field = service[1].casefold()
                primary = "PRICE" if field == "giá vé" else "OPENING_HOURS"
                return response(f"Chưa có {field} được xác minh cho hôm nay. Bạn nên kiểm tra với đơn vị quản lý điểm tham quan trước khi chốt tour.", subjects=entities)

'''
MORE = POLITE.replace("cho mình biết về ", "(?:cho mình biết về |nói cho tôi về |kể cho tôi về |tôi muốn tìm hiểu về )")
RECOVERY_ANCHOR = '            reviewed = introduction(subject, recognition, load_typed_claims())\n'
RECOVERY = """            rows = tuple(load_typed_claims())
            reviewed = introduction(subject, recognition, rows)
            if not reviewed:
                from answer_recovery import recover
                recovered = recover(q, recognition, rows)
                if recovered:
                    answer = response(result=recovered, subjects=entities)
                    answer["answer_recovery"] = {"state": "RECOVERED", "method": "EXACT_REVIEWED_TITLE"}
                    return answer
"""
EDITS = (("lookup", INTRO, POLITE), ("service", ANCHOR, SERVICE + ANCHOR),
         ("variants", POLITE, MORE), ("variants-direct", INTRO, MORE),
         ("recovery", RECOVERY_ANCHOR, RECOVERY))

# Use a fixed suite in a fresh interpreter with the staged engine first on sys.path.
SUITE = """
import sys, unittest
sys.path.insert(0, sys.argv[1])
from selfqa_feedback_loop import offline
from pathlib import Path
with offline():
    import conversation_engine
    if Path(conversation_engine.__file__).resolve() != Path(sys.argv[1]) / 'conversation_engine.py':
        raise SystemExit(2)
    suite = unittest.TestSuite()
    for name in ('learning_recheck', 'answer_recovery', 'festival_question', 'festival_route', 'food_audience',
                 'geography_overlap', 'national_topics', 'practical_context'):
        suite.addTests(unittest.defaultTestLoader.discover('tests', 'test_hdvia_automation_'+name+'.py'))
    result = unittest.TextTestRunner().run(suite)
    if result.testsRun < 22 or result.skipped or not result.wasSuccessful():
        raise SystemExit(3)
"""


def regression(source):
    with tempfile.TemporaryDirectory() as tmp:
        (Path(tmp) / ENGINE).write_text(source, encoding="utf8")
        result = subprocess.run([sys.executable, "-B", "-S", "-c", SUITE, tmp],
                                cwd=ROOT, capture_output=True, timeout=180)
        return result.returncode == 0


def enabled():
    return os.getenv("HDVIA_AUTOMATION_STOP") == "0" and not any(
        os.path.lexists(path / "STOP") for path in (ROOT, Path.cwd(), ROOT.parent))


def measure(source, raw):
    with tempfile.TemporaryDirectory() as tmp:
        (Path(tmp) / ENGINE).write_text(source, encoding="utf8")
        child = subprocess.run([sys.executable, "-B", "-S", "-c",
                                "import sys; sys.path.insert(0, sys.argv[1]); "
                                "import learning_repair as lr, json; "
                                "print(json.dumps(lr.evaluate(json.load(sys.stdin))))", tmp],
                               cwd=ROOT, input=raw, capture_output=True, timeout=180, check=True)
        return json.loads(child.stdout)


def evaluate(rows):
    from unittest.mock import patch
    from selfqa_feedback_loop import offline
    from knowledge_ledger import PostgresKnowledgeLedger
    from knowledge_claims import has_public_evidence
    from conversation_engine import ConversationIntelligenceEngine
    from learning_recheck import traceable
    records = [PostgresKnowledgeLedger._record((r["claim_id"], int(r["revision"]), r["payload"]))
               for r in rows]
    if len({x["knowledge_id"] for x in records}) != len(records):
        raise ValueError("Duplicate claim")
    checks = {}
    with offline(), patch.dict(os.environ, VERCEL_ENV="production", HDVIA_PRODUCTION_LEDGER_READ="1"), patch(
            "production_knowledge_reader.production_snapshot", return_value=tuple(map(json.dumps, records))):
        engine = ConversationIntelligenceEngine()

        def ask(q):
            if not enabled():
                raise SystemExit("STOP")
            return engine.answer(q, allow_inline_research=False)

        for i, x in enumerate(records):
            q = x.get("question", "")
            if not (x.get("origin_candidate_ids") and x.get("publication_authorized") is True
                    and x.get("publication_status") == "APPROVED_FOR_PUBLICATION"
                    and q.startswith("Giới thiệu về ") and has_public_evidence(x)):
                continue
            title = q[14:].strip(" .?!")
            if not title:
                continue
            for j, text in enumerate((q, "Kể về "+title, "Cho tôi biết về "+title+"?",
                                      "Cho mình biết về "+title+"?",
                                      "Bạn giới thiệu về "+title+" được không?",
                                      "Nói cho tôi về "+title, "Kể cho tôi về "+title+"?",
                                      "Tôi muốn tìm hiểu về "+title,
                                      "Bạn có thể kể cho mình về "+title+" được không?",
                                      "Mình muốn biết thêm về "+title,
                                      "Chia sẻ đôi nét về "+title+" nhé",
                                      "Nói cho em một chút về "+title+" nha")):
                checks[f"lookup/{i}/{j}"] = traceable(ask(text), x)
            for label, field, intent in (("price", "Giá vé", "PRICE"), ("hours", "Giờ mở cửa", "OPENING_HOURS")):
                result = ask(f"{field} {title} hôm nay?")
                answer = result.get("answer", "")
                leak = x["value"] in answer or any(x["knowledge_id"] in e.get("claim_ids", [])
                                                   for e in result.get("knowledge_evidence", []))
                checks[f"{label}/{i}"] = not leak and bool(answer.strip())
                if result.get("data_status") == "UNKNOWN":
                    checks[f"{label}/{i}"] &= "chưa" in answer.casefold()
                # Preserve live answers and require a meaningful response to a repaired misroute.
                if result.get("data_status") == "VERIFIED" or result.get("sources") and not leak:
                    stable = [result.get(k) for k in ("answer", "intent", "knowledge_evidence", "sources")]
                    checks[f"live/{label}/{i}"] = hashlib.sha256(json.dumps(stable, sort_keys=True).encode()).hexdigest()
                checks[f"intent/{label}/{i}"] = result.get("intent") in (intent, "CURRENT_STATUS")
            for j, text in enumerate(("Giá vé và giờ mở cửa "+title+" hôm nay?",
                                      "Bạn có thể kể về giá vé "+title+" được không?",
                                      "Mình muốn biết thêm về "+title+" hôm nay",
                                      "So sánh "+title+" với địa điểm khác", "Lịch sử "+title)):
                r = ask(text)
                stable = [r.get(k) for k in ("intent", "data_status", "answer", "knowledge_evidence")]
                checks[f"control/{i}/{j}"] = hashlib.sha256(json.dumps(stable, sort_keys=True).encode()).hexdigest()
    return checks


def improves(before, after):
    if before.keys() != after.keys() or sum(k.startswith("lookup/") for k in before) < 10:
        return False
    gains = []
    for key, old in before.items():
        if type(old) is type(after[key]) and old == after[key]:
            continue
        if old is not False or after[key] is not True:
            return False
        gains.append(key)
    for key in gains:
        if key.startswith(("price/", "hours/")) and after.get("intent/"+key) is not True:
            return False
    return any(key.startswith(("lookup/", "price/", "hours/")) for key in gains)


def report(stage, checks):
    print(stage, {name: [sum(v is True for k,v in checks.items() if k.startswith(name+"/")),
                         sum(k.startswith(name+"/") for k in checks)]
                  for name in ("lookup", "price", "hours", "intent")}, file=sys.stderr)


def propose(source, raw):
    if not enabled():
        return ""
    best = measure(source, raw)
    report("baseline", best)
    candidate = source
    for name, anchor, replacement in EDITS:
        if not enabled():
            return ""
        if name == "recovery" and not (ROOT / "answer_recovery.py").is_file():
            continue
        if name == "service" and SERVICE in candidate:
            continue
        if candidate.count(anchor) != 1 or replacement in candidate:
            continue
        trial = candidate.replace(anchor, replacement)
        result = measure(trial, raw)
        report(name, result)
        if improves(best, result):
            candidate, best = trial, result
    if candidate == source or not enabled() or measure(candidate, raw) != best or not enabled():
        return ""
    if not regression(candidate) or not enabled():
        print("HOLD_REGRESSION_OR_STOP", file=sys.stderr)
        return ""
    print("REVIEW_REQUIRED", hashlib.sha256(source.encode()).hexdigest(), file=sys.stderr)
    return "".join(difflib.unified_diff(source.splitlines(True), candidate.splitlines(True),
                                        "a/"+ENGINE, "b/"+ENGINE))


if __name__ == "__main__":
    if not enabled():
        raise SystemExit("STOP")
    sys.stdout.write(propose((ROOT / ENGINE).read_text(encoding="utf8"), sys.stdin.buffer.read()))
