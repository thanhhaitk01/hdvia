import unittest
from language_core import response_plan
class FocusIntegration(unittest.TestCase):
    def test_focus_is_advisory(self):
        p=response_plan('Chi tiết kiến trúc nào dễ bị hiểu sai?', 'ARCHITECTURE')
        self.assertEqual(p['intent'],'ARCHITECTURE')
        self.assertEqual(p['question_focus']['focus'],'MISCONCEPTION')
        self.assertFalse(p['publication_authorized'])
