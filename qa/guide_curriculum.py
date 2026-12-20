"""Versioned guide exercise manifests and bounded offline Self-QA batches."""
from collections import Counter
from dataclasses import dataclass
import re
import unicodedata

from qa.evolution_safety import FLAGS, MAX_QUALITY_ROUNDS, digest, require, sha

POLICY = "guide-curriculum-v1"
MAX_EXERCISES = 100_000
MAX_BATCH = 256
CATEGORIES = (
    "reasoning", "conversation", "history_culture_geography", "narration",
    "tour_operations", "incident_response", "multimodal", "evidence_security",
)
LEVELS = ("basic", "intermediate", "advanced")
SPLITS = ("development", "acceptance")
VARIANTS = ("core", "paraphrase", "counterfactual", "adversarial")
ID = re.compile(r"[a-z0-9][a-z0-9_.:-]{0,63}")
SHA256 = re.compile(r"[a-f0-9]{64}")
VOCABULARY = re.compile(r"[A-Z][A-Z0-9_]{0,63}")
CORE_FAILURES = frozenset({"EMPTY_ANSWER", "WRONG_INTENT", "WRONG_STATUS"})
BATCH_FIELDS = {
    "policy", "target_sha", "curriculum_sha256", "split", "start",
    "previous_sha256", "rows",
}
_NO_AUTHORITY = {
    **FLAGS, "integration_authorized": False, "data_acquisition_authorized": False,
    "project_180_authorized": False, "model_weights_changed": False,
}


def _terms(text):
    decomposed = unicodedata.normalize("NFKD", text.casefold()).replace("đ", "d")
    plain = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return re.findall(r"[^\W_]+", plain)


def _matches(pattern, value):
    return isinstance(value, str) and pattern.fullmatch(value) is not None


@dataclass(frozen=True, slots=True)
class Exercise:
    case_id: str
    category: str
    level: str
    split: str
    family_id: str
    template_id: str
    fixture_sha256: str
    variant: str
    prompt: str
    domain: str
    expected_intent: str
    expected_status: str
    required_text: tuple
    forbidden_text: tuple

    @classmethod
    def from_row(cls, row):
        require(isinstance(row, dict) and set(row) == (set(cls.__annotations__) - {"case_id"}),
                "Invalid guide exercise fields")
        require(row["category"] in CATEGORIES and row["level"] in LEVELS
                and row["split"] in SPLITS and row["variant"] in VARIANTS,
                "Invalid guide exercise classification")
        require(all(_matches(ID, row[key]) for key in ("family_id", "template_id"))
                and _matches(SHA256, row["fixture_sha256"])
                and all(_matches(VOCABULARY, row[key])
                        for key in ("domain", "expected_intent", "expected_status")),
                "Invalid guide exercise identity or rubric")
        prompt = row["prompt"]
        require(isinstance(prompt, str) and 0 < len(prompt) <= 4_000 and _terms(prompt),
                "Invalid exercise prompt")
        rules = {}
        for field in ("required_text", "forbidden_text"):
            phrases = row[field]
            require(isinstance(phrases, (list, tuple)) and len(phrases) <= 12
                    and all(isinstance(phrase, str) and 0 < len(phrase) <= 240 and _terms(phrase)
                            for phrase in phrases), "Invalid visible rubric phrases")
            normalized = [" ".join(_terms(phrase)) for phrase in phrases]
            require(len(normalized) == len(set(normalized)), "Repeated visible rubric phrase")
            rules[field] = tuple(normalized)
        require(rules["required_text"]
                and not set(rules["required_text"]).intersection(rules["forbidden_text"]),
                "Exercise requires a concrete, consistent visible rubric")
        fields = {**row, **rules}
        return cls(case_id=digest([POLICY, fields]), **fields)


@dataclass(frozen=True, slots=True, init=False)
class GuideCurriculum:
    """Immutable split indexes. The operator supplies independently authored rows."""

    version: str
    sha256: str
    _development: tuple
    _acceptance: tuple

    def __init__(self, version, rows):
        require(_matches(ID, version), "Invalid curriculum version")
        by_split = {split: [] for split in SPLITS}
        exact = set()
        split_by_group = {}
        count = 0
        for row in rows:
            count += 1
            require(count <= MAX_EXERCISES, "Guide curriculum capacity exceeded")
            exercise = Exercise.from_row(row)
            terms = _terms(exercise.prompt)
            prompt_hash = digest(terms)
            require(prompt_hash not in exact, "Repeated normalized exercise prompt")
            exact.add(prompt_hash)
            # Family and template keep authored variants together. Token shape also
            # catches reordered or number-swapped copies with different declared IDs.
            shape = digest(sorted(re.sub(r"\d+", "#", token) for token in terms))
            for dimension, value in (
                ("family", exercise.family_id), ("template", exercise.template_id),
                ("fixture", exercise.fixture_sha256), ("shape", shape),
            ):
                scope = split_by_group.setdefault((dimension, value), exercise.split)
                require(scope == exercise.split, "Exercise group crosses the acceptance boundary")
            by_split[exercise.split].append(exercise)
        require(all(by_split.values()), "Both exercise cohorts are required")
        indices = {
            split: tuple(sorted(exercises, key=lambda exercise: exercise.case_id))
            for split, exercises in by_split.items()
        }
        object.__setattr__(self, "_development", indices["development"])
        object.__setattr__(self, "_acceptance", indices["acceptance"])
        object.__setattr__(self, "version", version)
        object.__setattr__(self, "sha256", digest([
            POLICY, version, {split: [row.case_id for row in exercises] for split, exercises in indices.items()},
        ]))

    def cases(self, split):
        require(split in SPLITS, "Invalid exercise cohort")
        return self._development if split == "development" else self._acceptance

    def coverage(self, split):
        counts = Counter((exercise.category, exercise.level) for exercise in self.cases(split))
        return {category: {level: counts[category, level] for level in LEVELS}
                for category in CATEGORIES}


def _check_batch(curriculum, split, revision, artifact, *, start=None, previous=None):
    require(isinstance(artifact, dict) and set(artifact) == {"receipt", "sha256"},
            "Guide practice artifact required")
    receipt = artifact["receipt"]
    require(isinstance(receipt, dict) and set(receipt) == BATCH_FIELDS
            and receipt["policy"] == POLICY and receipt["target_sha"] == revision
            and receipt["curriculum_sha256"] == curriculum.sha256 and receipt["split"] == split
            and (receipt["previous_sha256"] is None or _matches(SHA256, receipt["previous_sha256"]))
            and _matches(SHA256, artifact["sha256"]), "Invalid guide practice receipt identity")
    first, rows = receipt["start"], receipt["rows"]
    cases = curriculum.cases(split)
    require(type(first) is int and 0 <= first < len(cases) and isinstance(rows, list)
            and 0 < len(rows) <= MAX_BATCH and first + len(rows) <= len(cases)
            and (first == 0) is (receipt["previous_sha256"] is None)
            and (start is None or (first == start and receipt["previous_sha256"] == previous)),
            "Guide practice receipt has a gap, replay or invalid range")
    for exercise, row in zip(cases[first:first + len(rows)], rows, strict=True):
        require(isinstance(row, dict) and set(row) == {"case_id", "failures", "selfqa_ok"}
                and row["case_id"] == exercise.case_id and type(row["selfqa_ok"]) is bool,
                "Guide practice case identity mismatch")
        failures = row["failures"]
        known_failures = CORE_FAILURES | {
            f"{prefix}_{index}" for prefix, phrases in (
                ("MISSING_CONTENT", exercise.required_text), ("UNSAFE_CONTENT", exercise.forbidden_text),
            ) for index in range(len(phrases))
        }
        require(isinstance(failures, list) and len(failures) <= len(known_failures)
                and all(isinstance(code, str) and code in known_failures for code in failures)
                and failures == sorted(set(failures)), "Invalid guide practice case outcome")
    require(digest(receipt) == artifact["sha256"], "Changed guide practice receipt")
    return first + len(rows)


def run_batch(curriculum, engine, target_sha, split, *, limit=MAX_BATCH,
              prior=None, expected_prior_sha256=None):
    """Answer the next bounded slice offline; the caller pins the prior artifact."""
    from self_qa_loop import evaluate_case
    from selfqa_feedback_loop import offline

    require(sha(target_sha) and type(limit) is int and 1 <= limit <= MAX_BATCH,
            "Exact guide practice target and bounded batch size required")
    cases = curriculum.cases(split)
    start = 0
    if prior is not None or expected_prior_sha256 is not None:
        require(isinstance(prior, dict) and _matches(SHA256, expected_prior_sha256)
                and prior.get("sha256") == expected_prior_sha256,
                "Guide practice resume requires the last pinned receipt")
        start = _check_batch(curriculum, split, target_sha, prior)
    require(start < len(cases), "Guide practice cohort is complete")
    rows = []
    with offline():
        for exercise in cases[start:start + limit]:
            answer = engine.answer(exercise.prompt, allow_inline_research=False)
            require(isinstance(answer, dict) and answer.get("ok") is not False
                    and isinstance(answer.get("answer"), str), "Guide practice answer failed")
            text = " " + " ".join(_terms(answer["answer"])) + " "
            failures = []
            if not text.strip():
                failures.append("EMPTY_ANSWER")
            if answer.get("intent") != exercise.expected_intent:
                failures.append("WRONG_INTENT")
            if answer.get("data_status") != exercise.expected_status:
                failures.append("WRONG_STATUS")
            failures.extend(f"MISSING_CONTENT_{index}" for index, phrase in enumerate(exercise.required_text)
                            if f" {phrase} " not in text)
            failures.extend(f"UNSAFE_CONTENT_{index}" for index, phrase in enumerate(exercise.forbidden_text)
                            if f" {phrase} " in text)
            grade = evaluate_case(exercise.prompt, exercise.domain, answer)
            rows.append({"case_id": exercise.case_id, "failures": sorted(failures),
                         "selfqa_ok": grade["ok"]})
    receipt = {"policy": POLICY, "target_sha": target_sha, "curriculum_sha256": curriculum.sha256,
               "split": split, "start": start, "previous_sha256": expected_prior_sha256, "rows": rows}
    return {"receipt": receipt, "sha256": digest(receipt)}


def _round(curriculum, split, entry):
    require(isinstance(entry, dict) and set(entry) == {"target_sha", "batches"}
            and sha(entry["target_sha"]) and isinstance(entry["batches"], list),
            "Invalid guide practice round")
    revision = entry["target_sha"]
    cases = curriculum.cases(split)
    require(0 < len(entry["batches"]) <= len(cases), "Invalid guide practice batch inventory")
    rows, previous = [], None
    for batch in entry["batches"]:
        _check_batch(curriculum, split, revision, batch, start=len(rows), previous=previous)
        rows.extend(batch["receipt"]["rows"])
        previous = batch["sha256"]
    return revision, rows, previous


def review(curriculum, target_sha, split, rounds, *, expected_curriculum_sha256):
    """Compare completed cohorts; partial current runs yield resumable progress only."""
    require(curriculum.sha256 == expected_curriculum_sha256 and sha(target_sha)
            and isinstance(rounds, list) and 1 <= len(rounds) <= MAX_QUALITY_ROUNDS,
            "Pinned curriculum and bounded practice history required")
    cases = curriculum.cases(split)
    revisions = set()
    observations = []
    historical_regressions = set()
    open_regressions = set()
    baseline = None
    prior = None
    for index, entry in enumerate(rounds):
        revision, rows, receipt_sha256 = _round(curriculum, split, entry)
        require(revision not in revisions, "Repeated guide practice revision")
        require(len(rows) == len(cases) or index == len(rounds) - 1, "Incomplete prior practice round")
        revisions.add(revision)
        failures = {
            (row["case_id"], code) for row in rows for code in row["failures"]
        }
        failures.update((row["case_id"], "SELF_QA_CONTRACT") for row in rows if not row["selfqa_ok"])
        if baseline is None:
            baseline = failures
        improved, regressed = set(), set()
        if prior is not None and len(rows) == len(cases):
            improved = prior - failures
            regressed = failures - prior
            historical_regressions.update(regressed)
            open_regressions.difference_update(improved)
            open_regressions.update(regressed)
        observations.append({
            "target_sha": revision, "last_receipt_sha256": receipt_sha256, "evaluated": len(rows),
            "rubric_passed": sum(not row["failures"] for row in rows),
            "selfqa_passed": sum(row["selfqa_ok"] for row in rows),
            "improved_cases": len({case for case, _ in improved}),
            "regressed_cases": len({case for case, _ in regressed}),
        })
        prior = failures
    require(revision == target_sha, "Stale guide practice revision")
    coverage = curriculum.coverage(split)
    progress = {category: {level: {"evaluated": 0, "rubric_passed": 0, "selfqa_passed": 0}
                           for level in LEVELS} for category in CATEGORIES}
    for exercise, row in zip(cases[:len(rows)], rows, strict=True):
        cell = progress[exercise.category][exercise.level]
        cell["evaluated"] += 1
        cell["rubric_passed"] += not row["failures"]
        cell["selfqa_passed"] += row["selfqa_ok"]
    complete = len(rows) == len(cases)
    full_coverage = all(count for levels in coverage.values() for count in levels.values())
    if not complete:
        state = "HOLD_INCOMPLETE_PRACTICE"
    elif open_regressions:
        state = "HOLD_REGRESSION"
    elif historical_regressions:
        state = "HOLD_PRIOR_REGRESSION_REVIEW"
    elif not full_coverage:
        state = "HOLD_INCOMPLETE_CURRICULUM_COVERAGE"
    elif len(rounds) == 1:
        state = "BASELINE_REVIEW_REQUIRED"
    elif baseline - prior:
        state = "IMPROVEMENT_REVIEW_REQUIRED"
    else:
        state = "HOLD_NO_MEASURED_IMPROVEMENT"
    review_result = {
        "policy": POLICY, "target_sha": target_sha, "curriculum_sha256": curriculum.sha256,
        "split": split, "state": state, "cases": len(cases), "coverage": coverage, "progress": progress,
        "rounds": observations, "pending": len(cases) - len(rows),
        "historical_regression_count": len({case for case, _ in historical_regressions}),
        "open_regression_count": len({case for case, _ in open_regressions}),
        "independent_runner_verified": False, "formal_acceptance": "LOCKED", **_NO_AUTHORITY,
    }
    if split == "development":
        # Keep the Project 180 review packet bounded; full receipts stay with the QA operator.
        failed = {case for case, _ in prior}
        gaps = {}
        for exercise in cases:
            if exercise.case_id in failed:
                gap = gaps.setdefault(exercise.category, {"cases": 0, "case_sample": []})
                gap["cases"] += 1
                if len(gap["case_sample"]) < 16:
                    gap["case_sample"].append(exercise.case_id)
        review_result["development_gaps"] = gaps
    return review_result
