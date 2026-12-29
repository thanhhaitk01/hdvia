"""Evidence-only transformations and runtime reconstruction contracts."""
import unittest
from copy import deepcopy
from hashlib import sha256
from guide_discourse import render_vivid_clause, explicit_century_anchor, order_explicit_centuries, render_linked_cause, plan_reviewed_causal_order
from guide_structure import guide_delivery_review, guide_request_profile
from test_phase2_narration import answer, subject, claim


class GuideDiscourseTests(unittest.TestCase):
    def test_period_actor_and_format(self):
        text="Bến Mẫu là thương cảng hoạt động mạnh trong giai đoạn từ thế kỷ XV đến XIX; giao lưu với nhiều khu vực."
        self.assertEqual(render_vivid_clause(text,"topic:09",None),
            ("VIVID_EXPLICIT_PERIOD_FRONT","Từ thế kỷ XV đến XIX, Bến Mẫu là thương cảng hoạt động mạnh. Bến Mẫu giao lưu với nhiều khu vực."))
        self.assertEqual(render_vivid_clause(text,"topic:09",None,output_format="ARTICLE")[1],
            "Từ thế kỷ XV đến XIX, Bến Mẫu là thương cảng hoạt động mạnh; giao lưu với nhiều khu vực.")

    def test_explicit_clause_and_attribution(self):
        self.assertEqual(render_vivid_clause(
            "Nhà phố có kết cấu gỗ và mái ngói; đây là những chi tiết được ghi lại.","topic:27",None),
            ("VIVID_EXPLICIT_CLAUSE_SPLIT","Nhà phố có kết cấu gỗ và mái ngói. Đây là những chi tiết được ghi lại."))
        self.assertEqual(render_vivid_clause(
            "Bài nghiên cứu của đơn vị bảo tồn mô tả mắt cửa có mô típ trang trí.","topic:20",None),
            ("VIVID_ATTRIBUTION_FRONT","Theo bài nghiên cứu của đơn vị bảo tồn, mắt cửa có mô típ trang trí."))

    def test_explicit_association_peak_and_description(self):
        pairs=[
          ("Tư liệu của cơ quan bảo tồn gắn sự phát triển thương cảng dưới triều Mẫu với việc mở rộng giao thương.",
           "VIVID_EXPLICIT_ASSOCIATION","Theo tư liệu của cơ quan bảo tồn, sự phát triển thương cảng dưới triều Mẫu gắn với việc mở rộng giao thương."),
          ("Giai đoạn cuối thế kỷ XVI đến đầu thế kỷ XVIII là thời kỳ thương cảng Bến Mẫu đặc biệt phát triển, đón thương nhân từ nhiều vùng.",
           "VIVID_EXPLICIT_PEAK","Từ cuối thế kỷ XVI đến đầu thế kỷ XVIII, thương cảng Bến Mẫu đặc biệt phát triển, đón thương nhân từ nhiều vùng."),
          ("Một dạng nhà phố được mô tả trong hồ sơ mẫu có bố cục theo chiều sâu gồm các khối nhà.",
           "VIVID_BOUNDED_DESCRIPTION","Theo hồ sơ mẫu, một dạng nhà phố có bố cục theo chiều sâu gồm các khối nhà."),
          ("Nghiên cứu của cơ quan bảo tồn ghi nhận dưới thời Mẫu có cộng đồng cư dân sinh sống.",
           "VIVID_ATTRIBUTION_FRONT","Theo nghiên cứu của cơ quan bảo tồn, dưới thời Mẫu có cộng đồng cư dân sinh sống.")]
        for raw,operation,expected in pairs:
            with self.subTest(operation=operation):
                for output_format in ("SPOKEN","ARTICLE"):
                    self.assertEqual(render_vivid_clause(raw,"topic:09",None,output_format=output_format),
                                     (operation,expected))
                self.assertIsNone(render_vivid_clause(raw,"topic:24",None))
        self.assertIsNone(render_vivid_clause(pairs[0][0].replace("gắn sự","có thể gắn sự"),"topic:09",None))
        self.assertIsNone(render_vivid_clause(pairs[1][0].replace("đặc biệt phát triển","có thể đặc biệt phát triển"),"topic:09",None))
        self.assertIsNone(render_vivid_clause(pairs[2][0].replace("Một dạng","Mọi"),"topic:27",None))

    def test_specialist_listener_scope_does_not_create_style_conflict(self):
        for phrase in ("cho khách chuyên đề","dành cho khách chuyên đề"):
            r=guide_request_profile("Soạn thuyết minh sinh động "+phrase)
            self.assertEqual(r["guide_audience"],"SPECIALIST")
            self.assertEqual(r["guide_style"],"VIVID")
        r=guide_request_profile("Soạn thuyết minh sinh động theo phong cách chuyên đề")
        self.assertEqual(r["style_state"],"REVIEW_REQUIRED")
        r=guide_request_profile("Soạn thuyết minh sinh động cho khách chuyên đề và gia đình")
        self.assertEqual(r["audience_state"],"REVIEW_REQUIRED")

    def test_peak_breath_groups_by_audience_and_trace(self):
        place=subject("peak-audience","Bến Mẫu")
        raw="Giai đoạn cuối thế kỷ XVI đến đầu thế kỷ XVIII là thời kỳ thương cảng Bến Mẫu đặc biệt phát triển, đón thương nhân từ nhiều vùng."
        rows=[claim(place,"peak","topic:09",raw)]
        q="Soạn lời thuyết minh sinh động về lịch sử Bến Mẫu cho gia đình"
        result,report=answer(q,[place],rows,via_conversation=True)
        self.assertEqual(report["audience"],"FAMILY")
        self.assertEqual(report["rendered_claims"][0]["composition_operation"],"VIVID_PEAK_BREATH_GROUPS")
        self.assertIn("đặc biệt phát triển. Thương cảng Bến Mẫu đón thương nhân",result["answer"])
        self.assertFalse(any("MISMATCH" in g for g in guide_delivery_review(q,["script"],result)["gaps"]))
        changed=deepcopy(result)
        changed["cognition"]["guide_quality"]["audience"]="SPECIALIST"
        self.assertIn("SYNTHESIS_RECONSTRUCTION_MISMATCH",guide_delivery_review(q,["script"],changed)["gaps"])
        for audience in ("STUDENTS","SENIOR","FAMILY"):
            self.assertEqual(render_vivid_clause(raw,"topic:09",None,audience=audience)[0],"VIVID_PEAK_BREATH_GROUPS")
            self.assertEqual(render_vivid_clause(raw,"topic:09",None,audience=audience,output_format="ARTICLE")[0],"VIVID_EXPLICIT_PEAK")
        self.assertEqual(render_vivid_clause(raw,"topic:09",None,audience="SPECIALIST")[0],"VIVID_EXPLICIT_PEAK")

    def test_runtime_new_discourse_reconstruction(self):
        place=subject("new-discourse","Bến Mẫu")
        rows=[claim(place,"one","topic:09","Tư liệu của cơ quan bảo tồn gắn sự phát triển thương cảng dưới triều Mẫu với việc mở rộng giao thương."),
              claim(place,"two","topic:27","Một dạng nhà phố được mô tả trong hồ sơ mẫu có bố cục theo chiều sâu gồm các khối nhà.")]
        q="Soạn văn thuyết minh sinh động về lịch sử và kiến trúc Bến Mẫu"
        result,report=answer(q,[place],rows,via_conversation=True)
        self.assertEqual(report["discourse_profile"]["explicit_reconstructions"],2)
        self.assertFalse(any("MISMATCH" in g for g in guide_delivery_review(q,["script"],result)["gaps"]))
        self.assertIn("gắn với",result["answer"])
        self.assertIn("một dạng nhà phố",result["answer"])

    def test_ambiguity_qualifiers_and_folklore_stay_raw(self):
        for text in (
            "Bến Mẫu có thể là thương cảng hoạt động mạnh trong giai đoạn từ thế kỷ XV đến XIX; giao lưu với nhiều khu vực.",
            "Bến Mẫu là thương cảng hoạt động mạnh trong giai đoạn từ thế kỷ XV đến XIX; giao lưu với nhiều khu vực (mốc chưa rõ).",
            "Bến Mẫu là thương cảng hoạt động mạnh trong giai đoạn từ thế kỷ XV đến XIX; hoặc giao lưu với nhiều khu vực.",
            "Nhà phố có kết cấu gỗ và mái ngói; nếu được phép, nhà phố có thể sửa.",
            "Nhà phố có kết cấu gỗ và mái ngói; đây là những chi tiết được ghi lại!"):
            with self.subTest(text=text):
                self.assertIsNone(render_vivid_clause(text,"topic:27",None))
        text="Nhà phố có kết cấu gỗ và mái ngói; đây là những chi tiết được ghi lại."
        for facet,year in [("topic:24",None),("topic:27",1900),("topic:31",None)]:
            self.assertIsNone(render_vivid_clause(text,facet,year))

    def test_cause_requires_reviewed_role_and_unambiguous_clause(self):
        text="Vai trò của bến mẫu suy giảm vì luồng tàu bị bồi lắng nhiều năm."
        self.assertIsNone(render_vivid_clause(text,"topic:09",None))
        self.assertEqual(render_vivid_clause(text,"topic:09",None,reviewed_aspects=["CAUSE"]),
            ("VIVID_REVIEWED_CAUSE_QA","Vì sao vai trò của bến mẫu suy giảm? Vì luồng tàu bị bồi lắng nhiều năm."))
        self.assertEqual(render_vivid_clause(text,"topic:09",None,output_format="ARTICLE",reviewed_aspects=["CAUSE"]),
                         ("VIVID_REVIEWED_CAUSE_ARTICLE","Vì luồng tàu bị bồi lắng nhiều năm, vai trò của bến mẫu suy giảm."))
        self.assertIsNone(render_vivid_clause(text.replace("suy giảm","có thể suy giảm"),"topic:09",None,reviewed_aspects=["CAUSE"]))
        self.assertIsNone(render_vivid_clause(text,"topic:09",None,reviewed_aspects=None))

    def test_runtime_reconstructs_and_rejects_mutated_source(self):
        place=subject("discourse","Bến Mẫu")
        time=claim(place,"time","topic:09","Bến Mẫu là thương cảng hoạt động mạnh trong giai đoạn từ thế kỷ XV đến XIX; giao lưu với nhiều khu vực.",claim_slot="time")
        cause_text="Vai trò của bến mẫu suy giảm vì luồng tàu bị bồi lắng nhiều năm."
        cause=claim(place,"cause","topic:09",cause_text,claim_slot="cause",
                    explanation_annotations=[{"aspect":"CAUSE","target_key":"decline",
                        "request_keys":["suy giảm"],"excerpt":cause_text,
                        "review_status":"ANNOTATED_EXISTING_REVIEWED_CLAIM"}])
        arch=claim(place,"arch","topic:27","Nhà phố có kết cấu gỗ và mái ngói; đây là những chi tiết được ghi lại.")
        unreviewed=claim(place,"bad","topic:09","Dữ kiện chờ duyệt.",status="CANDIDATE",publication_status="REVIEW_REQUIRED")
        q="Soạn lời thuyết minh sinh động tại điểm về lịch sử và kiến trúc Bến Mẫu"
        result,report=answer(q,[place],[time,cause,arch,unreviewed],via_conversation=True)
        self.assertEqual(report["fact_count"],3)
        self.assertEqual(report["discourse_profile"]["explicit_reconstructions"],3)
        self.assertEqual(report["discourse_profile"]["reviewed_role_counts"]["CAUSE"],1)
        self.assertIn("Vì sao vai trò của bến mẫu suy giảm?",result["answer"])
        self.assertNotIn(unreviewed["value"],result["answer"])
        self.assertFalse(report["accepted"])
        audit=guide_delivery_review(q,["script"],result)
        self.assertFalse(any("MISMATCH" in gap for gap in audit["gaps"]),audit)
        tampered=deepcopy(result)
        trace=tampered["cognition"]["guide_quality"]["rendered_claims"]
        target=next(t for t in trace if t["composition_operation"]=="VIVID_REVIEWED_CAUSE_QA")
        lines=tampered["answer"].splitlines()
        i=target["answer_line_index"];lines[i]=lines[i].replace("bồi lắng","không bồi lắng")
        target["paragraph_sha256"]=sha256(lines[i].encode()).hexdigest()
        tampered["answer"]="\n".join(lines)
        self.assertIn("SYNTHESIS_RECONSTRUCTION_MISMATCH",guide_delivery_review(q,["script"],tampered)["gaps"])
        tampered=deepcopy(result)
        tampered["cognition"]["guide_quality"]["discourse_profile"]["explicit_reconstructions"]=999
        self.assertIn("DISCOURSE_PROFILE_MISMATCH",guide_delivery_review(q,["script"],tampered)["gaps"])

    def test_century_order_preserves_unanchored_slots_and_scope(self):
        def row(text,facet="topic:09",year=None):
            return facet,"Lịch sử",{"value":text,"event_year":year},None
        late=row("Vai trò bến suy giảm cuối thế kỷ XIX.")
        early=row("Bến hoạt động từ thế kỷ XV đến XIX.")
        middle=row("Bến phát triển cuối thế kỷ XVI.")
        unknown=row("Tư liệu mẫu mô tả hoạt động giao thương.")
        different=row("Nhà gỗ được mô tả từ thế kỷ XVII.","topic:27")
        dated=row("Mốc năm 1899.",year=1899)
        self.assertEqual(order_explicit_centuries([dated,late,unknown,middle,early,different]),
                         [dated,early,unknown,middle,late,different])
        self.assertIsNone(explicit_century_anchor("Tương truyền bến hình thành thế kỷ XV."))
        self.assertIsNone(explicit_century_anchor("Thế kỷ II trước Công nguyên."))
        self.assertIsNone(explicit_century_anchor("Dưới thời các chúa Nguyễn."))
        self.assertEqual(explicit_century_anchor("Cuối thế kỷ XVI."),(16,2))

    def test_vivid_runtime_historical_order(self):
        place=subject("century","Bến Mẫu")
        rows=[claim(place,"late","topic:09","Vai trò bến suy giảm cuối thế kỷ XIX.",claim_slot="a"),
              claim(place,"unknown","topic:09","Tư liệu mẫu mô tả hoạt động giao thương.",claim_slot="b"),
              claim(place,"peak","topic:09","Bến phát triển cuối thế kỷ XVI.",claim_slot="c"),
              claim(place,"start","topic:09","Bến hoạt động từ thế kỷ XV đến XIX.",claim_slot="d")]
        q="Soạn lời thuyết minh sinh động về lịch sử Bến Mẫu"
        r,p=answer(q,[place],rows,via_conversation=True)
        text=r["answer"]
        self.assertLess(text.index(rows[3]["value"]),text.index(rows[2]["value"]))
        self.assertLess(text.index(rows[2]["value"]),text.index(rows[0]["value"]))
        self.assertFalse(any("MISMATCH" in gap for gap in guide_delivery_review(q,["script"],r)["gaps"]))

    def test_exact_reviewed_two_link_cause_chain(self):
        first="Hoạt động giao thương Bến Mẫu suy giảm vì luồng cảng bị bồi lắng nhiều năm."
        second="Nhiều công trình gỗ được bảo tồn vì hoạt động giao thương Bến Mẫu suy giảm."
        a={"entity_id":"qa:x","facet":"topic:09","event_year":None,"reviewed_aspects":["CAUSE"],"claim_ids":["a"]}
        b={**a,"facet":"topic:16","claim_ids":["b"]}
        expected=("VIVID_REVIEWED_CAUSE_CHAIN","Do hoạt động giao thương Bến Mẫu suy giảm, nhiều công trình gỗ được bảo tồn.")
        self.assertEqual(render_linked_cause(first,second,previous_trace=a,current_trace=b),expected)
        for changes in ({"entity_id":"qa:y"},{"event_year":1900},{"reviewed_aspects":[]},{"claim_ids":["a"]},{"valid_from":"1901-01-01"},{"facet":"topic:24"}):
            with self.subTest(changes=changes):
                self.assertIsNone(render_linked_cause(first,second,previous_trace=a,current_trace={**b,**changes}))
        for altered in (second.replace("suy giảm","có thể suy giảm"),
                        second.replace("Bến Mẫu","Bến Khác"),
                        second.replace("suy giảm","suy giảm năm 1900"),
                        second.replace("hoạt động giao thương Bến Mẫu suy giảm","điều đó đã xảy ra nhiều năm"),
                        second.replace("suy giảm","không suy giảm")):
            self.assertIsNone(render_linked_cause(first,altered,previous_trace=a,current_trace=b))
        self.assertIsNone(render_linked_cause(second,first,previous_trace=b,current_trace=a))
        self.assertEqual(render_linked_cause(first,second,previous_trace=a,current_trace=b,output_format="ARTICLE"),expected)

    def test_runtime_causal_chain_validity_and_tamper(self):
        place=subject("chain","Bến Mẫu")
        first="Hoạt động giao thương Bến Mẫu suy giảm vì luồng cảng bị bồi lắng nhiều năm."
        second="Nhiều công trình gỗ được bảo tồn vì hoạt động giao thương Bến Mẫu suy giảm."
        def annotated(cid,facet,raw):
            return claim(place,cid,facet,raw,claim_slot=cid,explanation_annotations=[{"aspect":"CAUSE","target_key":cid,
                 "request_keys":["nguyên nhân"],"excerpt":raw,"review_status":"ANNOTATED_EXISTING_REVIEWED_CLAIM"}])
        rows=[annotated("a","topic:09",first),annotated("b","topic:16",second)]
        q="Soạn lời thuyết minh sinh động tại điểm về lịch sử và di sản Bến Mẫu"
        result,report=answer(q,[place],rows,via_conversation=True)
        self.assertEqual(report["discourse_profile"]["reviewed_causal_chain_steps"],1)
        self.assertIn("Do hoạt động giao thương Bến Mẫu suy giảm, nhiều công trình gỗ được bảo tồn.",result["answer"])
        self.assertFalse(any("MISMATCH" in g for g in guide_delivery_review(q,["script"],result)["gaps"]))
        for mode in ("pointer","paragraph","scope"):
            changed=deepcopy(result)
            trace=changed["cognition"]["guide_quality"]["rendered_claims"][1]
            if mode=="pointer":
                trace["causal_chain_from"]="0"*64
            elif mode=="paragraph":
                lines=changed["answer"].splitlines(); idx=trace["answer_line_index"]
                lines[idx]="Do luồng cảng bồi lắng, mọi công trình gỗ được bảo tồn."
                trace["paragraph_sha256"]=sha256(lines[idx].encode()).hexdigest()
                changed["answer"]="\n".join(lines)
            else:
                for e in changed["knowledge_evidence"]:
                    if e.get("claim_key")=="topic:16":
                        e["valid_from"]="2020-01-01"
            self.assertIn("SYNTHESIS_RECONSTRUCTION_MISMATCH",guide_delivery_review(q,["script"],changed)["gaps"])
        rows[1].pop("explanation_annotations")
        r,p=answer(q,[place],rows,via_conversation=True)
        self.assertEqual(p["discourse_profile"]["reviewed_causal_chain_steps"],0)

    def test_content_planning_three_links_and_scope_barriers(self):
        first="Hoạt động giao thương Bến Mẫu suy giảm vì luồng cảng bị bồi lắng nhiều năm."
        second="Sự phát triển dịch vụ Bến Mẫu thu hẹp vì hoạt động giao thương Bến Mẫu suy giảm."
        third="Nhiều công trình gỗ Bến Mẫu được bảo tồn vì sự phát triển dịch vụ Bến Mẫu thu hẹp."
        def row(index,raw,facet="topic:09",entity="qa:x",year=None):
            return {"subject":(entity,"Bến Mẫu"),"facet":facet,"key":(entity,raw,year,"REVIEWED_EVIDENCE"),
                    "trace":{"entity_id":entity,"facet":facet,"event_year":year,"claim_ids":[str(index)],"reviewed_aspects":["CAUSE"],
                             "composition_operation":"VIVID_REVIEWED_CAUSE_QA"}}
        rows=[row(0,third),row(1,second),row(2,first)]
        order,p=plan_reviewed_causal_order(rows,{0,1,2})
        self.assertEqual(order,[2,1,0])
        self.assertEqual((p["linear_components"],p["longest_path_claims"],p["moved_claims"]),(1,3,2))
        # No cross-facet, cross-entity, date barrier or unselected premise.
        for changed in ([rows[0],row(1,second,facet="topic:16"),rows[2]],
                        [rows[0],row(1,second,entity="qa:y"),rows[2]],
                        [rows[0],row(1,second,year=1888),rows[2]],
                        [rows[0],row(1,second.replace("Bến Mẫu thu hẹp","Bến Mẫu thu hẹp năm 1888")),rows[2]]):
            self.assertEqual(plan_reviewed_causal_order(changed,{0,1,2})[0],[0,1,2])
        self.assertEqual(plan_reviewed_causal_order(rows,{0,2})[0],[0,2])
        branch=row(3,"Nhiều hoạt động buôn bán Bến Mẫu thu hẹp vì hoạt động giao thương Bến Mẫu suy giảm.")
        order,p=plan_reviewed_causal_order(rows+[branch],{0,1,2,3})
        self.assertEqual(order,[0,1,2,3]);self.assertEqual(p["ambiguous_components"],1)
        cycle=[row(0,first.replace("luồng cảng bị bồi lắng nhiều năm","nhiều công trình gỗ Bến Mẫu được bảo tồn")),rows[1],row(2,third)]
        order,p=plan_reviewed_causal_order(cycle,{0,1,2})
        self.assertEqual(order,[0,1,2]);self.assertEqual(p["ambiguous_components"],1)
        large=[row(i,first) for i in range(33)]
        self.assertEqual(plan_reviewed_causal_order(large,set(range(33)))[1]["bounded_fallback_runs"],1)

    def test_runtime_content_planning_reversed_three_claims(self):
        place=subject("contentplan","Bến Mẫu")
        first="Hoạt động giao thương Bến Mẫu suy giảm vì luồng cảng bị bồi lắng nhiều năm."
        second="Sự phát triển dịch vụ Bến Mẫu thu hẹp vì hoạt động giao thương Bến Mẫu suy giảm."
        third="Nhiều công trình gỗ Bến Mẫu được bảo tồn vì sự phát triển dịch vụ Bến Mẫu thu hẹp."
        rows=[]
        for cid,raw in (("a-third",third),("b-second",second),("c-first",first)):
            rows.append(claim(place,cid,"topic:09",raw,claim_slot=cid,explanation_annotations=[{"aspect":"CAUSE","target_key":cid,
                       "request_keys":["nguyên nhân"],"excerpt":raw,"review_status":"ANNOTATED_EXISTING_REVIEWED_CLAIM"}]))
        q="Soạn lời thuyết minh sinh động tại điểm về lịch sử Bến Mẫu"
        r,p=answer(q,[place],rows,via_conversation=True)
        self.assertEqual(p["causal_ordering"]["longest_path_claims"],3)
        self.assertEqual(p["discourse_profile"]["reviewed_causal_chain_steps"],2)
        self.assertEqual(p["fact_count"],3)
        self.assertEqual([row["claim_ids"][0] for row in p["rendered_claims"]],["qa:c-first","qa:b-second","qa:a-third"])
        self.assertFalse(any("MISMATCH" in g for g in guide_delivery_review(q,["script"],r)["gaps"]))
        q="Soạn bài viết thuyết minh sinh động về lịch sử Bến Mẫu"
        r,p=answer(q,[place],rows,via_conversation=True)
        self.assertEqual(p["format"],"ARTICLE")
        self.assertEqual(p["discourse_profile"]["reviewed_causal_chain_steps"],2)
        self.assertIn("Vì luồng cảng bị bồi lắng nhiều năm, hoạt động giao thương Bến Mẫu suy giảm.",r["answer"])
        self.assertNotIn("Vì sao",r["answer"])
        self.assertFalse(any("MISMATCH" in g for g in guide_delivery_review(q,["script"],r)["gaps"]))

    def test_source_coverage_does_not_claim_atomic_precision(self):
        place=subject("coverage","Bến Mẫu")
        raw="Nhà phố có kết cấu gỗ và mái ngói; đây là những chi tiết được ghi lại."
        q="Soạn lời thuyết minh sinh động tại điểm về kiến trúc Bến Mẫu"
        r,p=answer(q,[place],[claim(place,"source","topic:27",raw)],via_conversation=True)
        audit=guide_delivery_review(q,["script"],r)
        coverage=audit["source_coverage"]
        self.assertEqual(coverage["matched_claim_ids"],1)
        self.assertTrue(coverage["selected_trace_review_pass"])
        self.assertIsNone(coverage["atomic_factual_precision"])
        self.assertFalse(coverage["truth_verified"])
        changed=deepcopy(r)
        changed["cognition"]["guide_quality"]["rendered_claims"][0]["claim_ids"]=["qa:forged"]
        coverage=guide_delivery_review(q,["script"],changed)["source_coverage"]
        self.assertFalse(coverage["selected_trace_review_pass"])
        self.assertEqual(coverage["unmatched_claim_ids"],1)

    def test_requested_heritage_and_exclusion(self):
        place=subject("heritage","Bến Mẫu")
        history=claim(place,"h","topic:09","Tư liệu mẫu ghi nhận hoạt động trao đổi hàng hóa.")
        heritage=claim(place,"b","topic:16","Nhiều công trình gỗ ở bến mẫu được bảo tồn vì việc sửa chữa được ghi nhận.")
        q="Soạn lời thuyết minh sinh động về lịch sử và di sản Bến Mẫu"
        r,p=answer(q,[place],[history,heritage],via_conversation=True)
        self.assertEqual(p["requested_facets"],2)
        self.assertEqual(p["fact_count"],2)
        self.assertIn(heritage["value"],r["answer"])
        r,p=answer(q,[place],[history],via_conversation=True)
        self.assertTrue(any(x["facet"]=="topic:16" and x["reason"]=="MISSING_VERIFIED_FACT" for x in p["facet_gaps"]))
        r,p=answer(q+"; không cần di sản",[place],[history,heritage],via_conversation=True)
        self.assertNotIn(heritage["value"],r["answer"])

    def test_compiled_bridge_reconstructed_and_rejects_tampering(self):
        place=subject("bridge","Bến Mẫu")
        raw="Nhiều công trình gỗ ở bến mẫu được bảo tồn vì việc sửa chữa được ghi nhận."
        heritage=claim(place,"b","topic:16",raw,explanation_annotations=[{"aspect":"CAUSE","target_key":"conservation",
            "request_keys":["bảo tồn"],"excerpt":raw,"review_status":"ANNOTATED_EXISTING_REVIEWED_CLAIM"}])
        history=claim(place,"h","topic:09","Bến Mẫu là thương cảng hoạt động mạnh trong giai đoạn từ thế kỷ XV đến XIX; giao lưu với nhiều vùng.")
        q="Soạn lời thuyết minh sinh động tại điểm về lịch sử và di sản Bến Mẫu"
        r,p=answer(q,[place],[history,heritage],via_conversation=True)
        self.assertEqual(p["vivid_compiled_bridge_count"],1)
        self.assertIn("Vì sao nhiều công trình gỗ",r["answer"])
        self.assertFalse(any("MISMATCH" in g for g in guide_delivery_review(q,["script"],r)["gaps"]))
        changed=deepcopy(r)
        trace=changed["cognition"]["guide_quality"]["rendered_claims"][1]
        lines=changed["answer"].splitlines()
        index=trace["answer_line_index"]
        bridge=trace["vivid_context_bridge"]
        forged="Do thương cảng suy tàn, mọi nhà gỗ đều được giữ nguyên."
        lines[index]=lines[index].replace(bridge,forged)
        trace["vivid_context_bridge"]=forged
        trace["paragraph_sha256"]=sha256(lines[index].encode()).hexdigest()
        changed["answer"]="\n".join(lines)
        self.assertIn("SYNTHESIS_RECONSTRUCTION_MISMATCH",guide_delivery_review(q,["script"],changed)["gaps"])

    def test_default_style_and_unreviewed_roles_not_enriched(self):
        place=subject("ordinary","Bến Mẫu")
        text="Nhà phố có kết cấu gỗ và mái ngói; đây là những chi tiết được ghi lại."
        q="Soạn thuyết minh về kiến trúc Bến Mẫu"
        r,p=answer(q,[place],[claim(place,"a","topic:27",text)],via_conversation=True)
        self.assertIn(text,r["answer"])
        self.assertEqual(p["discourse_profile"]["explicit_reconstructions"],0)


if __name__=="__main__":
    unittest.main()
