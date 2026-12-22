import os
import unittest
from unittest.mock import patch


class RoutingWatch(unittest.TestCase):
    def test_stop_and_bounds(self):
        from qa.hdvia_routing_watch import audit
        with patch.dict(os.environ, HDVIA_AUTOMATION_STOP="1"):
            with self.assertRaises(SystemExit):
                audit(0)
        with patch.dict(os.environ, HDVIA_AUTOMATION_STOP="0"):
            for k in (-1, 4000):
                with self.assertRaises(ValueError):
                    audit(k)

    @patch.dict(os.environ, HDVIA_AUTOMATION_STOP="0")
    def test_rotation_and_population(self):
        from qa.hdvia_routing_watch import geo, themes, TRACKS, prompt
        self.assertEqual(len(set(e for _, e in geo)), 34)
        self.assertEqual(len(themes) + len(TRACKS), 331)
        for k in (0, 137, 3999):
            for i, (_, eid) in enumerate(geo):
                question, first, second, topic = prompt(k, 310, i)
                self.assertEqual(eid, first)
                self.assertNotEqual(first, second)
                self.assertIn(geo[i][0], question)
                self.assertEqual(topic, "topic:26")
