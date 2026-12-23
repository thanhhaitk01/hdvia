import os
import unittest
from unittest.mock import patch
from answer_recovery import recover


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.rec = dict(purpose="LOOKUP", entities=[dict(entity_id="dst:test")])
        self.q = "Bạn có thể kể cho mình về di tích A ở tỉnh B được không?"
        self.row = dict(question="Giới thiệu về di tích A ở tỉnh B?", entity_id="dst:test",
                        entity="B", topic_id="topic:16", knowledge_id="demo", revision=1,
                        value="Test", origin_candidate_ids=[42], publication_authorized=True,
                        publication_status="APPROVED_FOR_PUBLICATION")
        for ctx in (patch.dict(os.environ, HDVIA_AUTOMATION_STOP="0", HDVIA_ANSWER_RECOVERY="1"),
                    patch("learning_recheck.has_public_evidence", return_value=True),
                    patch("learning_recheck.claim_source_urls", return_value=["https://example.org/"])):
            ctx.start()
            self.addCleanup(ctx.stop)

    def test_exact_recovery(self):
        self.assertEqual(recover(self.q, self.rec, [self.row])["answer"], "Test")

    def test_no_ambiguity_or_fuzzy_match(self):
        for rows in ([], [self.row]*2, [dict(self.row, publication_authorized=False)],
                     [dict(self.row, entity_id="other")], [dict(self.row, revision=None)]):
            self.assertIsNone(recover(self.q, self.rec, rows))
        self.assertIsNone(recover(self.q.replace("A", "C"), self.rec, [self.row]))
        self.assertIsNone(recover(self.q, dict(self.rec, ambiguities=[1]), [self.row]))

    def test_dynamic_exclusion(self):
        for field in ("giá vé", "giờ mở cửa", "thời tiết", "an toàn", "lịch trình"):
            with patch("answer_recovery.introduction") as lookup:
                self.assertIsNone(recover(self.q.replace("di tích", field+" di tích"), self.rec, [self.row]))
                lookup.assert_not_called()

    def test_missing_source_and_revision_mismatch(self):
        with patch("learning_recheck.claim_source_urls", return_value=[]):
            self.assertIsNone(recover(self.q, self.rec, [self.row]))
        with patch("answer_recovery.traceable", return_value=False):
            self.assertIsNone(recover(self.q, self.rec, [self.row]))

    def test_off(self):
        for name, value in (("HDVIA_AUTOMATION_STOP", "1"), ("HDVIA_ANSWER_RECOVERY", "0")):
            with patch.dict(os.environ, {name:value}):
                self.assertIsNone(recover(self.q, self.rec, [self.row]))

    def test_landmark_exact_title_and_scope(self):
        rec = dict(self.rec, entities=[dict(entity_id="poi:a")])
        q = "Điểm A có nét gì nổi bật?"
        x = dict(self.row, question=q, entity_id="poi:a", topic_id="topic:27",
                 status="VERIFIED", domain="DESTINATION")
        with patch("answer_recovery.has_public_evidence", return_value=True):
            self.assertEqual(recover(q.lower(), rec, [x])["answer"], "Test")
            for rows in ([x,x], [dict(x, status="REVOKED")], [dict(x, entity_id="poi:b")],
                         [dict(x, publication_authorized=False)], [dict(x, topic_id="topic:16")]):
                self.assertIsNone(recover(q, rec, rows))
            self.assertIsNone(recover(q.replace("A", "B"), rec, [x]))
            self.assertIsNone(recover(q, dict(rec, entities=rec["entities"]*2), [x]))
        with patch("answer_recovery.has_public_evidence", return_value=False):
            self.assertIsNone(recover(q, rec, [x]))

    def test_visit_requires_unique_reviewed_evidence(self):
        from answer_recovery import broad_visit
        rec = dict(self.rec, entities=[dict(entity_id="dst:test", name="B", is_geographic=True)])
        row = dict(self.row, status="VERIFIED", topic_id="overview", value="Cảnh quan đá vôi.")
        q = "Cảnh quan ở B?"
        with patch("answer_recovery.has_public_evidence", return_value=True):
            result = broad_visit(q, rec, "ARCHITECTURE", [row])
            self.assertTrue(result["answer"].startswith(row["value"] + "\n"))
            for rows in ([row, row], [dict(row, status="DRAFT")], [dict(row, entity_id="other")]):
                self.assertIsNone(broad_visit(q, rec, "ARCHITECTURE", rows))
            for term in ("giá vé", "giờ mở cửa", "an toàn"):
                self.assertIsNone(broad_visit(term + " " + q, rec, "ARCHITECTURE", [row]))
            self.assertIsNone(broad_visit(q, dict(rec, ambiguities=[1]), "ARCHITECTURE", [row]))
        with patch("answer_recovery.has_public_evidence", return_value=False):
            self.assertIsNone(broad_visit(q, rec, "ARCHITECTURE", [row]))

    def test_disable_during_evidence_validation_blocks_return(self):
        from answer_recovery import broad_visit
        from learning_recheck import traceable

        rec = dict(self.rec, entities=[dict(entity_id="dst:test", name="B", is_geographic=True)])
        row = dict(self.row, status="VERIFIED", topic_id="overview", value="Cảnh quan đá vôi.")
        landmark_q = "Điểm A có nét gì nổi bật?"
        landmark_rec = dict(self.rec, entities=[dict(entity_id="poi:a")])
        landmark = dict(self.row, question=landmark_q, entity_id="poi:a", topic_id="topic:27",
                        status="VERIFIED", domain="DESTINATION")
        cases = (
            ("intro", lambda: recover(self.q, self.rec, [self.row])),
            ("landmark", lambda: recover(landmark_q, landmark_rec, [landmark])),
            ("visit", lambda: broad_visit("Cảnh quan ở B?", rec, "ARCHITECTURE", [row])),
        )
        for route, invoke in cases:
            for name, value in (("HDVIA_AUTOMATION_STOP", "1"), ("HDVIA_ANSWER_RECOVERY", "0")):
                with self.subTest(route=route, flag=name), patch.dict(
                        os.environ, HDVIA_AUTOMATION_STOP="0", HDVIA_ANSWER_RECOVERY="1"), patch(
                        "answer_recovery.has_public_evidence", return_value=True):
                    self.assertIsNotNone(invoke())

                    def validate_and_disable(result, evidence):
                        valid = traceable(result, evidence)
                        os.environ[name] = value
                        return valid

                    with patch("answer_recovery.traceable", side_effect=validate_and_disable):
                        self.assertIsNone(invoke())

    def test_reviewed_unindexed_site_only_exact_and_local(self):
        from answer_recovery import reviewed_unindexed_intro
        q = "Giới thiệu về Bảo tàng A ở B?"
        rec = dict(self.rec, unresolved_specific=["bảo tàng"], entities=[
            {"entity_id": "dst:test", "name": "B", "is_geographic": True}])
        row = dict(self.row, question=q, status="VERIFIED", domain="CULTURE", topic_id="topic:18")
        with patch("answer_recovery.has_public_evidence", return_value=True):
            self.assertEqual(reviewed_unindexed_intro(q, rec, [row])["answer"], "Test")
            for question in ("Giới thiệu về Bảo tàng khác ở B?", "Giới thiệu về Bảo tàng A ở C?",
                             "Giới thiệu về Bảo tàng A?", "Giới thiệu về giá vé Bảo tàng A ở B?"):
                self.assertIsNone(reviewed_unindexed_intro(question, rec, [row]))
            for rows in ([], [row, row], [dict(row, status="REVOKED")],
                         [dict(row, publication_authorized=False)], [dict(row, entity_id="other")]):
                self.assertIsNone(reviewed_unindexed_intro(q, rec, rows))
            for bad in (dict(rec, ambiguities=[1]), dict(rec, unresolved_specific=["bảo tàng", "đền"]),
                        dict(rec, entities=rec["entities"]*2)):
                self.assertIsNone(reviewed_unindexed_intro(q, bad, [row]))
            with patch.dict(os.environ, HDVIA_AUTOMATION_STOP="1"):
                self.assertIsNone(reviewed_unindexed_intro(q, rec, [row]))
        with patch("answer_recovery.has_public_evidence", return_value=False):
            self.assertIsNone(reviewed_unindexed_intro(q, rec, [row]))
