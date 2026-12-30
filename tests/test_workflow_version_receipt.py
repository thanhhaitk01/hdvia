import unittest
from qa.workflow_version_receipt import receipt

class WorkflowVersionReceiptTests(unittest.TestCase):
    def setUp(self):
        self.head="a"*40
        self.base="b"*40
        self.merge="c"*40
        self.event={"pull_request":{"number":62,"head":{"sha":self.head},"base":{"sha":self.base}}}

    def test_distinct_pr_checkout_modes(self):
        merge=receipt("pull_request",self.merge,self.merge,self.event)
        head=receipt("pull_request",self.merge,self.head,self.event,mode="selfqa",target_sha=self.head)
        self.assertEqual(merge["scope"],"PR_MERGE_INTEGRATION")
        self.assertEqual(head["scope"],"PR_HEAD_EXACT")
        self.assertEqual(head["pr_head_sha"],merge["pr_head_sha"])
        self.assertFalse(head["release_authorized"])

    def test_reject_wrong_target_or_checkout(self):
        with self.assertRaises(ValueError):
            receipt("pull_request",self.merge,self.base,self.event)
        with self.assertRaises(ValueError):
            receipt("pull_request",self.merge,self.head,self.event,mode="selfqa",target_sha=self.merge)
        with self.assertRaises(ValueError):
            receipt("pull_request",self.merge,self.merge,{})

    def test_other_pr_and_merge_queue_keep_integration(self):
        self.event["pull_request"]["number"]=61
        r=receipt("pull_request",self.merge,self.merge,self.event,mode="selfqa",target_sha=self.merge)
        self.assertEqual(r["scope"],"PR_MERGE_INTEGRATION")
        r=receipt("merge_group",self.merge,self.merge,{})
        self.assertEqual(r["scope"],"MERGE_QUEUE_INTEGRATION")

    def test_checkout_proof_checks_merge_parent_order(self):
        from qa.workflow_version_receipt import checkout_proof

        row = receipt("pull_request", self.merge, self.merge, self.event)
        tree = "d" * 40
        self.assertEqual(checkout_proof(row, tree, [self.base, self.head])["tree_sha"], tree)
        with self.assertRaises(ValueError):
            checkout_proof(row, tree, [self.head, self.base])
