"""Tests for the sealed media case join (synthetic, offline)."""
import json
import unittest
from copy import deepcopy
from qa.selfqa_media_gap_review import media_cases
from selfqa_research_queue import digest, json_bytes


class MediaCaseJoinTests(unittest.TestCase):
    def fixture(self):
        row={"entity_name":"Huế","expected_domain":"MEDIA","query":"Ảnh mới nhất về Huế?",
             "evidence_layer":"MEDIA_REVIEW","failures":["knowledge_gap_declared"],"ok":False}
        cid=digest(json.dumps(["Huế","MEDIA",row["query"]],ensure_ascii=False).encode())
        report={"target_sha":"a"*40,"questions_evaluated":300,"passed":299,"failed":1,"failures":[row]}
        raw=json_bytes(report)
        handoff={"target_sha":"a"*40,"checkout_sha":"a"*40,"report_sha256":digest(raw),
                 "evaluated":300,"passed":299,"failed":1,"lanes":{"HOLD_IMAGE_IDENTITY_VERIFICATION":1},
                 "cases":[{"case_id":cid,"subject":"Huế","domain":"MEDIA","layer":"MEDIA_REVIEW",
                           "lane":"HOLD_IMAGE_IDENTITY_VERIFICATION","failures":row["failures"]}]}
        return handoff, report, raw

    def test_join_without_question_in_handoff(self):
        h,report,raw=self.fixture()
        self.assertNotIn("question",h["cases"][0])
        joined=media_cases(h,raw,h["target_sha"])
        self.assertEqual(joined[0]["question"],report["failures"][0]["query"])
        self.assertEqual(joined[0]["case_id"],h["cases"][0]["case_id"])

    def test_tamper_and_cross_subject_fail_closed(self):
        h,report,raw=self.fixture()
        changed=deepcopy(report)
        changed["failures"][0]["query"]="Ảnh địa điểm khác"
        with self.assertRaises(Exception):
            media_cases(h,json_bytes(changed),h["target_sha"])
        bad=deepcopy(h)
        bad["cases"][0]["subject"]="Đà Nẵng"
        with self.assertRaises(Exception):
            media_cases(bad,raw,h["target_sha"])

    def test_duplicate_case_and_wrong_target_fail_closed(self):
        h,report,raw=self.fixture()
        bad=deepcopy(h)
        bad["cases"].append(deepcopy(bad["cases"][0]))
        with self.assertRaises(Exception):
            media_cases(bad,raw,h["target_sha"])
        with self.assertRaises(Exception):
            media_cases(h,raw,"b"*40)

if __name__=="__main__":
    unittest.main()
