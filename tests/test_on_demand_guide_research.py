"""Live-lane regression tests: no real provider or production writes."""
import sqlite3
from types import SimpleNamespace

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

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
