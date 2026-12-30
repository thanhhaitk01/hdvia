
import json
import os
import unittest
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import answer_focus
import knowledge_layer
from answer_focus import reviewed_focus_examples
from knowledge_layer import exact_place_claims
from qa.knowledge_coverage_diagnostic import FLAGS
from selfqa_feedback_loop import offline


IDS={"ha-architecture-restoration","hanoi-architecture-layered","dalat-architecture-station-roofs","hcm-architecture-cityhall-layers"}

FOCUS_EXAMPLES = (
    ("ha-architecture-restoration", "dst:hoi-an", "Hội An"),
    ("hanoi-architecture-layered", "dst:ha-noi", "Hà Nội"),
    ("dalat-architecture-station-roofs", "dst:da-lat", "Đà Lạt"),
    ("hcm-architecture-cityhall-layers", "adm:79", "Thành phố Hồ Chí Minh"),
)
TYPED_EXAMPLES = (
    ("dst:ha-noi", "Hà Nội", "Đoan Môn", "18 Hoàng Diệu"),
    ("dst:hue", "Huế", "Hoàng thành", "Tử Cấm thành"),
    ("dst:hoi-an", "Hội An", "Chùa Cầu", "Lai Viễn kiều"),
    ("dst:da-nang", "Đà Nẵng", "Huyền Không", "ma nhai"),
    ("adm:79", "Thành phố Hồ Chí Minh", "A1", "1909"),
)


def _write_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")


@contextmanager
def architecture_fixture(root, *, examples=True, typed=True, ledger_mode="valid"):
    """Bind real readers to temporary synthetic fixtures without seeding the product."""
    data = root / "data"
    warehouse = data / "warehouse"
    warehouse.mkdir(parents=True)
    kb = data / "knowledge_base.json"
    receipt = data / "response_focus_examples_v1.json"
    seed = warehouse / "typed_knowledge_seed_v3.json"
    ledger = warehouse / "validated_knowledge.jsonl"

    entries, receipts = [], []
    for record_id, entity_id, destination in FOCUS_EXAMPLES if examples else ():
        url = f"https://example.invalid/architecture/focus/{record_id}"
        summary = f"Mẫu kiểm thử kiến trúc {destination}. Hai phần giả lập được tu bổ ở các thời kỳ khác nhau."
        entries.append({"id": record_id, "entity_id": entity_id, "destination": destination, "summary": summary,
                        "domain": "ARCHITECTURE", "status": "VERIFIED", "source_urls": [url],
                        "source_type": "curated_official_reference",
                        "verification_scope": "PUBLISHER_SUPPORTED_STABLE_CLAIM_ONLY",
                        "release_source_review": {"independent_multi_source": False}})
        receipts.append({"record_id": record_id, "entity_id": entity_id, "destination": destination,
                         "source_url": url, "reviewed_text": summary, "focus": "ARCHITECTURE_DISTINCTION",
                         "review_status": "SOURCE_SUPPORTED_FOCUS_EXAMPLE_ONLY"})
    _write_json(kb, {"fixture_only": True, "entries": entries,
                     "source_review": {"formal_acceptance": "PENDING_RELEASE_REVIEW"}})
    _write_json(receipt, {"fixture_only": True, "records": receipts,
                          "policy": "EXAMPLES_ONLY_NO_PUBLICATION_OR_COMPLETENESS_UPGRADE"})

    rows = []
    for entity_id, entity, first, second in TYPED_EXAMPLES if typed else ():
        urls = [f"https://example.invalid/architecture/{entity_id}/{number}" for number in (1, 2)]
        rows.append({"knowledge_id": f"typed-v3:{entity_id}:topic:27", "entity_id": entity_id, "entity": entity,
                     "topic_id": "topic:27", "domain": "ARCHITECTURE", "status": "VERIFIED", "revision": 1,
                     "value": f"Nhãn trong hồ sơ kiến trúc mô phỏng gồm {first} và {second}.", "sources": urls,
                     # The legacy assertion checks the source label verbatim. URLs and locators are synthetic.
                     "provenance": [{"source": "Cục Di sản văn hóa", "url": url, "locator": "Đoạn mô phỏng"}
                                    for url in urls]})
    _write_json(seed, {"fixture_only": True, "records": rows})

    # The packaged reader requires a nonempty journal even for an empty public ledger.
    journal = [{"knowledge_id": "synthetic:architecture:ledger-marker", "revision": 1, "status": "CANDIDATE"}]
    if ledger_mode == "revoked":
        target = rows[0]
        journal.append({**target, "revision": 2, "provenance": [
            {**citation, "status": "REVOKED", "revision": 2} for citation in target["provenance"]
        ]})
    if ledger_mode != "missing":
        payload = b"" if ledger_mode == "empty" else "".join(
            json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n" for row in journal
        ).encode("utf-8")
        ledger.write_bytes(payload)
        if ledger_mode != "no-checksum":
            digest = "0" * 64 if ledger_mode == "bad-checksum" else sha256(payload).hexdigest()
            ledger.with_suffix(".jsonl.sha256").write_text(digest + "\n", encoding="ascii")

    with (offline(), patch.dict(os.environ, {**FLAGS, "HDVIA_AUTOMATION_STOP": "1",
                                               "HDVIA_PRODUCTION_LEDGER_READ": "0"}),
          patch.multiple(knowledge_layer, KNOWLEDGE_FILE=str(kb), TYPED_SEED_FILE=str(seed),
                         PACKAGED_LEDGER=str(ledger), VERIFIED_KNOWLEDGE_FILE=str(ledger),
                         WAREHOUSE_KPD_FILE=str(warehouse / "unseeded.json")),
          patch.object(answer_focus, "_focus_receipt_path", return_value=receipt)):
        yield root


class ArchitectureSupplementTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory(prefix="hdvia-architecture-fixture-"))
        self.fixture_root = self.enterContext(architecture_fixture(Path(directory)))

    def test_four_source_bound_examples_retrievable(self):
        kb=json.loads((self.fixture_root/"data/knowledge_base.json").read_text(encoding="utf-8"))
        receipt=json.loads((self.fixture_root/"data/response_focus_examples_v1.json").read_text(encoding="utf-8"))
        rows=[r for r in receipt["records"] if r["record_id"] in IDS]
        self.assertEqual({r["record_id"] for r in rows},IDS)
        for row in rows:
            matches=[r for r in exact_place_claims([row["destination"]]) if r.get("id")==row["record_id"]]
            self.assertEqual(len(matches),1)
            self.assertEqual(reviewed_focus_examples("Kiến trúc nào dễ bị hiểu sai?","ARCHITECTURE",
                             [{"entity_id":row["entity_id"]}],matches),[row["record_id"]])
            item=matches[0]
            self.assertEqual(item["verification_scope"],"PUBLISHER_SUPPORTED_STABLE_CLAIM_ONLY")
            self.assertFalse(item["release_source_review"]["independent_multi_source"])
        self.assertEqual(kb["source_review"]["formal_acceptance"],"PENDING_RELEASE_REVIEW")
    def test_scoped_architecture_claims_reach_typed_inventory(self):
        from knowledge_layer import load_typed_claims
        from selfqa_feedback_loop import offline
        from qa.knowledge_coverage_diagnostic import FLAGS
        from unittest.mock import patch
        import os
        with offline(),patch.dict(os.environ,FLAGS):
            claims = {r["knowledge_id"]:r for r in load_typed_claims()}
        for entity, marks in (("dst:ha-noi", ("Đoan Môn", "18 Hoàng Diệu")),
                              ("dst:hue", ("Hoàng thành", "Tử Cấm thành"))):
            claim = claims[f"typed-v3:{entity}:topic:27"]
            self.assertEqual(claim["entity_id"], entity)
            self.assertEqual(claim["topic_id"], "topic:27")
            self.assertTrue(all(mark in claim["value"] for mark in marks))
            self.assertEqual(len(claim["sources"]), 2)
            self.assertTrue(all(r["source"] == "Cục Di sản văn hóa" for r in claim["provenance"]))
    def test_scoped_architecture_consumed_by_real_answers(self):
        from conversation_engine import ConversationIntelligenceEngine
        from selfqa_feedback_loop import offline
        from qa.knowledge_coverage_diagnostic import FLAGS
        from unittest.mock import patch
        import os
        cases = (("Kiến trúc Hà Nội", "dst:ha-noi", "Đoan Môn"),
                 ("Kiến trúc Huế", "dst:hue", "Tử Cấm thành"))
        with offline(),patch.dict(os.environ,FLAGS):
            engine = ConversationIntelligenceEngine()
            for query, entity, mark in cases:
                with self.subTest(query=query):
                    result = engine.answer(query,allow_inline_research=False)
                    cid = f"typed-v3:{entity}:topic:27"
                    self.assertIn(mark, result["answer"])
                    self.assertTrue(any(r.get("entity_id")==entity and
                        r.get("claim_key")=="topic:27" and cid in (r.get("claim_ids") or [])
                        and r.get("source_urls") for r in result.get("knowledge_evidence",[])))
    def test_three_additional_architecture_scopes(self):
        from knowledge_layer import load_typed_claims
        from knowledge_claims import has_public_evidence
        from selfqa_feedback_loop import offline
        from qa.knowledge_coverage_diagnostic import FLAGS
        from unittest.mock import patch
        import os
        with offline(),patch.dict(os.environ,FLAGS):
            rows = {r["knowledge_id"]:r for r in load_typed_claims()}
        for eid, markers in (("dst:hoi-an", ("Chùa Cầu", "Lai Viễn kiều")),
                             ("dst:da-nang", ("Huyền Không", "ma nhai")),
                             ("adm:79", ("A1", "1909"))):
            row = rows[f"typed-v3:{eid}:topic:27"]
            self.assertTrue(has_public_evidence(row))
            self.assertEqual(row["entity_id"],eid)
            self.assertEqual(row["topic_id"],"topic:27")
            self.assertTrue(all(m in row["value"] for m in markers))
    def test_no_completeness_upgrade(self):
        from conversation_engine import ConversationIntelligenceEngine
        from selfqa_feedback_loop import offline
        from qa.knowledge_coverage_diagnostic import FLAGS
        from unittest.mock import patch
        import os
        with offline(),patch.dict(os.environ,FLAGS):
            result=ConversationIntelligenceEngine().answer("Những chi tiết kiến trúc nào dễ bị hiểu sai hoặc cần giải thích thêm tại Đà Lạt?",allow_inline_research=False)
        self.assertNotEqual(result.get("data_status"),"VERIFIED")
        self.assertIn("chưa đủ căn cứ",result["answer"].lower())


class ArchitectureSupplementBoundaryTests(unittest.TestCase):
    def check_typed_ledger_boundary(self, ledger_mode, *, typed=True, expected_count=0):
        from conversation_engine import ConversationIntelligenceEngine

        with TemporaryDirectory(prefix="hdvia-architecture-fixture-") as directory:
            with architecture_fixture(Path(directory), examples=False, typed=typed, ledger_mode=ledger_mode):
                rows = knowledge_layer.load_typed_claims()
                self.assertEqual(len(rows), expected_count)
                withdrawn = "typed-v3:dst:ha-noi:topic:27"
                self.assertNotIn(withdrawn, {row["knowledge_id"] for row in rows})
                result = ConversationIntelligenceEngine().answer("Kiến trúc Hà Nội", allow_inline_research=False)
                self.assertNotEqual(result["data_status"], "VERIFIED")
                self.assertNotIn("Đoan Môn", result["answer"])
                self.assertFalse(any(withdrawn in row.get("claim_ids", [])
                                     for row in result["knowledge_evidence"]))

    def test_empty_ledger_and_seed_keep_gap(self):
        self.check_typed_ledger_boundary("empty", typed=False)

    def test_seed_without_ledger_keeps_gap(self):
        self.check_typed_ledger_boundary("missing")

    def test_seed_without_ledger_checksum_keeps_gap(self):
        self.check_typed_ledger_boundary("no-checksum")

    def test_seed_with_mismatched_ledger_checksum_keeps_gap(self):
        self.check_typed_ledger_boundary("bad-checksum")

    def test_revoked_sources_hide_claim_and_preserve_other_subjects(self):
        self.check_typed_ledger_boundary("revoked", expected_count=len(TYPED_EXAMPLES) - 1)


if __name__=="__main__":
    unittest.main()
