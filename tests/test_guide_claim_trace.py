"""Replay reviewed packaged data through the actual narration renderer."""
import json
import unittest
from hashlib import sha256
from pathlib import Path
from knowledge_claims import has_public_evidence
from knowledge_synthesis import collect_facet
from knowledge_cognition import build_guide_narrative

ROOT=Path(__file__).resolve().parents[1]

def packaged_sections(entity_id):
    records=json.loads((ROOT/"data/warehouse/typed_knowledge_seed_v3.json").read_text(encoding="utf-8"))["records"]
    rows=[r for r in records if r["entity_id"]==entity_id and has_public_evidence(r)]
    sections=[]
    for topic in dict.fromkeys(r["topic_id"] for r in rows):
        facts,conflicts=collect_facet([r for r in rows if r["topic_id"]==topic],
                                    lambda r:r["value"] if isinstance(r["value"],str) else "",topic)
        if facts and not conflicts:
            sections.append({"entity_id":entity_id,"subject":rows[0]["entity"],
                             "facet":topic,"label":topic,"facts":facts})
    return sections

def fact(text,claim,year=None):
    return {"value":text,"event_year":year,"claim_ids":[claim],"source":"HDVIA Verified Knowledge Warehouse",
            "source_urls":["https://example.invalid/test"]}

class GuideClaimTraceTests(unittest.TestCase):
    def test_packaged_evidence_in_both_modes_and_formats(self):
        for entity in ("rec:a88e364283ff0feb5bd6","dst:my-son"):
            sections=packaged_sections(entity)
            self.assertGreaterEqual(len(sections),3)
            by_hash={sha256(" ".join(f["value"].split()).encode("utf-8")).hexdigest():f
                     for s in sections for f in s["facts"]}
            for mode in ("ON_COACH","ON_SITE"):
                for form in ("ARTICLE","SPOKEN"):
                    lines,report=build_guide_narrative({"guide_mode":mode,"guide_format":form},sections)
                    self.assertGreaterEqual(report["fact_count"],3)
                    self.assertEqual(len(report["rendered_claims"]),report["fact_count"])
                    self.assertFalse(report["accepted"])
                    for trace in report["rendered_claims"]:
                        source=by_hash[trace["value_sha256"]]
                        self.assertEqual(trace["entity_id"],entity)
                        self.assertEqual(trace["claim_ids"],source["claim_ids"])
                        self.assertIn(" ".join(source["value"].split()),"\n".join(lines))
                    self.assertEqual(report["omitted_claims"],[])
    def test_duration_omission_distinct_from_rendered(self):
        sections=[{"entity_id":"qa:site","subject":"Điểm mẫu","facet":"topic:09","label":"Lịch sử",
                   "facts":[fact(" ".join(["mẫu"]*300),"qa:long",1901),fact("Năm 1902 có dữ kiện ngắn.","qa:short",1902)]}]
        lines,r=build_guide_narrative({"duration_minutes":1},sections)
        self.assertEqual(r["rendered_claims"][0]["claim_ids"],["qa:short"])
        self.assertEqual(r["omitted_claims"][0]["claim_ids"],["qa:long"])
        self.assertNotIn("1901","\n".join(lines))
        self.assertNotIn("Năm 1902: Năm 1902","\n".join(lines))
    def test_article_distinguishes_legend(self):
        sections=[{"entity_id":"qa:site","subject":"Điểm mẫu","facet":"topic:24","label":"Giai thoại",
                   "facts":[fact("Giai thoại mẫu.","qa:legend")]}]
        lines,r=build_guide_narrative({"guide_format":"ARTICLE"},sections)
        self.assertIn("phân biệt với sự kiện lịch sử","\n".join(lines))
        self.assertEqual(r["rendered_claims"][0]["facet"],"topic:24")
        self.assertFalse(r["accepted"])
    def test_empty_trace_when_no_fact(self):
        _,r=build_guide_narrative({},[])
        self.assertEqual(r["rendered_claims"],[])
        self.assertEqual(r["omitted_claims"],[])
if __name__=="__main__":
    unittest.main()
