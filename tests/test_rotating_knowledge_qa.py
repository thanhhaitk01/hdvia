import unittest
from qa.rotating_knowledge_qa import pool,select,SIZE
from knowledge_recognition import normalize

class RotatingKnowledgeQATests(unittest.TestCase):
    def test_consecutive_batches_are_disjoint(self):
        rows=pool()
        a,meta=select(rows,1)
        b,other=select(rows,2)
        self.assertEqual(len(a),SIZE)
        self.assertEqual(len(b),SIZE)
        self.assertFalse({normalize(x["question"]) for x in a}&{normalize(x["question"]) for x in b})
        self.assertEqual(meta["pool_sha256"],other["pool_sha256"])
        self.assertGreaterEqual(len({x["domain"] for x in a}),8)
        self.assertEqual(select(rows,1)[0],a)
        self.assertEqual(select(rows,meta["full_batches"]+1)[0],a)
    def test_invalid_inventory_fails_closed(self):
        with self.assertRaises(ValueError):
            select([{"question":"Q"}],1)

if __name__=="__main__":
    unittest.main()
