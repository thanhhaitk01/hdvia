import unittest
from copy import deepcopy
from hashlib import sha256
from guide_paragraph_layout import pack_layout, unpack_layout
from guide_discourse import render_vivid_clause
from test_phase2_narration import answer, claim, subject
from guide_structure import guide_delivery_review

class ParagraphGroupingTests(unittest.TestCase):
    def test_layout_roundtrip_and_boundaries(self):
        lines = ["Title", "", "Opening", "", "A.", "", "B.", "", "C.", "", "D.", "", "E.", "", "End."]
        ts = [{"answer_line_index": i, "entity_id": "x", "facet": "topic:09",
               "content_class": "FACT"} for i in (4,6,8,10,12)]
        ts[3]["content_class"] = "FOLKLORE"
        report = {"style":"VIVID","format":"ARTICLE","rendered_claims":ts,
                  "source_reference_trace":[{"answer_line_index":14}]}
        packed, meta = pack_layout(lines,report)
        self.assertEqual(meta["paragraph_layout"]["joined_boundaries"],2)
        self.assertEqual([packed[t["answer_line_index"]] for t in meta["rendered_claims"]],["A.","B.","C.","D.","E."])
        restored, back, valid = unpack_layout("\n".join(packed),meta)
        self.assertTrue(valid)
        self.assertEqual(restored,"\n".join(lines))
        self.assertEqual(back,report)
        changed=deepcopy(meta); changed["rendered_claims"][1]["entity_id"]="other"
        self.assertFalse(unpack_layout("\n".join(packed),changed)[2])

    def test_runtime_preserves_trace_and_rejects_forged_claim(self):
        place=subject("a","Bến Mẫu")
        rows=[claim(place,"first","topic:09","Bến Mẫu là thương cảng hoạt động trong giai đoạn từ thế kỷ XV đến XIX; giao lưu với nhiều vùng.",claim_slot="trade"),
              claim(place,"second","topic:09","Giai đoạn cuối thế kỷ XVI đến đầu thế kỷ XVIII là thời kỳ thương cảng Bến Mẫu đặc biệt phát triển, đón thương nhân từ nhiều vùng.",claim_slot="peak")]
        q="Soạn bài viết thuyết minh sinh động về lịch sử Bến Mẫu"
        result, report=answer(q,[place],rows,via_conversation=True)
        self.assertEqual(report["fact_count"],2)
        self.assertEqual(report["paragraph_layout"]["joined_boundaries"],1)
        self.assertIn("thương cảng Bến Mẫu hoạt động và giao lưu",result["answer"])
        gaps=guide_delivery_review(q,["script"],result)["gaps"]
        self.assertFalse(any("MISMATCH" in g for g in gaps),gaps)
        changed=deepcopy(result)
        trace=changed["cognition"]["guide_quality"]["rendered_claims"][0]
        lines=changed["answer"].splitlines()
        i=trace["answer_line_index"]
        lines[i]=lines[i].replace("XV","XIV")
        trace["paragraph_sha256"]=sha256(lines[i].encode()).hexdigest()
        changed["answer"]="\n".join(lines)
        self.assertIn("SYNTHESIS_RECONSTRUCTION_MISMATCH",guide_delivery_review(q,["script"],changed)["gaps"])

    def test_uncertain_period_not_rewritten(self):
        self.assertIsNone(render_vivid_clause("Bến Mẫu có thể là thương cảng hoạt động trong giai đoạn từ thế kỷ XV đến XIX; giao lưu với nhiều vùng.","topic:09",None))
