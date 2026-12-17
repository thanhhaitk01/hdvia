import json
import tempfile
import unittest
from pathlib import Path
from open_data_reference_extract import EXTRACT, merge_reference_batches, reference_batch_status
from selfqa_feedback_loop import offline

class OpenDataBatchImportTests(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.extract=Path(folder.name)/"synthetic.json"
        records=[]
        for i,alias in enumerate(("dst:qa-a","dst:my-son","dst:qa-c"),1):
            qid=f"Q90000000{i}"
            records.append({"qid":qid,"revision":1,"local_entity_ids":[qid,alias],
                "name":f"QA item {i}","english_name":f"QA item {i}","aliases":[],
                "media_filenames":[],"source_url":f"https://www.wikidata.org/w/index.php?title={qid}&oldid=1",
                "license":"CC0","status":"REFERENCE_ONLY_REVIEW_REQUIRED","publication_authorized":False})
        self.extract.write_text(json.dumps({"source":"wikidata","version":1,
            "publication_authorized":False,"records":records}),encoding="utf8")
    def test_synthetic_seed_and_replays(self):
        with offline():
            result = merge_reference_batches([self.extract, self.extract])
            self.assertEqual(len(result["rows"]), 3)
            self.assertEqual(result["duplicates"], 3)
            self.assertEqual(result["invalid_batches"], 0)
            self.assertEqual(result["conflicting_qids"], [])
            self.assertFalse(result["publication_authorized"])
            self.assertEqual(result["additional_external_calls"], 0)

    def test_batch_quarantine_and_exact_identity_conflicts(self):
        base = json.loads(self.extract.read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as td, offline():
            folder = Path(td)
            def write(name, doc):
                p = folder / name
                p.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
                return p
            original = base["records"][0]
            changed = {**original, "revision": original["revision"] + 1}
            changed["source_url"] = f"https://www.wikidata.org/w/index.php?title={changed['qid']}&oldid={changed['revision']}"
            conflict = write("batch-conflict.json", {**base, "records": [changed]})
            bad = write("batch-bad.json", {**base, "publication_authorized": True})
            report = merge_reference_batches([self.extract, conflict, bad])
            self.assertEqual(report["invalid_batches"], 1)
            self.assertEqual(report["conflicting_qids"], [original["qid"]])
            self.assertEqual(len(report["rows"]), 2)
            # A second QID claiming the same local alias must hold both QIDs.
            myson = base["records"][1]
            other = {**myson, "qid": "Q999999999", "local_entity_ids": ["Q999999999", "dst:my-son"]}
            other["source_url"] = f"https://www.wikidata.org/w/index.php?title={other['qid']}&oldid={other['revision']}"
            alias = write("batch-alias.json", {**base, "records": [other]})
            report = merge_reference_batches([self.extract, alias])
            self.assertEqual(set(report["conflicting_qids"]), {myson["qid"], other["qid"]})
            self.assertEqual(len(report["rows"]), 2)

    def test_many_synthetic_batches_not_a_lifetime_cap(self):
        base = json.loads(self.extract.read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as td, offline():
            paths = []
            for i in range(12):
                records = []
                for j in range(100):
                    qid = f"Q{900000000 + i * 100 + j}"
                    row = {**base["records"][0], "qid": qid, "local_entity_ids": [qid],
                           "source_url": f"https://www.wikidata.org/w/index.php?title={qid}&oldid={base['records'][0]['revision']}"}
                    records.append(row)
                path = Path(td) / f"batch-{i:03d}.json"
                path.write_text(json.dumps({**base, "records": records}), encoding="utf-8")
                paths.append(path)
            result = merge_reference_batches(paths)
            self.assertEqual(len(result["rows"]), 1200)
            self.assertEqual(result["valid_batches"], 12)
            self.assertEqual(result["invalid_batches"], 0)
            self.assertFalse(result["publication_authorized"])
            print("OPEN_DATA_BATCH_SCALE_REPLAY 1200 synthetic held records; zero network")

if __name__ == "__main__":
    unittest.main()
