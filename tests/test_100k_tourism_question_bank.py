from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from data.tourism_question_bank_100k import (
    EXPECTED_COUNT,
    DOMAIN_COUNT,
    DOMAINS,
    build,
    corpus_sha256,
)

LOCKED_VERSION = "100K-TOURISM-QUESTIONS-LOCKED-1.0"


def test_100k_tourism_questions_are_unique_and_cover_all_domains():
    rows = build(EXPECTED_COUNT)

    assert len(rows) == 100_000
    assert EXPECTED_COUNT == 100_000
    assert len({r["question_id"] for r in rows}) == 100_000
    assert len({r["question"].casefold() for r in rows}) == 100_000
    assert len({r["domain"] for r in rows}) == DOMAIN_COUNT == 50
    assert set(r["domain"] for r in rows) == set(DOMAINS)

    # Every combination of 50 domains x 20 contexts x 10 intents x 10
    # perspectives is represented exactly once.
    combos = {(r["domain"], r["context"], r["intent"], r["perspective"]) for r in rows}
    assert len(combos) == 100_000


def test_100k_tourism_question_bank_is_deterministic():
    first = corpus_sha256(100_000)
    second = corpus_sha256(100_000)
    assert first == second
    assert LOCKED_VERSION.startswith("100K-TOURISM-QUESTIONS-LOCKED")


def test_100k_tourism_question_bank_has_no_blank_fields():
    for row in build(100_000):
        assert all(str(row[k]).strip() for k in ("question_id", "domain", "context", "intent", "perspective", "question"))
