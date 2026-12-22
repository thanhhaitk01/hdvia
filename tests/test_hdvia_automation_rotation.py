import json
from pathlib import Path
import unittest
from unittest.mock import Mock
from urllib.error import HTTPError

from qa.free_source_rotation import cycle, parse, topics, URL


class Rotation(unittest.TestCase):
    def test_resume_and_wrap(self):
        catalog = Path(__file__).resolve().parents[1] / "data/province_catalog_2026.json"
        items = topics(json.loads(catalog.read_text(encoding="utf8")))
        self.assertEqual(len(set(items)), 143)
        state = None
        fetch = Mock(return_value=[12])
        for index in range(144):
            state, label = cycle(json.loads(json.dumps(state)), items, index*1800, fetch)
            self.assertEqual(label, "UNCHANGED" if index == 143 else "REVIEW")
        self.assertEqual(state["cursor"], 1)
        self.assertEqual(state["published"], 0)
        self.assertEqual(len(state["pages"]), 143)
        self.assertEqual(fetch.call_count, 144)
        with self.assertRaises(ValueError):
            cycle(state, items[::-1], 999999, fetch)

    def test_hold_on_rate_limit_or_denial(self):
        for code, result in [(429, "COOLDOWN"),(403, "BLOCKED")]:
            fetch = Mock(side_effect=HTTPError(URL, code, "", {"Retry-After":"8000"}, None))
            state, status = cycle(None, ["Huế"], 0, fetch)
            self.assertEqual(status, "SOURCE_HOLD")
            self.assertEqual(cycle(state, ["Huế"], 7999, fetch)[1], result)
            self.assertEqual(fetch.call_count, 1)
            self.assertFalse(state["pages"])

    def test_only_public_numeric_page_ids(self):
        rows = [{"ns":0,"pageid":12,"snippet":"ignored"}, {"ns":1,"pageid":3},
                {"ns":0,"pageid":True}]
        self.assertEqual(parse({"query":{"search":rows}}), [12])
        with self.assertRaises(ValueError):
            parse({"error":{"code":"maxlag"}})
