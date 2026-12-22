import os
import unittest
from unittest.mock import patch
from qa import project180 as curriculum


class OfflineBoundary(unittest.TestCase):
    def test_practice_plans_are_not_authorized_for_publication(self):
        eid = next(curriculum.places())[1]
        with patch.dict(os.environ, HDVIA_AUTOMATION_STOP="0"), \
                patch.object(curriculum, "ConversationIntelligenceEngine") as engine, \
                patch.object(curriculum, "ResearchBrain") as brain:
            engine.return_value.answer.return_value = {"answer": "unverified"}
            brain.return_value.plan.return_value = []
            rows = curriculum.run(0, selected={eid})
            self.assertEqual(len(rows), 25)
            for call in engine.return_value.answer.call_args_list:
                self.assertIs(call.kwargs["allow_inline_research"], False)
            tasks = list(brain.return_value.plan.call_args.args[0])
            self.assertEqual(len(tasks), 9)
            self.assertTrue(all(t["publication_authorized"] is False for t in tasks))
            self.assertNotIn("TRACE", [r[-1] for r in rows])
