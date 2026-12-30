"""Deterministic, bounded question generation, evidence inference and confidence.

This module accepts trusted premise rows only from the independent audit. No
execution path supplies an approval or a grade to the release calculation.
"""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
import unicodedata

from qa.detail_inference import detail_checks
from qa.temporal_reasoning import temporal_checks, temporal_fields
from qa.independent_requirements_vi import OFF, fold, read_question

VERDICTS = ("ENTAILED", "CONTRADICTED", "UNKNOWN")
MODEL = "vi-claims-1"
LIMIT = 64
PROFILE = Path(__file__).with_name("review_calibration.json")


def _profile():
    try:
        data = json.loads(PROFILE.read_text("utf-8"))
        if (data["version"] != MODEL or data["origin"] != "synthetic"
                or not re.fullmatch(r"[a-f0-9]{64}", data["set_sha256"])):
            return {}
        for key, pair in data["bins"].items():
            if (len(pair) != 2 or any(type(n) is not int for n in pair)
                    or not 0 <= pair[0] <= pair[1] <= 100000):
                return {}
        return data
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {}


_PROFILE = _profile()


def field_names(query):
    fields, extra = set(read_question(query)), set(temporal_fields(query))
    # Exclusions have already been resolved by the scope reader. Never add
    # fields back from the secondary extractor across an opt-out boundary.
    if re.search(r"\b(?:" + OFF + r")\b", fold(query)):
        extra.clear()
    # A request for a historical timeline is not itself a formation-date question.
    if re.search(r"\b(?:các|những|nhiều) (?:dấu )?mốc thời gian\b", query, re.I):
        if not re.search(r"\b(?:năm nào|khi nào|ngày nào|bao giờ|năm thành lập)\b", query, re.I):
            extra.discard("foundation_date")
    return sorted(fields | extra)


def bin_name(field, verdict):
    kind = "TIME" if field.endswith("_date") else "DETAIL"
    return kind + "/" + verdict


def confidence(field, verdict, profile=None):
    """Reliability for the predicted class on the frozen *synthetic* set.

    Laplace smoothing with one correct and one incorrect pseudo-observation.
    A sparse or missing bin is uncalibrated; no score is inferred from it.
    """
    cfg = _PROFILE if profile is None else profile
    correct, n = cfg.get("bins", {}).get(bin_name(field, verdict), [0, 0])
    return {"calibration_n": n, "synthetic_reliability": round((correct+1)/(n+2), 5)
            if n >= 5 else None}


def probe_fields(query, fields, answer, rows):
    """Answer each generated probe twice, from the source and the delivered text.

    Scope protections for a list apply to the full query. Keep only hashes of
    generated probes and controlled reason codes in the durable QA record.
    """
    if not fields:
        return []
    if (len(query) > 4096 or len(answer) > 32000 or len(rows) > 16
            or sum(len(row["fact"]) for row in rows) > 64000):
        return [dict(field=f, verdict="UNKNOWN", reason="SCOPE_LIMIT", questions=0)
                for f in sorted(set(fields))]
    results = (temporal_checks(query, fields, answer, rows)
               + detail_checks(query, fields, answer, rows))
    combined = []
    for field in sorted(set(fields)):
        group = [item for item in results if item["field"] == field]
        votes = {item["verdict"] for item in group}
        verdict = ("CONTRADICTED" if "CONTRADICTED" in votes else
                   "ENTAILED" if votes == {"ENTAILED"} and len(group) <= LIMIT else "UNKNOWN")
        why = sorted(set(p["reason"] for p in group if p["verdict"] == verdict))
        probes = [sha256(item["question"].encode("utf-8")).hexdigest() for item in group[:LIMIT]]
        combined.append(dict(field=field, verdict=verdict, reason=why[0] if why else "INCOMPLETE_CHECK",
                             questions=len(probes), question_hashes=probes,
                             **confidence(field, verdict)))
    return combined


def _norm(value):
    return " ".join(unicodedata.normalize("NFC", value).casefold().split()).strip(". ")


def premise_check(fact, answer):
    """An exact passage can be negated by its immediate context.

    Do not infer semantic equivalence from overlap alone. A contradiction
    requires the same complete proposition with reversed polarity.
    """
    premise = _norm(fact)
    text = _norm(answer)
    if not premise or not text or len(premise) > 16000 or len(text) > 32000:
        return "UNKNOWN"
    prefix = r"(?:không đúng (?:là|rằng)|không phải (?:là|rằng)|sai khi (?:nói|cho) rằng|phủ nhận rằng)"
    if re.search(r"\b" + prefix + r"\s*[:“\"]?\s*" + re.escape(premise) + r"(?!\w)", text):
        return "CONTRADICTED"
    # Compare full independent clauses. Never fold chùa into chưa.
    for part in re.split(r"(?<=[.!?])\s+|\n", text):
        clause = part.rsplit(": ", 1)[-1].strip(" •.")
        if not re.search(r"\b(?:không|chưa) (?:chỉ|những|rõ|chắc)\b", clause):
            positive = re.sub(r"\b(?:không|chưa) ", "", clause, count=1)
            if clause != positive and positive == premise:
                return "CONTRADICTED"
    return "ENTAILED" if re.search(r"(?<!\w)" + re.escape(premise) + r"(?!\w)", text) else "UNKNOWN"


def check_claims(query, fields, answer, rows):
    checks = probe_fields(query, fields, answer, rows)
    verdicts = Counter(item["verdict"] for item in checks)
    literal = Counter(premise_check(row["fact"], answer) for row in rows)
    return dict(model=MODEL, checks=checks, generated=sum(item["questions"] for item in checks),
                calibration_set=_PROFILE.get("set_sha256"),
                fields={k: verdicts[k] for k in VERDICTS},
                passages={k: literal[k] for k in VERDICTS})
