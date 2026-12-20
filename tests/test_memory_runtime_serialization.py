"""Same-host regression checks; not a distributed DB or live Internet test."""
import json
import multiprocessing
import tempfile
import unittest
from pathlib import Path
from memory_brain import MemoryBrain


def _write_batch(root, prefix, gate):
    memory = MemoryBrain(root, runtime_root=root)
    gate.wait(timeout=10)
    for i in range(12):
        memory.remember_task({'task_id': f'{prefix}-{i}', 'publication_policy': 'REVIEW_REQUIRED'})


class MemoryRuntimeSerialization(unittest.TestCase):
    def test_two_stale_instances_preserve_disjoint_tasks_and_claims(self):
        with tempfile.TemporaryDirectory() as root:
            a = MemoryBrain(root, runtime_root=root)
            b = MemoryBrain(root, runtime_root=root)
            a.remember_task({'task_id': 'first'})
            b.remember_task({'task_id': 'second'})
            a.remember_claim('dst:test', 'question', 'candidate a', source='fixture', confidence=.5)
            b.remember_claim('dst:test', 'question', 'candidate b', source='fixture', confidence=.5)
            snapshot = a.refresh()
            self.assertEqual(set(snapshot['tasks']), {'first', 'second'})
            history, = snapshot['claims'].values()
            self.assertEqual([r['answer'] for r in history], ['candidate a', 'candidate b'])
            self.assertTrue(all(r['status'] == 'CANDIDATE' for r in history))

    def test_parallel_processes_share_one_file(self):
        with tempfile.TemporaryDirectory() as root:
            ctx = multiprocessing.get_context('spawn')
            gate = ctx.Barrier(4)
            workers = [ctx.Process(target=_write_batch, args=(root, str(i), gate)) for i in range(4)]
            for worker in workers: worker.start()
            try:
                for worker in workers:
                    worker.join(20)
                    self.assertEqual(worker.exitcode, 0)
            finally:
                for worker in workers:
                    if worker.is_alive(): worker.terminate(); worker.join()
            state = MemoryBrain(root, runtime_root=root).data
            self.assertEqual(len(state['tasks']), 48)
            self.assertTrue(all(t['publication_policy'] == 'REVIEW_REQUIRED' for t in state['tasks'].values()))

    def test_empty_foundation_research_stores_can_start_without_packaged_history(self):
        from unittest.mock import patch
        import os
        from research_completion_ledger import ResearchCompletionLedger
        from research_evidence_ledger import ResearchEvidenceLedger
        from autonomous_learning_memory import AutonomousLearningMemory
        with tempfile.TemporaryDirectory() as root, patch.dict(os.environ, {
                "HDVIA_TASK_CHECKPOINT_BACKEND": "file",
                "HDVIA_KNOWLEDGE_LEDGER_BACKEND": "file"}):
            memory = MemoryBrain(root, runtime_root=root)
            self.assertEqual(memory.data["tasks"], {})
            self.assertEqual(memory.data["claims"], {})
            task = {"task_id": "r:clean-foundation", "entity_id": "poi:test",
                    "entity": "Fixture", "question": "Fixture question?",
                    "domain": "HISTORY", "publication_policy": "REVIEW_REQUIRED"}
            completion = ResearchCompletionLedger(root)
            evidence = ResearchEvidenceLedger(root)
            learning = AutonomousLearningMemory(root)
            self.assertFalse(completion.is_completed(task))
            self.assertFalse(evidence.path.exists())
            self.assertFalse(learning.path.exists())
            memory.remember_task(task)
            reopened = MemoryBrain(root, runtime_root=root)
            self.assertEqual(set(reopened.data["tasks"]), {task["task_id"]})
            self.assertEqual(reopened.data["claims"], {})

    def test_damaged_runtime_does_not_revert_to_seed(self):
        with tempfile.TemporaryDirectory() as root, tempfile.TemporaryDirectory() as runtime:
            source = Path(root)/'data/warehouse/autonomous_learning_memory.json'
            source.parent.mkdir(parents=True)
            source.write_text(json.dumps({'tasks': {'seed': {}}, 'claims': {}}))
            memory = MemoryBrain(root, runtime_root=runtime)
            memory.remember_task({'task_id': 'new'})
            self.assertEqual(set(memory.data['tasks']), {'seed', 'new'})
            memory.path.write_text('{broken')
            with self.assertRaises(json.JSONDecodeError):
                memory.remember_task({'task_id': 'should-not-overwrite'})
            self.assertEqual(memory.path.read_text(), '{broken')


if __name__ == '__main__':
    unittest.main()
