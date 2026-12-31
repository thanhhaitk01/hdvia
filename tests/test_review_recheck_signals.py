"""Prior notes must survive a source recheck, without disclosing any text."""
from hashlib import sha256
from unittest import TestCase

from qa.overview_gap_inventory import inventory
from qa.overview_source_review import draft_key, review_index
from test_overview_source_review import _bytes, _claim, _source, SHA, HOLD


class RecheckSignals(TestCase):
    def setUp(self):
        self.rows = [_claim()]
        self.proposal = dict(**HOLD, entity_id="dst:hue", entity="Huế", topic_id="topic:09",
                             domain="HISTORY", scope="PRIVATE", question="PRIVATE_Q", value="PRIVATE_VALUE",
                             required_claim_scopes=[dict(entity_id="dst:hue", topic_id="topic:09")],
                             provenance=[_source("?item=1")])
        self.proposal["draft_sha256"] = draft_key(self.proposal)
        self.pack = dict(**HOLD, schema="HDVIA-95-research-handoff-v1", private=True,
                         development_snapshot=inventory(self.rows, SHA)["development_snapshot"])
        self.raw = _bytes(dict(self.pack, proposals=[self.proposal]))
        self.binding = dict(filename="sample.json",sha256=sha256(self.raw).hexdigest())

    def index(self, *checks):
        other = dict(self.pack, prior_packs=[self.binding], existing_source_recheck=[
            {**HOLD, "entity_id":"dst:hue", "topic_id":"topic:09", "original_pack":"sample.json",
             "draft_sha256":self.proposal["draft_sha256"], **r} for r in checks])
        return review_index(self.rows,SHA,[self.raw,_bytes(other),self.raw])

    def test_merge_cautions_and_group_by_document_not_url_count(self):
        a = dict(provenance=[dict(_source("?item=1#loc"),read_scope="INDEXED_EXCERPT_ONLY")],
                 notes=["PRIVATE"], attention=["PRIVATE"], original_pack_sha256=self.binding["sha256"])
        b = dict(provenance=[dict(_source("?item=1"),requires_reopen=True),_source("?item=9")])
        result = self.index(a, b)
        item, = result["items"]
        review = item["recheck"]
        self.assertEqual(review["records"],2)
        self.assertEqual(review["documents_to_reopen"],1)
        self.assertEqual(review["additional_documents"],1)
        self.assertEqual(review["notes_at"],[1])
        self.assertEqual(review["attention_at"],[1])
        self.assertEqual(item["distinct_documents"],2)
        self.assertEqual(len(item["pointers"]),4)
        self.assertEqual(result["summary"]["drafts_rechecked"],1)
        self.assertEqual(result["summary"]["drafts_to_reopen"],1)
        self.assertEqual(result["summary"]["drafts_with_recheck_notes"],1)
        self.assertEqual(item["status"],"HOLD_REVIEW")
        self.assertFalse(item["publication_authorized"])
        self.assertNotIn("PRIVATE",str(result))
        self.assertNotIn("example.org",str(result))

    def test_snippet_variant_is_not_a_full_read(self):
        result = self.index(dict(provenance=[dict(_source("s"),read_scope="INDEX_SNIPPET_ONLY")]))
        self.assertTrue(result["items"][0]["pointers"][1]["excerpt_only"])
        self.assertEqual(result["summary"]["drafts_to_reopen"],1)

    def test_supplement_alone_is_not_a_recheck(self):
        ref = dict(**HOLD, **_source("?item=2"), entity_id="dst:hue", topic_id="topic:09",
                   draft_sha256=self.proposal["draft_sha256"])
        extra = dict(self.pack, schema="HDVIA-95-supplement-handoff-v1", base_pack=self.binding,
                     source_supplement=[ref])
        result = review_index(self.rows,SHA,[_bytes(extra),self.raw])
        self.assertEqual(result["summary"]["drafts_rechecked"],0)
        self.assertEqual(result["items"][0]["recheck"]["additional_documents"],0)
        self.assertEqual(result["items"][0]["distinct_documents"],2)

    def test_reject_conflicting_explicit_pin(self):
        with self.assertRaises(ValueError):
            self.index(dict(provenance=[_source("s")], original_pack_sha256="f"*64))

    def test_fact_offsets_distinguish_context_and_snippets(self):
        refs = [dict(_source("?item=2"),source_number=1),
                dict(_source("?item=3"),source_number=2,read_scope="INDEX_SNIPPET_ONLY"),
                dict(_source("?item=4"),source_number=3)]
        item = dict(**HOLD, fact="PRIVATE", source_numbers=[2,1], other_context=[3])
        pack = dict(provenance=refs, fact_checks=[item])
        data = self.index(dict(provenance=[_source("?item=5")]), pack)
        draft, = data["items"]
        fact, = draft["recheck"]["fact_links"]
        self.assertEqual(fact["support_at"], [3,2])
        self.assertEqual(fact["context_at"], [4])
        self.assertEqual(fact["reopen_at"], [3])
        self.assertEqual(fact["index"], 0)
        self.assertEqual(data["summary"]["fact_links"],1)
        self.assertNotIn("PRIVATE",str(data))
        self.assertNotIn("example.org",str(data))

    def test_reject_bad_positions_and_promotion_in_fact(self):
        refs = [dict(_source("?item=2"),source_number=1),dict(_source("?item=3"),source_number=2)]
        for invalid in (dict(source_numbers=[0]),dict(source_numbers=[True]),dict(source_numbers=[1,1]),
                        dict(source_numbers=[3]),dict(source_numbers=[]),dict(other_context=[1]),
                        dict(publication_authorized=True),dict(verified=True),dict(score_credit=1),
                        dict(direct_section_numbers=[2])):
            fact = {**HOLD,"fact":"text","source_numbers":[1],"other_context":[],**invalid}
            with self.subTest(invalid=invalid),self.assertRaises(ValueError):
                self.index(dict(provenance=refs,fact_checks=[fact]))
        with self.assertRaises(ValueError):
            self.index(dict(provenance=refs[::-1],fact_checks=[dict(**HOLD,fact="text",source_numbers=[1])]))

    def test_contrary_supplement_survives_repeated_documents(self):
        ref = dict(**HOLD, **_source("?item=1#other"), entity_id="dst:hue", topic_id="topic:09",
                   draft_sha256=self.proposal["draft_sha256"], relation="CONTRARY")
        extra = dict(self.pack, schema="HDVIA-95-supplement-handoff-v1", base_pack=self.binding,
                     source_supplement=[ref, dict(ref, relation="REVIEW_LEAD_ONLY", url=ref["url"]+"2")])
        result = review_index(self.rows, SHA, [_bytes(extra), self.raw, _bytes(extra)])
        item, = result["items"]
        self.assertEqual(item["distinct_documents"],1)
        self.assertEqual(item["source_alerts"]["contrary_at"], [1])
        self.assertEqual(item["source_alerts"]["same_document_at"], [[0,1,2]])
        self.assertEqual(result["summary"]["drafts_with_contrary_sources"],1)
        self.assertFalse(item["publication_authorized"])
        self.assertNotIn("example.org",str(result))

    def test_contrary_fact_is_not_support_or_context(self):
        refs = [dict(_source("?item=2"),source_number=1),
                dict(_source("?item=3"),source_number=2,relation="CONTRARY")]
        fact = dict(**HOLD,fact="PRIVATE",source_numbers=[1],contrary_numbers=[2])
        data = self.index(dict(provenance=refs,fact_checks=[fact]))
        item, = data["items"]
        link, = item["recheck"]["fact_links"]
        self.assertEqual(link["contrary_at"],[2])
        self.assertEqual(link["support_at"],[1])
        self.assertEqual(link["context_at"],[])
        self.assertEqual(data["summary"]["facts_with_contrary_sources"],1)
        self.assertEqual(item["source_alerts"]["contrary_at"],[2])
        for change in (dict(contrary_numbers=[1]),dict(contrary_numbers=[True]),
                       dict(contrary_numbers=[3]),dict(other_context=[2]),
                       dict(source_numbers=[2],contrary_numbers=[])):
            with self.subTest(change=change),self.assertRaises(ValueError):
                self.index(dict(provenance=refs,fact_checks=[{**fact,**change}]))

    def test_unknown_relation_or_credit_cannot_enter_the_index(self):
        for change in (dict(relation="PRIVATE"),dict(relation=None),dict(relation=["CONTRARY"]),
                       dict(score_credit=1),dict(score_credit=True)):
            with self.subTest(change=change),self.assertRaises(ValueError):
                self.index(dict(provenance=[dict(_source("?item=7"),**change)]))

    def test_fact_document_reuse_does_not_inflate_distinct_support(self):
        refs = [dict(_source("?item=2"),source_number=1),
                dict(_source("?item=2&utm_source=s"),source_number=2),
                dict(_source("?item=21"),source_number=3)]
        entry = dict(**HOLD,fact="PRIVATE",source_numbers=[1,2],other_context=[3])
        item, = self.index(dict(provenance=refs,fact_checks=[entry]))["items"]
        link, = item["recheck"]["fact_links"]
        self.assertEqual(link["distinct_support_documents"],1)
        self.assertEqual(item["source_alerts"]["same_document_at"],[[1,2]])
        self.assertEqual(item["source_alerts"]["contrary_at"],[])

    def test_fact_disagreement_only_applies_to_the_disputed_detail(self):
        refs = [dict(_source("?item=3"),source_number=1),dict(_source("?item=4"),source_number=2)]
        common = dict(**HOLD,fact="PRIVATE_YEAR",source_numbers=[1,2])
        disputed = dict(**HOLD,fact="PRIVATE_DAY",source_numbers=[1],contrary_numbers=[2])
        item, = self.index(dict(provenance=refs,fact_checks=[common,disputed]))["items"]
        year, day = item["recheck"]["fact_links"]
        self.assertEqual(year["contrary_at"],[])
        self.assertEqual(year["distinct_support_documents"],2)
        self.assertEqual(day["contrary_at"],[2])
        self.assertEqual(item["source_alerts"]["contrary_at"],[2])

    def supplement(self, **changes):
        flag = dict(entity_id="dst:hue", entity="Huế", topic_id="topic:09", note="PRIVATE",
                    draft_sha256=self.proposal["draft_sha256"])
        pack = dict(self.pack, schema="HDVIA-95-supplement-handoff-v1", base_pack=self.binding,
                    review_flags=[flag])
        pack.update(changes)
        return pack

    def test_flag_survives_without_extra_urls_and_is_not_a_source(self):
        extra = _bytes(self.supplement())
        data = review_index(self.rows, SHA, [extra,self.raw,extra])
        draft, = data["items"]
        self.assertEqual(draft["source_alerts"]["review_flags"],
                         [dict(pack_sha256=sha256(extra).hexdigest(), section="review_flags",index=0)])
        self.assertEqual(data["summary"]["drafts_with_review_flags"],1)
        self.assertEqual(data["summary"]["pointers"],1)
        self.assertEqual(draft["recheck"]["records"],0)
        self.assertNotIn("PRIVATE",str(data))

    def test_flags_require_exact_parent_scope_and_hold(self):
        pack = self.supplement()
        for override in (dict(draft_sha256="1"*64),dict(entity="Huê"),dict(topic_id="topic:26"),
                         dict(entity_id="dst:other"), dict(note=" "), dict(approved=True),
                         dict(related_entity_id="other"),dict(score_credit=1),dict(verified=True)):
            with self.subTest(change=override),self.assertRaises(ValueError):
                flag = {**pack["review_flags"][0],**override}
                review_index(self.rows,SHA,[self.raw,_bytes(self.supplement(review_flags=[flag]))])
        for bad in (dict(base_pack=dict(sha256="0"*64)),dict(review_flags=[None]),dict(review_flags={})):
            with self.subTest(bad=bad),self.assertRaises(ValueError):
                review_index(self.rows,SHA,[self.raw,_bytes(self.supplement(**bad))])

    def test_source_limits_link_to_original_position_only(self):
        ref = dict(**HOLD, **_source("?item=4"), entity_id="dst:hue", topic_id="topic:09",
                   draft_sha256=self.proposal["draft_sha256"], limits="PRIVATE")
        extra = self.supplement(source_supplement=[ref,dict(ref,url="https://example.org/t",limits="")])
        data = review_index(self.rows,SHA,[self.raw,_bytes(extra)])
        item, = data["items"]
        self.assertEqual(item["source_alerts"]["supplement_limits_at"],[1])
        self.assertEqual(item["pointers"][1]["index"],0)
        self.assertEqual(item["distinct_documents"],3)
        self.assertNotIn("PRIVATE",str(data))

    def draft_index(self, **changes):
        updated = {**self.proposal,**changes}
        return review_index(self.rows,SHA,[_bytes(dict(self.pack,proposals=[updated]))])

    def test_original_note_and_comparison_are_not_new_sources(self):
        data = self.draft_index(review_notes=["PRIVATE_A","PRIVATE_B"],review_route="RECHECK_CONFLICT",
                                queued_comparisons=[dict(id="PRIVATE_ID",subject="PRIVATE_SUBJECT")])
        entry, = data["items"]
        alerts = entry["draft_alerts"]
        self.assertEqual(alerts["note_indices"],[0,1])
        self.assertEqual(alerts["comparison_indices"],[0])
        self.assertEqual(alerts["route"],"RECHECK_CONFLICT")
        self.assertEqual(entry["scope_action"],"RESEARCH_MISSING")
        self.assertEqual(data["summary"]["pointers"],1)
        self.assertEqual(data["summary"]["drafts_with_notes"],1)
        self.assertNotIn("PRIVATE",str(data))

    def test_audit_indices_are_local_to_original_sources(self):
        refs = [_source("?item=1"),_source("?item=2"),_source("?item=3")]
        audit = dict(**HOLD, insufficient_sources=[2], pairs=[dict(pair=[1,3],flag=True)])
        data = self.draft_index(provenance=refs,source_overlap_audit=audit)
        entry, = data["items"]
        alerts = entry["draft_alerts"]
        self.assertEqual(alerts["insufficient_at"],[1])
        self.assertEqual(alerts["overlap_at"],[[0,2]])
        self.assertEqual(data["summary"]["drafts_with_overlap"],1)
        self.assertEqual(data["summary"]["drafts_with_short_excerpts"],1)
        self.assertEqual(entry["distinct_documents"],3)
        self.assertFalse(entry["publication_authorized"])

    def test_invalid_draft_notes_or_overlap_indices_are_rejected(self):
        refs = [_source("?item=1"),_source("?item=2")]
        for changes in (dict(review_route="PUBLISH"),dict(review_notes="PRIVATE"),
                        dict(review_notes=[None]),dict(queued_comparisons=["PRIVATE"]),
                        dict(score_credit=1),dict(source_overlap_audit=dict(approved=True)),
                        dict(source_overlap_audit=dict(insufficient_sources=[0],pairs=[]))):
            with self.subTest(changes=changes),self.assertRaises(ValueError):
                self.draft_index(**changes)
        for pair in ([1,True],[1,1],[0,1],[1,3],[1,2,3]):
            audit = dict(insufficient_sources=[],pairs=[dict(pair=pair,flag=True)])
            with self.subTest(pair=pair),self.assertRaises(ValueError):
                self.draft_index(provenance=refs,source_overlap_audit=audit)

    def test_fact_scope_must_match_the_pinned_draft_even_without_parent_labels(self):
        ref = dict(_source("?item=2"), source_number=1)
        fact = dict(fact="PRIVATE", source_numbers=[1], domain="HISTORY", entity="Huế")
        check = dict(provenance=[ref], fact_checks=[fact])
        self.assertEqual(self.index(check)["summary"]["fact_links"], 1)
        for change in (dict(entity_id="dst:other"), dict(entity="Hue"), dict(domain="FOOD"),
                       dict(topic_id="topic:26"), dict(required_claim_scopes=[]),
                       dict(related_entity_id="dst:other"), dict(national_scope_id="nation"),
                       dict(claim_slot="other"), dict(draft_sha256="0"*64)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.index(dict(check, fact_checks=[dict(fact, **change)]))

    def test_recheck_cannot_claim_credit_for_a_held_record(self):
        for score in (True, False, 0.0, 1, -1, "0"):
            with self.subTest(score=score), self.assertRaises(ValueError):
                self.index(dict(provenance=[_source("?item=2")], score_credit=score))

    def test_fact_only_reopening_counts_the_draft_once_and_no_documents(self):
        ref = dict(_source("?item=2"), source_number=1)
        fact = dict(fact="PRIVATE", source_numbers=[1], requires_reopen=True)
        result = self.index(dict(provenance=[ref], fact_checks=[fact, dict(fact, fact="SECOND")]))
        self.assertEqual(result["summary"]["facts_to_reopen"], 2)
        self.assertEqual(result["summary"]["drafts_to_reopen"], 1)
        item, = result["items"]
        self.assertEqual(item["recheck"]["documents_to_reopen"], 0)
        self.assertEqual(item["source_alerts"]["reopen_at"], [])
        self.assertNotIn("PRIVATE", str(result))

    def test_original_and_supplement_reopening_survive_later_reads(self):
        draft = self.draft_index(provenance=[
            dict(_source("?item=1"), requires_reopen=True),
            dict(_source("?item=2"), read_scope="INDEX_SNIPPET_ONLY")])
        self.assertEqual(draft["summary"]["drafts_to_reopen"], 1)
        self.assertEqual(draft["items"][0]["source_alerts"]["reopen_at"], [0, 1])
        self.assertEqual(draft["summary"]["drafts_rechecked"], 0)
        ref = dict(**HOLD, **_source("?item=3"), entity_id="dst:hue", topic_id="topic:09",
                   draft_sha256=self.proposal["draft_sha256"], requires_reopen=True)
        pack = dict(self.pack, schema="HDVIA-95-supplement-handoff-v1", base_pack=self.binding,
                    source_supplement=[ref, dict(ref, requires_reopen=False)])
        result = review_index(self.rows, SHA, [self.raw, _bytes(pack)])
        item, = result["items"]
        self.assertEqual(item["source_alerts"]["reopen_at"], [1])
        self.assertEqual(result["summary"]["drafts_to_reopen"], 1)
        self.assertEqual(item["recheck"]["documents_to_reopen"], 0)

    def test_invalid_reopen_signals_are_rejected(self):
        ref = dict(_source("?item=3"), source_number=1)
        for bad in (1, "false", None, []):
            with self.subTest(where="fact", bad=bad), self.assertRaises(ValueError):
                self.index(dict(provenance=[ref], fact_checks=[
                    dict(fact="PRIVATE", source_numbers=[1], requires_reopen=bad)]))
            with self.subTest(where="source", bad=bad), self.assertRaises(ValueError):
                self.index(dict(provenance=[dict(ref, requires_reopen=bad)]))

    def failure(self, **changes):
        return {**HOLD, "url":_source("?item=1")["url"], "attempted_at":"2020-01-01",
                "outcome":"FULL_TEXT_UNAVAILABLE", "score_credit":0, **changes}

    def test_failed_read_points_back_without_new_evidence_or_credit(self):
        failed = self.failure(url=_source("?item=1&utm_source=sample#part")["url"])
        row = dict(provenance=[_source("?item=2")], failed_reopens=[failed, failed])
        later = dict(provenance=[_source("?item=1")])
        data = self.index(row, later)
        item, = data["items"]
        self.assertEqual(item["source_alerts"]["failed_reopen_at"], [0, 2])
        self.assertEqual(item["source_alerts"]["reopen_at"], [0, 2])
        self.assertEqual(data["summary"]["drafts_to_reopen"], 1)
        self.assertEqual(data["summary"]["pointers"], 3)
        self.assertEqual(item["recheck"]["additional_documents"], 1)
        self.assertEqual(item["recheck"]["documents_to_reopen"], 0)
        self.assertNotIn("example.org", str(data))
        self.assertFalse(item["publication_authorized"])

    def test_failed_reopen_can_link_an_earlier_check_without_an_original_match(self):
        first = dict(provenance=[dict(_source("?item=2"), requires_reopen=True)])
        second = dict(provenance=[_source("?item=3")],
                      failed_reopens=[self.failure(url=_source("?item=2")["url"])])
        item, = self.index(first, second)["items"]
        self.assertEqual(item["source_alerts"]["failed_reopen_at"], [1])
        self.assertEqual(item["source_alerts"]["reopen_at"], [1])

    def test_failed_reopen_requires_a_matching_document_scope_date_and_hold(self):
        for change in (dict(url=_source("?item=9")["url"]), dict(url=None),
                       dict(outcome="SUCCESS"), dict(attempted_at="2999-12-31"),
                       dict(attempted_at="invalid"), dict(attempted_at=None),
                       dict(requires_reopen=False), dict(entity_id="dst:other"),
                       dict(topic_id="topic:26"), dict(domain="FOOD"), dict(approved=True),
                       dict(score_credit=True), dict(publication_authorized=True)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.index(dict(provenance=[_source("?item=2")], failed_reopens=[self.failure(**change)]))
        for bad in (None, {}, [None]):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.index(dict(provenance=[_source("?item=2")], failed_reopens=bad))

    def test_recheck_comparison_positions_belong_to_the_comparison_not_provenance(self):
        audit = dict(**HOLD, insufficient_sources=[3], pairs=[dict(pair=[1, 2], flag=True)])
        comparison = dict(source_keys=["old_PRIVATE", "new_PRIVATE", "other_PRIVATE"], comparison=audit)
        check = dict(provenance=[dict(_source("?item=2"), comparison_key="new_PRIVATE")],
                     excerpt_comparison=comparison)
        data = self.index(dict(provenance=[_source("?item=3")]), check)
        item, = data["items"]
        self.assertEqual(item["recheck"]["excerpt_alerts"], [
            dict(row_at=2, keyed=True, insufficient_indices=[2], overlap_indices=[[0, 1]])])
        self.assertEqual(len(item["pointers"]), 3)
        self.assertNotIn("PRIVATE", str(data))

    def test_legacy_comparison_stays_local_and_rejects_bad_indices_or_credit(self):
        audit = dict(insufficient_sources=[2], pairs=[])
        check = dict(provenance=[_source("?item=2"), _source("?item=3")])
        def run(**changes):
            comparison = {**dict(line_ranges=[[1, 3], [4, 6]], comparison=audit), **changes}
            return self.index(dict(check, excerpt_comparison=comparison))
        item, = run()["items"]
        self.assertEqual(item["recheck"]["excerpt_alerts"], [
            dict(row_at=1, keyed=False, insufficient_indices=[1], overlap_indices=[])])
        for invalid in (dict(source_keys=["a", "a"]), dict(source_keys=[None, "b"]),
                        dict(verified=True), dict(comparison=dict(audit, score_credit=1)),
                        dict(comparison=dict(audit, insufficient_sources=[3])),
                        dict(comparison=dict(audit, pairs=[dict(pair=[True, 2], flag=True)]))):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                run(**invalid)

    def followup(self, **changes):
        row = dict(**HOLD, entity_id="dst:hue", topic_id="topic:09",
                   original_pack="sample.json", draft_sha256=self.proposal["draft_sha256"],
                   source_index=0, url=self.proposal["provenance"][0]["url"],
                   summary="PRIVATE", replacement_candidates=["https://example.org/replacement"])
        row.update(changes)
        return dict(self.pack, prior_packs=[self.binding], source_quality_followup=row)

    def test_quality_notice_flags_repeated_document_not_other_items(self):
        note = _bytes(self.followup())
        row = dict(**HOLD, entity_id="dst:hue", topic_id="topic:09",
                   original_pack="sample.json", draft_sha256=self.proposal["draft_sha256"],
                   provenance=[dict(_source("?item=1#p"), source_number=1),
                               dict(_source("?item=2"), source_number=2)],
                   fact_checks=[dict(fact="PRIVATE", source_numbers=[n]) for n in (1, 2)])
        checks = _bytes(dict(self.pack, prior_packs=[self.binding], existing_source_recheck=[row]))
        data = review_index(self.rows, SHA, [note, self.raw, checks, note])
        self.assertEqual(data, review_index(self.rows, SHA, [checks, self.raw, note]))
        entry, = data["items"]
        self.assertEqual(entry["source_alerts"]["reopen_at"], [0, 1])
        self.assertEqual(entry["source_alerts"]["failed_reopen_at"], [])
        self.assertEqual(entry["source_alerts"]["quality_followups"],
                         [dict(pack_sha256=sha256(note).hexdigest(), source_index=0)])
        self.assertEqual(data["summary"]["pointers"], 3)
        self.assertEqual(data["summary"]["facts_to_reopen"], 1)
        self.assertEqual(entry["recheck"]["documents_to_reopen"], 1)
        self.assertEqual(entry["recheck"]["fact_links"][0]["reopen_at"], [1])
        self.assertFalse(entry["recheck"]["fact_links"][1]["requires_reopen"])
        self.assertNotIn("PRIVATE", str(data))
        self.assertNotIn("example.org", str(data))

    def test_quality_notice_is_bound_to_original_held_source(self):
        pointer = self.index()["items"][0]["pointers"][0]
        valid = self.followup(original_pointer=pointer)
        data = review_index(self.rows, SHA, [self.raw, _bytes(valid)])
        self.assertEqual(data["summary"]["drafts_to_reopen"], 1)
        self.assertEqual(data["summary"]["pointers"], 1)
        for changes in (dict(source_index=False), dict(source_index=-1), dict(source_index=1),
                        dict(original_pointer={**pointer, "index":1}), dict(url="https://example.org/other"),
                        dict(draft_sha256="0"*64), dict(topic_id="topic:27"), dict(applied=True),
                        dict(publication_authorized=True), dict(original_pack="other.json")):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                review_index(self.rows, SHA, [self.raw, _bytes(self.followup(**changes))])
        for ancestry in ([], [self.binding, self.binding], [dict(self.binding, sha256="0"*64)]):
            with self.assertRaises(ValueError):
                review_index(self.rows, SHA, [self.raw, _bytes(dict(valid, prior_packs=ancestry))])


class DirectReadReports(TestCase):
    def setUp(self):
        self.rows = [_claim()]
        self.pack = dict(**HOLD, schema="HDVIA-95-research-handoff-v1", private=True,
                         development_snapshot=inventory(self.rows, SHA)["development_snapshot"])
        self.source = dict(_source("?item=1"), requires_reopen=True)
        draft = dict(**HOLD, entity_id="dst:hue", entity="Huế", topic_id="topic:09",
                     domain="HISTORY", scope="PRIVATE", question="PRIVATE_Q", value="PRIVATE_VALUE",
                     required_claim_scopes=[dict(entity_id="dst:hue", topic_id="topic:09")],
                     provenance=[self.source])
        draft["draft_sha256"] = draft_key(draft)
        self.raw = _bytes(dict(self.pack, proposals=[draft]))
        pointer = review_index(self.rows, SHA, [self.raw])["items"][0]["pointers"][0]
        self.report = dict(_source("?item=1"), **HOLD, entity_id="dst:hue", topic_id="topic:09",
                           draft_sha256=draft["draft_sha256"], prior_pointers=[pointer],
                           outcome="DIRECT_FULL_TEXT_READ")

    def index(self, reports):
        raw = _bytes(dict(self.pack, additional_verification=reports))
        return review_index(self.rows, SHA, [raw, self.raw, raw])

    def test_read_after_failure_is_a_locator_only(self):
        result = self.index([dict(self.report, outcome="ALTERNATE_URL_SAME_ARTICLE"), self.report])
        item, = result["items"]
        notice, = item["direct_read_reports"]
        self.assertEqual(notice["pointer_positions"], [0])
        self.assertEqual(notice["index"], 1)
        self.assertEqual(notice["section"], "additional_verification")
        self.assertEqual(item["source_alerts"]["reopen_at"], [0])
        self.assertEqual(result["summary"], self.index([])["summary"])
        self.assertFalse(item["publication_authorized"])
        self.assertNotIn("PRIVATE", str(result))
        self.assertNotIn("example.org", str(result))

    def test_reject_unbound_or_elevated_direct_read(self):
        pointer, = self.report["prior_pointers"]
        for changes in (dict(entity_id="dst:other"), dict(draft_sha256="f"*64),
                        dict(url=self.source["url"]+"#other"), dict(publication_authorized=True),
                        dict(accessed_at="not-a-date"), dict(prior_pointers=[]),
                        dict(prior_pointers=[dict(pointer, source_index=False)]),
                        dict(prior_pointers=[pointer, pointer])):
            with self.subTest(fields=list(changes)), self.assertRaises(ValueError):
                self.index([dict(self.report, **changes)])
