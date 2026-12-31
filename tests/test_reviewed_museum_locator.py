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

    def direct(self, row, recognition=None, title=None):
        from answer_recovery import reviewed_subject
        with patch.dict("os.environ", {"HDVIA_AUTOMATION_STOP":"0"}):
            return reviewed_subject(title or self.row["question"], recognition or self.rec, lambda: [row])

    def test_both_routes_require_the_whole_museum_title_or_joint_landmark(self):
        for value in ("Bảo tàng Huế Đông trưng bày gốm.",
                      "Bảo tàng Huế - Đông trưng bày gốm.",
                      "Bảo tàng Huế đông trưng bày gốm.",
                      "Bảo tàng Hoa Mai ở Huế trưng bày gốm.",
                      "Bảo tàng cạnh di tích nhà in Huế trưng bày gốm.",
                      "Bảo tàng Huế không phải là Bảo tàng Huế Đông."):
            for unknown in ([], ["bảo tàng"]):
                rec = {**self.rec,"unresolved_specific":unknown}
                row = {**self.row, "value":value}
                with self.subTest(value=value, unknown=unknown, path="direct"):
                    self.assertIsNone(self.direct(row, rec))
                with self.subTest(value=value, unknown=unknown, path="plain"):
                    self.assertIsNone(self.lookup(rows=[row], recognition=rec, result={**UNKNOWN, **reviewed_answer(row)}))
                    self.native.assert_not_called()

    def test_direct_museum_validates_provenance_and_location(self):
        self.assertTrue(traceable(self.direct(self.row), self.row))
        self.assertTrue(traceable(self.direct(self.row, title="Kể về Bảo tàng Huế tại Huế?"), self.row))
        citations = [self.row["provenance"][0], {**self.row["provenance"][1],
                     "locator":"Khu di tích nhà in và bảo tàng thành phố Huế"}]
        for row in ({**self.row, "provenance":citations}, {**self.row, "conflict_count":1},
                    {**self.row, "scope":""}, {**self.row, "rights_status":"HOLD"}):
            self.assertIsNone(self.direct(row))
        for changes in ({"unresolved_geographic_mentions":["other"]},
                        {"entities":[{**self.subject,"admin_code":""}]}):
            self.assertIsNone(self.direct(self.row, {**self.rec, **changes}))

    def test_explicit_full_title_still_works_in_both_spellings(self):
        row = {**self.row, "value":"Bảo tàng Huế trưng bày trang phục truyền thống."}
        self.assertTrue(traceable(self.direct(row), row))
        self.assertTrue(traceable(self.lookup(rows=[row], result={**UNKNOWN, **reviewed_answer(row)}), row))

    def test_curated_metadata_does_not_turn_a_prefix_into_the_site(self):
        rec = {**self.rec, "unresolved_specific":[]}
        row = record(self.row["question"], "Bảo tàng Huế Đông trưng bày gốm.", "Bảo tàng Huế")
        self.assertIsNone(self.direct(row, rec))
        for query in (row["question"], self.query, "Giới thiệu về Bao tang Huế o Huế?"):
            with self.subTest(query=query):
                result = self.lookup(rows=[row], query=query, recognition=rec,
                                     result={**UNKNOWN, **reviewed_answer(row)})
                self.assertFalse(traceable(result, row))
                self.native.assert_not_called()

    def test_legacy_locality_never_substitutes_a_different_code(self):
        rec = {**self.rec, "unresolved_specific":[]}
        wrong = {**rec, "entities":[{**self.subject,"admin_code":"47"}]}
        native = Mock(return_value={**UNKNOWN, **reviewed_answer(self.row)})
        result = recover(self.query, UNKNOWN, [self.row], native, active=True,
                         recognize=lambda text: rec if text == self.query else wrong, confirm=Mock(return_value=True))
        self.assertIsNone(result)
        native.assert_not_called()

    def test_direct_description_can_inherit_an_unambiguous_approved_title(self):
        rec = {**self.rec, "entities":[{k:self.subject[k] for k in ("entity_id", "name", "is_geographic")}]}
        row = {**self.row, "value":"Gian đầu trưng bày trang phục truyền thống.",
               "provenance":[{"source":p["source"], "url":p["url"], "locator":"Mục trưng bày"}
                             for p in self.row["provenance"]]}
        self.assertTrue(traceable(self.direct(row, rec), row))
        changed = {**row, "revision":row["revision"]+1, "value":"Phòng này trưng bày công cụ dệt vải."}
        self.assertEqual(self.direct(changed, rec)["answer"], changed["value"])
        for delta in ({"value":"Bảo tàng Huế Đông trưng bày gốm."},
                      {"value":"Nhà trưng bày Hoa Mai ở Huế trưng bày gốm."},
                      {"value":"Di tích xưởng dệt Huế trưng bày gốm."},
                      {"value":"Bảo tàng ở Huế có gốm."}, {"conflict_count":1},
                      {"rights_status":"HOLD"}, {"provenance":[]}, {"publication_authorized":False}):
            self.assertIsNone(self.direct({**row, **delta}, rec))
        self.assertIsNone(self.direct(row, {**rec,"unresolved_geographic_mentions":["khác"]}))
        self.assertIsNone(self.lookup(rows=[row], recognition=rec))
        self.native.assert_not_called()
