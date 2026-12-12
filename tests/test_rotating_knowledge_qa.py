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
    def test_all_provinces_and_national_priorities_every_batch(self):
        from collections import Counter
        from qa.rotating_knowledge_qa import legacy_pool,national_pool
        rows=pool()
        self.assertEqual(len(rows),1200)
        self.assertFalse({normalize(r["question"]) for r in rows}&{normalize(r["question"]) for r in legacy_pool()+national_pool()})
        for run in range(1,5):
            batch,meta=select(rows,run)
            provinces=Counter(r["province_code"] for r in batch if r["scope"]=="PROVINCE")
            national=[r for r in batch if r["scope"]=="NATIONAL"]
            self.assertEqual(len(provinces),34)
            self.assertEqual(set(provinces.values()),{8})
            self.assertEqual(len(national),28)
            self.assertEqual(Counter(r["role"] for r in batch),{"GUIDE":150,"TRAVELER":150})
            for code in provinces:
                self.assertEqual(Counter(r["role"] for r in batch if r["province_code"]==code),{"GUIDE":4,"TRAVELER":4})
            self.assertEqual(Counter(r["role"] for r in national),{"GUIDE":14,"TRAVELER":14})
            self.assertEqual(len({r["theme"] for r in national}),7)
            self.assertGreaterEqual(len({r["theme"] for r in batch}),20)
    def test_invalid_inventory_fails_closed(self):
        with self.assertRaises(ValueError):
            select([{"question":"Q"}],1)

if __name__=="__main__":
    unittest.main()
