import xml.etree.ElementTree as ET

import pytest

from qa.phase1_regression import ROOT, PG, history, matches, partition


def test_contexts_are_disjoint_even_in_one_module():
    pg = next(iter(PG)) + "::test_db"
    clean, old = "tests/a.py::test_empty", "tests/a.py::test_seeded"
    assert partition([clean, old, pg], [old], 2) == {
        "clean-0": [clean], "history": [old], "postgres": [pg]}
    for invalid in ([pg], [old, old], ["missing"], []):
        with pytest.raises(ValueError):
            partition([clean, old, pg], invalid, 2)


def test_replay_refuses_checkout():
    with pytest.raises(ValueError, match="checkout"):
        history(ROOT)


def test_duplicate_receipt_cannot_mask_missing_test():
    ids = ["tests/a.py::Test::test_x[a/b]", "tests/a.py::Test::test_y"]
    x, y = [ET.Element("testcase", classname="tests.a.Test", name=name)
            for name in ("test_x[a/b]", "test_y")]
    assert matches(ids, [y, x])
    assert not matches(ids, [x, x])
