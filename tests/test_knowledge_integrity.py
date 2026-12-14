import hashlib
import unittest
from knowledge_integrity import record_bytes, content_digest, merkle_root, inclusion_proof, verify_inclusion, integrity_summary

class KnowledgeIntegrityTests(unittest.TestCase):
    def test_domain_separation_and_odd_tree(self):
        rows=[{"id":i} for i in range(3)]
        leaves=[hashlib.sha256(b"\x00"+record_bytes(row)).digest() for row in rows]
        left=hashlib.sha256(b"\x01"+leaves[0]+leaves[1]).digest()
        self.assertEqual(merkle_root(rows),hashlib.sha256(b"\x01"+left+leaves[2]).hexdigest())
        self.assertEqual(merkle_root([]),hashlib.sha256(b"").hexdigest())
    def test_all_indices_and_sizes(self):
        for n in range(1,18):
            rows=[{"id":i,"value":"Dữ kiện"} for i in range(n)]
            root=merkle_root(rows)
            for i,row in enumerate(rows):
                proof=inclusion_proof(rows,i)
                self.assertTrue(verify_inclusion(row,index=i,count=n,proof=proof,trusted_root=root))
                self.assertFalse(verify_inclusion({**row,"value":"Đã đổi"},index=i,count=n,proof=proof,trusted_root=root))
                self.assertFalse(verify_inclusion(row,index=i,count=n,proof=proof+["0"*64],trusted_root=root))
    def test_changed_order_or_removal(self):
        rows=[{"id":1},{"id":2},{"id":3}]
        root=merkle_root(rows)
        self.assertNotEqual(root,merkle_root(rows[::-1]))
        self.assertNotEqual(root,merkle_root(rows[:-1]))
        self.assertNotEqual(root,merkle_root(rows+[rows[-1]]))
    def test_invalid_proof_or_root(self):
        row={"id":1}
        self.assertFalse(verify_inclusion(row,index=0,count=1,proof=[],trusted_root="invalid"))
        self.assertFalse(verify_inclusion(row,index=True,count=1,proof=[],trusted_root=merkle_root([row])))
        with self.assertRaises(ValueError):
            inclusion_proof([row],1)
    def test_stable_serialization_and_content_digest(self):
        self.assertEqual(record_bytes({"a":1,"b":"Huế"}),record_bytes({"b":"Huế","a":1}))
        self.assertEqual(content_digest(b"abc"),hashlib.sha256(b"abc").hexdigest())
        with self.assertRaises(ValueError):
            record_bytes({"a":float("nan")})
    def test_summary_has_no_claim_content_or_approval(self):
        r=integrity_summary([{"id":"internal","value":"Dữ kiện"}])
        self.assertEqual(r["record_count"],1)
        self.assertNotIn("internal",str(r))
        self.assertFalse(r["factual_verified"])
        self.assertFalse(r["publication_authorized"])
if __name__=="__main__":
    unittest.main()
