"""Offline controls for a museum described by its location in a joint record."""
from unittest import TestCase
from unittest.mock import Mock, patch

from learning_recheck import reviewed_answer, traceable
from reviewed_question_recovery import recover
from test_reviewed_context import record
from test_reviewed_question_recovery import UNKNOWN


class MuseumLocatorTests(TestCase):
    query = "Gioi thieu ve Bao tang Hue o Hue?"
    subject = {"entity_id": "dst:hue", "name": "Huế", "is_geographic": True,
               "admin_code": "46", "province": "Thành phố Huế", "admin_type": "thành phố"}
    rec = {"purpose": "LOOKUP", "entities": [subject], "unresolved_specific": ["bảo tàng"]}

    def setUp(self):
        self.enterContext(patch.dict("os.environ", {"HDVIA_ANSWER_RECOVERY": "1"}))
        self.row = record("Giới thiệu về Bảo tàng Huế ở Huế?",
                          "Bảo tàng cạnh di tích xưởng dệt Huế trưng bày trang phục truyền thống.")
        for key in ("scope", "identity_resolution_status", "rights_status", "curator_approved_for_publication"):
            del self.row[key]
        for item in self.row["provenance"]:
            item["locator"] = "Khu di tích xưởng dệt và bảo tàng thành phố Huế, mục trưng bày"

    def lookup(self, *, rows=None, query=None, active=True, recognition=None, confirm=True, result=None):
        self.native = Mock(return_value=result or {**UNKNOWN, **reviewed_answer(self.row)})
        self.confirm = Mock(return_value=confirm)
        return recover(query or self.query, UNKNOWN, rows if rows is not None else [self.row],
                       self.native, recognize=Mock(return_value=recognition or self.rec),
                       active=active, confirm=self.confirm)

    def test_replay_full_verified_answer_for_same_city_museum(self):
        result = self.lookup()
        self.assertTrue(traceable(result, self.row))
        self.assertEqual(result["query"], self.query)
        self.assertEqual(result["answer"], self.row["value"])
        self.native.assert_called_once_with(self.row["question"])
        self.confirm.assert_called_once_with("dst:hue", "topic:18", result["knowledge_evidence"][0])

    def test_title_must_explicitly_join_the_matching_site_and_museum(self):
        for locator in ("Di tích xưởng dệt Huế", "Khu di tích xưởng dệt và bảo tàng tỉnh Huế",
                        "Khu di tích xưởng dệt và bảo tàng thành phố Huế Đông",
                        "Khu di tích nhà in và bảo tàng thành phố Huế",
                        "Khu di tích xưởng dệt và bảo tàng thành phố Huề",
                        "Không phải khu di tích xưởng dệt và bảo tàng thành phố Huế"):
            with self.subTest(locator=locator):
                citations = [{**item, "locator": locator} for item in self.row["provenance"]]
                self.assertIsNone(self.lookup(rows=[{**self.row,"provenance":citations}]))
                self.native.assert_not_called()

    def test_reject_incomplete_wrong_or_ambiguous_identity(self):
        for delta in ({"admin_code": ""}, {"province": "Thành phố Huề"}, {"admin_type":"tỉnh"},
                      {"recognition_status":"PENDING_OFFICIAL_RECONCILIATION"}):
            self.assertIsNone(self.lookup(recognition={**self.rec, "entities":[{**self.subject, **delta}]}))
            self.native.assert_not_called()
        for delta in ({"ambiguities":["ambiguous"]}, {"unresolved_specific":["đình"]},
                      {"purpose":"COMPARE"}, {"unresolved_geographic_mentions":["other"]}):
            self.assertIsNone(self.lookup(recognition={**self.rec, **delta}))
            self.native.assert_not_called()
        held = {**self.row, "publication_authorized":False}
        for rows in ([held], [self.row, held], [{**self.row, "conflict_count":1}],
                     [{**self.row, "value":"Bảo tàng cạnh di tích nhà in Huế trưng bày gốm."}],
                     [{**self.row, "value":"Bảo tàng cạnh di tích xưởng dệt Huế không trưng bày gốm."}]):
            self.assertIsNone(self.lookup(rows=rows))
            self.native.assert_not_called()

    def test_replay_must_reconfirm_the_exact_fact_without_gaps(self):
        self.assertIsNone(self.lookup(confirm=False))
        self.confirm.assert_called_once()
        good = {**UNKNOWN, **reviewed_answer(self.row)}
        for delta in ({"data_status":"PARTIAL"}, {"scope_incomplete":True},
                      {"answer_scope_gaps":["phòng"]}, {"operational_evidence":[{}]},
                      {"knowledge_evidence":good["knowledge_evidence"] * 2},
                      {"knowledge_evidence":[{**good["knowledge_evidence"][0], "claim_revisions":[]}]},
                      {"cognition":{"synthesis":{"conflicts":1}}}):
            with self.subTest(delta=list(delta)):
                self.assertIsNone(self.lookup(result={**good, **delta}))

    def test_no_replay_on_changed_intent_or_disabled_recovery(self):
        for query in (self.query+" Gia ve?", self.query.replace("Hue o", "Hue Dong o"),
                      self.query.replace("Gioi thieu", "Khong gioi thieu")):
            self.assertIsNone(self.lookup(query=query))
            self.native.assert_not_called()
        self.assertIsNone(self.lookup(active=False))
        self.native.assert_not_called()
        with patch.dict("os.environ", {"HDVIA_ANSWER_RECOVERY":"0"}):
            self.assertIsNone(self.lookup())
            self.native.assert_not_called()
