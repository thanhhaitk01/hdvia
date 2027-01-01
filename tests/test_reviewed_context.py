"""Independent examples for retrieving a scoped, reviewed answer."""
from unittest import TestCase
from unittest.mock import Mock
from reviewed_question_recovery import recover
from test_request_envelopes import CLAIM
from test_reviewed_question_recovery import UNKNOWN, VERIFIED
from test_unaccented_reviewed import PLAIN, SUBJECT
from learning_recheck import reviewed_answer, traceable

def record(question="Ở Huế, chùa Hương Trà có mái màu gì?",
           value="Ở Huế, chùa Hương Trà có mái màu xanh.", scope="Mái chùa Hương Trà"):
    # Synthetic question and facts, never inserted into a ledger.
    urls = ["https://example.org/a","https://example.edu/b"]
    return {**CLAIM, "knowledge_id":"qa:curated", "question":question, "value":value,
            "entity":"Huế", "entity_id":"dst:hue", "domain":"CULTURE", "topic_id":"topic:18",
            "sources":urls, "provenance":[{**CLAIM["provenance"][0],"url":url,
             "topic_id":"topic:18","entity_id":"dst:hue"} for url in urls],
            "identity_resolution_status":"SAME_ENTITY_CONFIRMED","scope":scope,
            "origin_candidate_ids":[7], "curator_approved_for_publication":True,
            "rights_status":"ORIGINAL_FACT_SUMMARY_WITH_ATTRIBUTION"}

CITY = {"name":"Huế","entity_id":"dst:hue","is_geographic": True,"province":"Thành phố Huế"}
SITE = {"name":"Hương Trà","entity_id":"poi:site","is_geographic":True,"province":"Thành phố Huế"}
REC = {"purpose":"LOOKUP","entities":[CITY],"unresolved_specific":["chùa"]}

class ReviewedContextTests(TestCase):
    def lookup(self,row,query=None,rec=REC,answer_rec=REC,base=UNKNOWN,active=True,confirmation=True):
        self.confirm=Mock(return_value=confirmation)
        self.answer=Mock(return_value=UNKNOWN)
        return recover(query or row["question"],base,[row],self.answer,
                       recognize=lambda text: answer_rec if text==row["value"] else rec,
                       active=active,confirm=self.confirm)

    def test_exact_place_name_in_question_scope_and_evidence(self):
        row=record()
        self.assertTrue(traceable(self.lookup(row),row))
        self.confirm.assert_called_once()
        for rec in [{**REC,"ambiguities":["other"]},{**REC,"unresolved_specific":["other"]},
                    {**REC,"unresolved_geographic_mentions":["other"]},
                    {**REC,"entities":[SITE]}, {**REC,"purpose":"COMPARE"}]:
            self.assertIsNone(self.lookup(row,rec=rec))
        for bad in [dict(value="Ở Huế, chùa khác có mái xanh."),dict(publication_authorized=False),
                    dict(value="Thông tin chung về Huế."),dict(value="Chùa khác ở Huế có mái xanh."),
                    dict(origin_candidate_ids=[]),dict(curator_approved_for_publication=False)]:
            self.assertIsNone(self.lookup({**row,**bad}))
        self.assertIsNone(self.lookup(row,active=False))
        self.assertIsNone(self.lookup(row,confirmation=False))
        self.assertIsNone(self.lookup(row,base={**UNKNOWN,"answer_scope_gaps":["ẩm thực"]}))

    def test_implicit_locality_needs_independent_unique_approved_anchor(self):
        row=record("Khách xem tranh Hương Trà ở đâu?", "Ở Huế, tranh Hương Trà có tại xưởng.", "Tranh Hương Trà")
        empty={"purpose":"LOOKUP","entities":[]}
        self.assertTrue(traceable(self.lookup(row,rec=empty,answer_rec=SUBJECT),row))
        for rec in [empty,{**SUBJECT,"entities":[SITE]}, {**SUBJECT,"entities":[CITY,SITE]},
                    {**SUBJECT,"ambiguities":["unresolved"]}]:
            self.assertIsNone(self.lookup(row,rec=empty,answer_rec=rec))
        self.assertIsNone(self.lookup({**row,"scope":"Khác"},rec=empty,answer_rec=SUBJECT))

    def test_only_an_explicit_parent_can_qualify_the_site(self):
        row=record("Hương Trà ở Huế có gì?", "Hương Trà ở Huế có nhà xưa.", "Di tích Hương Trà")
        row.update(entity=SITE["name"],entity_id=SITE["entity_id"])
        for p in row["provenance"]:
            p["entity_id"]=row["entity_id"]
        pair={"purpose":"LOOKUP","entities":[SITE,CITY]}
        self.assertTrue(traceable(self.lookup(row,rec=pair,answer_rec=pair),row))
        for other in [{**CITY,"province":"Tỉnh khác"}, {**CITY,"name":"Địa điểm khác"}]:
            self.assertIsNone(self.lookup(row,rec={**pair,"entities":[SITE,other]},answer_rec=pair))

    def test_recheck_original_date_requirement_after_plain_replay(self):
        self.answer=Mock(return_value={**VERIFIED,"knowledge_evidence":[
            {**VERIFIED["knowledge_evidence"][0],"subject":CLAIM["heritage_subject"]}]})
        base={**UNKNOWN,"answer_scope_gaps":["năm UNESCO ghi danh"],"scope_incomplete":True}
        def retry(**extra):
            return recover(PLAIN,{**base,**extra},[CLAIM],self.answer,
                           recognize=Mock(return_value=SUBJECT),active=True,confirm=Mock(return_value=True))
        self.assertTrue(traceable(retry(), CLAIM))
        self.assertIsNone(retry(answer_scope_gaps=["năm UNESCO ghi danh","khác"]))
        self.assertIsNone(retry(answer_scope_gaps=[]))
        self.answer.return_value={**VERIFIED,"knowledge_evidence":[
            {**VERIFIED["knowledge_evidence"][0],"fact":"Năm công bố bài viết là năm 1993."}]}
        self.assertIsNone(retry())

    def test_no_dynamic_or_partial_food_claim(self):
        for question in ["Hôm nay ở Huế có mở cửa không?", "Huế có giá vé bao nhiêu?",
                         "Tại Huế, món nào an toàn với người dị ứng?", "Món ở Huế có giá hiện tại bao nhiêu?"]:
            row=record(question)
            row.update(domain="FOOD",topic_id="topic:26")
            for p in row["provenance"]:
                p["topic_id"]="topic:26"
            self.assertIsNone(self.lookup(row,rec=SUBJECT,answer_rec=SUBJECT))

    def test_polite_prefix_never_drops_a_clause_or_uses_remote_research(self):
        row=record()
        for prefix in ("Cho mình hỏi, ", "Xin hỏi: ", "Bạn cho tôi hỏi "):
            query=prefix+row['question']
            self.assertTrue(traceable(self.lookup(row,query=query),row))
            self.answer.assert_called_once_with(row["question"])
            self.assertIsNone(self.lookup(row,query=query+" Còn giờ mở cửa?"))
            self.assertIsNone(self.lookup(row,query=query,active=False))
        self.assertIsNone(self.lookup(row,query="Không hỏi: "+row["question"]))

    def test_repeated_city_does_not_establish_a_site(self):
        row=record("Ở Đà Nẵng, chùa Linh Ứng có mái màu gì?",
                   "Ở Đà Nẵng, chùa Pháp Lâm có mái màu xanh.", "Mái chùa Linh Ứng Đà Nẵng")
        row.update(entity="Đà Nẵng",entity_id="dst:da-nang")
        for p in row["provenance"]:
            p["entity_id"]=row["entity_id"]
        rec={**REC,"entities":[{**CITY,"entity_id":"dst:da-nang","name":"Đà Nẵng"}]}
        self.assertIsNone(self.lookup(row,rec=rec,answer_rec=rec))

    def test_no_second_attempt_to_remove_new_gaps(self):
        row=record()
        for prefix in ("Cho mình hỏi ", "Một vị khách đặt câu hỏi: "):
            for change in (dict(scope_incomplete=True,answer_scope_gaps=["màu mái"]),
                           dict(operational_evidence=[{}]),dict(data_status="PARTIAL")):
                retry=Mock(return_value={**UNKNOWN,**change})
                got=recover(prefix+row["question"],UNKNOWN,[row],retry,recognize=Mock(return_value=REC),
                            active=True,confirm=Mock(return_value=True))
                self.assertIsNone(got)

    def test_stale_citations_and_unreconciled_entities_are_not_authority(self):
        row=record()
        for bad in [{"revision":1},{"synthetic":True},{"reference_only":True}]:
            changed={**row,"provenance":[{**c,**bad} for c in row["provenance"]]}
            self.assertIsNone(self.lookup(changed))
        pending={**REC,"unresolved_specific":[],"entities":[
            {**CITY,"recognition_status":"PENDING_OFFICIAL_RECONCILIATION"}]}
        self.assertIsNone(self.lookup(row,rec=pending))

    def test_local_food_answer_needs_the_same_reviewed_place(self):
        row=record("Bánh mẫu ở Huế có hình gì?","Ở Huế, bánh mẫu có hình tròn.","Hình dáng bánh mẫu")
        row.update(domain="FOOD",topic_id="topic:26")
        for p in row["provenance"]:
            p["topic_id"]="topic:26"
        self.assertTrue(traceable(self.lookup(row,rec=SUBJECT,answer_rec=SUBJECT),row))
        self.assertIsNone(self.lookup(row,rec=SUBJECT,answer_rec={**SUBJECT,"entities":[SITE]}))
        self.assertIsNone(self.lookup({**row,"sources":row["sources"][:1]},rec=SUBJECT,answer_rec=SUBJECT))

    def test_complete_approved_record_for_a_verified_excerpt_only(self):
        row=record(value="Ở Huế, chùa Hương Trà có mái màu xanh. Mái lợp ngói.")
        excerpt="Ở Huế, chùa Hương Trà có mái màu xanh."
        full=reviewed_answer(row)
        ev={**full["knowledge_evidence"][0],"fact":excerpt}
        def replay(evidence=ev,**changes):
            answer=Mock(return_value={**UNKNOWN, **full, "answer":excerpt,
                                       "knowledge_evidence":[evidence], **changes})
            return recover("Một vị khách đặt câu hỏi: "+row["question"],
                           UNKNOWN,[row],answer,recognize=Mock(return_value=REC),
                           active=True,confirm=Mock(return_value=True))
        self.assertTrue(traceable(replay(),row))
        for bad in ({"fact":"Một kết luận khác."},{"claim_ids":["another"]},
                    {"claim_revisions":[{"knowledge_id":row["knowledge_id"],"revision":1}]},
                    {"source_urls":["https://example.net/wrong"]}):
            self.assertIsNone(replay({**ev,**bad}))
        for invalid in ({"data_status":"PARTIAL"},{"answer_scope_gaps":["thiếu"]},{"scope_incomplete":True},
                        {"operational_evidence":[{}]},{"answer":"Chưa rõ"}):
            self.assertIsNone(replay(**invalid))
