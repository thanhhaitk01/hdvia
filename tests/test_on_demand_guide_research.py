"""Live-lane regression tests: no real provider or production writes."""
import sqlite3
from types import SimpleNamespace

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from knowledge_recognition import recognize
from research_brain import ResearchBrain
from scoped_article_research import _spans
import on_demand_guide_research as lane

TOPICS = ["overview","topic:01","topic:09","topic:31/migration","topic:27","topic:18","topic:36"]


def questions():
    entities = recognize("Đà Nẵng")["entities"]
    assert len(entities)==1
    typed = {"action":"GUIDE_SCRIPT","matrix":[
        {"entity_id":entities[0]["entity_id"],"topic_id":t,"state":"MISSING"} for t in TOPICS]}
    old = ResearchBrain().answer_gap_questions(typed,{},entities)
    new = ResearchBrain().answer_gap_questions(typed,{},entities,guide_full_scope=True)
    assert len(old)==6 and "overview" not in {q["topic_id"] for q in old}
    assert {q["topic_id"] for q in new}==set(TOPICS)
    assert all(q["review_only"] and not q["source_read_authorized"] for q in new)
    return new


class FakePostgres:
    """Real SQLite DML/transactions; emulate only PostgreSQL guard statements."""
    backend = "postgres"

    def __init__(self, path, busy=False):
        self.raw = sqlite3.connect(path)
        self.raw.row_factory = sqlite3.Row
        self.busy = busy
    def execute(self, sql, args=()):
        if sql.startswith("SET LOCAL"):
            return None
        if sql.startswith("SELECT pg_try_advisory"):
            return SimpleNamespace(fetchone=lambda:{"acquired":not self.busy})
        return self.raw.execute(sql,args)
    def commit(self): self.raw.commit()
    def rollback(self): self.raw.rollback()
    def close(self): self.raw.close()


class GuideGapTests(unittest.TestCase):
    def setUp(self):
        self.env=patch.dict(os.environ, {"VERCEL_ENV":"production","HDVIA_AUTOMATION_STOP":"0",
                                         "HDVIA_AUTO_KNOWLEDGE_ENRICH":"1"})
        self.env.start()
        self.addCleanup(self.env.stop)
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db=Path(tmp.name)/"fake.db"
        with sqlite3.connect(self.db) as conn:
            conn.execute("CREATE TABLE knowledge_update_jobs (id INTEGER PRIMARY KEY, question TEXT, place TEXT, domain TEXT, status TEXT, created_at TEXT, updated_at TEXT, last_error TEXT)")
            conn.execute("INSERT INTO knowledge_update_jobs(question,status) VALUES ('private user message','PENDING')")

    def test_complete_gap_matrix_and_dedupe(self):
        db=self.db
        sent=[]
        def collect(task,**kw):
            sent.append(task)
            assert task["execution_authorized"] and not task["publication_authorized"]
            assert task["review_source_allowlist"]==["wikipedia"]
            assert "private user" not in str(task)
            assert len(task["required_claim_scopes"])<=4
            topic=task["required_claim_scopes"][0]["topic_id"]
            return {"sources":[{"result":{"attempts":1}},{"result":{"attempts":1}}],"reference_review":{"article_read":True},"observations":[
                {"entity_id":"dst:da-nang","topic_id":topic,"source":"wikipedia","confidence":0.0,
                 "revision_id":12345,"source_url":"https://vi.wikipedia.org/w/index.php?oldid=12345",
                 "value":{"extract":"must never be persisted"}}]}
        a=lane.run(questions(),open_db=lambda:FakePostgres(db),collector=collect)
        assert a["state"]=="GAP_REVIEW_QUEUED" and a["retained_count"]==7
        assert a["reference_receipt_count"]==1 and a["external_calls"]==2
        assert not a["publication_authorized"]
        b=lane.run(questions(),open_db=lambda:FakePostgres(db),collector=collect)
        assert b["state"]=="GAP_REVIEW_ALREADY_QUEUED" and b["existing_count"]==7
        assert b["external_calls"]==0 and len(sent)==1
        with sqlite3.connect(db) as conn:
            rows=conn.execute("SELECT question,status,last_error FROM knowledge_update_jobs WHERE status=?",(lane.STATUS,)).fetchall()
            assert len(rows)==7
            assert all(q.startswith("[HDVIA_GAP_V1|dst:da-nang|") and "private" not in q for q,_,_ in rows)
            assert any((v or "").endswith("oldid=12345") for _,_,v in rows)
            assert "must never be persisted" not in str(rows)


    def test_no_access_under_hold(self):
        for key,value in [("HDVIA_AUTOMATION_STOP","1"),("HDVIA_AUTO_KNOWLEDGE_ENRICH","0"),("VERCEL_ENV","preview")]:
            with self.subTest(key=key), patch.dict(os.environ,{key:value}):
                def forbidden(*a,**k): self.fail("Unexpected access")
                result=lane.run(questions(),open_db=forbidden,collector=forbidden)
                assert result["state"]=="HOLD_RESEARCH_STOP"


    def test_mismatched_scope_fails_closed(self):
        changes=[{"entity_id":"dst:fake"}, {"event_year":2026},
                 {"question":"raw user text"}, {"publication_authorized":True},
                 {"required_claim_scopes":[{"entity_id":"dst:fake","topic_id":"overview"}]}]
        for change in changes:
            with self.subTest(change=change):
                q=questions()
                q[0].update(change)
                def forbidden(*a,**k): self.fail("Unexpected access")
                assert lane.run(q,open_db=forbidden,collector=forbidden)["state"]=="NO_EXACT_RESEARCH_SCOPE"


    def test_busy_and_cap(self):
        db=self.db
        def forbidden(*a,**k): self.fail("Unexpected collection")
        assert lane.run(questions(),open_db=lambda:FakePostgres(db,True),collector=forbidden)["state"]=="HOLD_GAP_INTAKE_BUSY"
        with patch.object(lane,"MAX_PENDING",0):
            assert lane.run(questions(),open_db=lambda:FakePostgres(db),collector=forbidden)["state"]=="HOLD_GAP_QUEUE_LIMIT"


    def test_provider_failure_keeps_review_jobs(self):
        db=self.db
        def failed(*a,**k): raise TimeoutError
        result=lane.run(questions(),open_db=lambda:FakePostgres(db),collector=failed)
        assert result["retained_count"]==7 and not result["article_read"]
        with sqlite3.connect(db) as conn:
            assert conn.execute("SELECT count(*) FROM knowledge_update_jobs WHERE status=?",(lane.STATUS,)).fetchone()[0]==7


    def test_new_article_sections_only_reference(self):
        scopes=[{"entity_id":"dst:da-nang","topic_id":t} for t in ["overview","topic:31/migration"]]
        body="Một đoạn tổng quan đủ tám từ để đọc thử.\n== Di cư ==\nNội dung về quá trình di cư qua nhiều giai đoạn khác nhau."
        rows=_spans(body,scopes)
        assert {r[0] for r in rows}=={"overview","topic:31/migration"}
        assert all(len(r[2].split())<=18 for r in rows)

    def test_actual_adapter_uses_only_exact_public_article(self):
        calls=[]
        class Provider:
            def __init__(self, source, base, attribution):
                assert source=="wikipedia" and base=="https://vi.wikipedia.org"
            def get(self,path,params,**kwargs):
                calls.append((path,params,kwargs))
                assert path=="/w/api.php" and kwargs["max_attempts"]==1 and not kwargs["follow_redirects"]
                if len(calls)==1:
                    assert params["srsearch"]=="Đà Nẵng"
                    data={"query":{"search":[{"title":"Đà Nẵng","pageid":42}]}}
                else:
                    assert params["pageids"]==42
                    data={"query":{"pages":{"42":{"pageid":42,"title":"Đà Nẵng","lastrevid":789,
                        "extract":"Nội dung tổng quan giả lập chỉ dùng cho kiểm thử.\n== Địa lý ==\nĐoạn kiểm thử địa lý đủ ít nhất tám từ.\n== Lịch sử ==\nĐoạn kiểm thử lịch sử đủ ít nhất tám từ.\n== Di cư ==\nNội dung kiểm thử chủ đề di cư đủ tám từ."}}}}
                return {"ok":True,"data":data,"attempts":1,"fetched_at":"2026-12-30T00:00:00Z"}
        with patch.object(lane,"PublicProvider",Provider):
            result=lane.run(questions(),open_db=lambda:FakePostgres(self.db))
        assert result["retained_count"]==7 and result["external_calls"]==2
        assert result["reference_receipt_count"]==4 and result["article_read"]
        assert len(calls)==2

    def test_stop_between_provider_calls_does_not_fetch_article(self):
        calls=[]
        class Provider:
            def __init__(self,*a): pass
            def get(self,path,params,**kwargs):
                calls.append(params)
                os.environ["HDVIA_AUTOMATION_STOP"]="1"
                return {"ok":True,"data":{"query":{"search":[{"title":"Đà Nẵng","pageid":42}]}},
                        "attempts":1}
        with patch.object(lane,"PublicProvider",Provider):
            result=lane.run(questions(),open_db=lambda:FakePostgres(self.db))
        assert result["retained_count"]==7 and result["external_calls"]==1
        assert len(calls)==1 and result["reference_receipt_count"]==0


    def test_recognized_reference_provinces_are_not_excluded(self):
        # The catalog uses rec: IDs for many of the 34 provinces, not dst:.
        for name in ("Cao Bằng","Tuyên Quang","Đồng Nai","Cà Mau","Thành phố Đà Nẵng","Hà Nội"):
            with self.subTest(name=name):
                entities=recognize(name)["entities"]
                typed={"action":"GUIDE_SCRIPT","matrix":[
                    {"entity_id":entities[0]["entity_id"],"topic_id":"overview","state":"MISSING"}]}
                planned=ResearchBrain().answer_gap_questions(typed,{},entities,guide_full_scope=True)
                assert len(lane._canonical(planned))==1

    def test_all_34_province_labels_and_primary_aliases(self):
        import json
        catalog=json.loads((Path(__file__).resolve().parents[1]/"data/province_catalog_2026.json").read_text(encoding="utf-8"))
        assert len(catalog["provinces"])==34
        for row in catalog["provinces"]:
            for name in (row["name"],row["aliases"][0]):
                with self.subTest(name=name):
                    entities=recognize(name)["entities"]
                    assert len(entities)==1
                    typed={"action":"GUIDE_SCRIPT","matrix":[
                        {"entity_id":entities[0]["entity_id"],"topic_id":"overview","state":"MISSING"}]}
                    planned=ResearchBrain().answer_gap_questions(typed,{},entities,guide_full_scope=True)
                    assert len(lane._canonical(planned))==1


class ScopedReferenceTests(unittest.TestCase):
    """A heading is a boundary even when the following section is nested."""

    def test_parent_cannot_borrow_a_child_or_its_heading(self):
        scopes = [{"topic_id": "topic:18"}, {"topic_id": "topic:26"}]
        text = ("== Văn hóa ==\nMột dòng ngắn.\n=== Ẩm thực ===\n"
                "Đoạn mô phỏng món ăn của làng thuộc phần riêng.")
        self.assertEqual(_spans(text, scopes), [
            ("topic:26", "Ẩm thực", "Đoạn mô phỏng món ăn của làng thuộc phần riêng.")])

    def test_mixed_line_endings_and_section_boundaries(self):
        lead = "Đoạn giới thiệu thử nghiệm cho một thành phố giả định."
        history = "Đoạn lịch sử đủ dài để lưu một chỉ dẫn."
        text = lead + "\r\n== Lịch sử ==\r\n" + history + "\r=== Ghi chú ===\rKhông trích."
        self.assertEqual(_spans(text, [{"topic_id": "overview"}, {"topic_id": "topic:09"}]),
                         [("overview", "Tổng quan", lead), ("topic:09", "Lịch sử", history)])

    def test_prefer_dedicated_section_over_earlier_mention(self):
        text = ("== Lịch sử du lịch ==\nNội dung phụ về quá trình hình thành của ngành này.\n"
                "== Du lịch ==\nPhần riêng giới thiệu các địa điểm của vùng này.")
        self.assertEqual(_spans(text, [{"topic_id": "topic:36"}])[0][1], "Du lịch")

    def test_unbalanced_heading_stops_extraction(self):
        raw = "== Kiến trúc ==\nRất ngắn.\n=== Sự kiện ==\nNội dung mô phỏng về một lễ hội của làng."
        self.assertEqual(_spans(raw, [{"topic_id":"topic:27"}]), [])

    def test_no_revision_outside_the_four_requested_topics(self):
        rows = lane._canonical(questions())
        forbidden = Mock()
        with patch.object(lane, "_active", return_value=True):
            self.assertEqual(lane._record_revision(rows, self.receipt(rows[5], 71), forbidden), 0)
        forbidden.assert_not_called()

    @staticmethod
    def receipt(row, *versions):
        return {"observations": [
            dict(source="wikipedia", confidence=0.0, entity_id=row["entity_id"], topic_id=row["topic_id"],
                 revision_id=v, source_url="https://vi.wikipedia.org/w/index.php?oldid=" + str(v))
            for v in versions]}

    def test_conflicting_revisions_are_not_resolved_by_last_writer(self):
        rows = lane._canonical(questions())
        with patch.object(lane, "_active", return_value=True):
            database = Mock()
            self.assertEqual(lane._record_revision(rows, self.receipt(rows[0], 71, 72), database), 0)
            database.assert_not_called()

    def test_keep_existing_review_notes_and_reassigned_scopes(self):
        rows = lane._canonical(questions())[:3]
        with tempfile.TemporaryDirectory() as tmp, patch.object(lane, "_active", return_value=True):
            db = Path(tmp) / "test.db"
            with sqlite3.connect(db) as conn:
                conn.execute("CREATE TABLE knowledge_update_jobs (id INTEGER PRIMARY KEY, question TEXT, "
                             "place TEXT, domain TEXT, status TEXT, updated_at TEXT, last_error TEXT)")
                for i, row in enumerate(rows, 1):
                    row["id"] = i
                    conn.execute("INSERT INTO knowledge_update_jobs VALUES(?,?,?,?,?,null,?)",
                                 (i, row["job_question"], "Other" if i == 2 else row["entity"],
                                  row["domain"], lane.STATUS, "review in progress" if i == 1 else None))
            receipt = {"observations":[self.receipt(r, 12)["observations"][0] for r in rows]}
            opened = lambda: FakePostgres(db)
            self.assertEqual(lane._record_revision(rows, receipt, opened), 1)
            self.assertEqual(lane._record_revision(rows, receipt, opened), 0)
            with sqlite3.connect(db) as conn:
                notes = conn.execute("SELECT last_error FROM knowledge_update_jobs ORDER BY id").fetchall()
            self.assertEqual(notes[:2], [("review in progress",), (None,)])
            self.assertTrue(notes[2][0].endswith("oldid=12"))

    def test_no_partial_receipt_from_mixed_article_versions_or_malformed_rows(self):
        rows = lane._canonical(questions())
        ok = self.receipt(rows[0], 73)["observations"][0]
        other = self.receipt(rows[1], 81)["observations"][0]
        with patch.object(lane, "_active", return_value=True):
            for entries in ([ok, other], [ok, None], [ok] * 5, [{**ok, "confidence": False}],
                            [{**ok, "source_url": ok["source_url"] + "&extra=1"}]):
                with self.subTest(entries=entries):
                    database = Mock()
                    self.assertEqual(lane._record_revision(rows, {"observations": entries}, database), 0)
                    database.assert_not_called()

    def test_single_equals_and_subtitles_end_an_excerpt(self):
        intro = "Đoạn mở đầu có đủ từ để trích riêng."
        raw = intro + "\n= Mục khác =\nĐây là thông tin không thuộc phần mở đầu."
        self.assertEqual(_spans(raw, [{"topic_id":"overview"}]), [("overview", "Tổng quan", intro)])

    def test_no_contradictory_article_receipt(self):
        rows = lane._canonical(questions())
        receipt = self.receipt(rows[0], 71)
        with patch.object(lane, "_active", return_value=True):
            for meta in ({"article_read": False}, {"article_read": True, "claim_verified": True},
                         {"article_read": True, "publication_authorized": True},
                         {"article_read": True, "reference_count": 2},
                         {"article_read": True, "reference_only": False}):
                with self.subTest(meta=meta):
                    database = Mock()
                    lane._record_revision(rows, dict(receipt, reference_review=meta), database)
                    database.assert_not_called()

    def test_wrong_title_or_revision_in_reference_payload(self):
        rows = lane._canonical(questions())
        obs = self.receipt(rows[0], 71)["observations"][0]
        with patch.object(lane, "_active", return_value=True):
            for extra in ({"entity": "Hà Nội"}, {"value": {"revision": 72}},
                          {"value": {"reference_only": False}}):
                with self.subTest(extra=extra):
                    database = Mock()
                    lane._record_revision(rows, {"observations": [{**obs, **extra}]}, database)
                    database.assert_not_called()
