import unittest

from agent import AgentPermissionError
from marketing_agents import PAGE_ID, dispatch, facebook_draft, page_input, register, tool


class TestMarketingTools(unittest.TestCase):
    def setUp(self):
        self.registry = register(lambda role, data: {"role": role}, lambda data: {"role": "social"})

    def test_separate_permissions(self):
        self.assertEqual(len(self.registry.names()), 10)
        with self.assertRaises(AgentPermissionError):
            dispatch(self.registry, 20, {}, allowed={"weather.summary", tool(14)})
        with self.assertRaises(AgentPermissionError):
            facebook_draft(self.registry, {}, allowed={tool(20)})

    def test_no_spend(self):
        for value in [1, True, -1, "0"]:
            with self.assertRaises(ValueError):
                dispatch(self.registry, 12, {"spend_vnd": value}, allowed={tool(12)})

    def test_graph_page_identity(self):
        self.assertEqual(PAGE_ID, "1616406891547198")
        with self.assertRaises(ValueError):
            page_input(self.registry, "61598598650222", "metrics", {}, allowed={tool(18)})

    def test_page(self):
        for page, kind, data in [("other", "metrics", {}), (PAGE_ID, "feedback", {}),
                                 (PAGE_ID, "feedback", {"anonymized": 1})]:
            with self.assertRaises(ValueError):
                page_input(self.registry, page, kind, data, allowed={tool(17), tool(18)})
        for kind, n in [("feedback", 17), ("metrics", 18)]:
            result = page_input(self.registry, PAGE_ID, kind, {"anonymized": True}, allowed={tool(n)})
            self.assertEqual(result["number"], n)
            self.assertFalse(result["publication_authorized"])
