"""Regression: close only an exact, independently rechecked public scope."""
import json
import os
import sqlite3
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch
from datetime import datetime, timezone
from test_on_demand_guide_research import FakePostgres
import on_demand_guide_research as lane

SHA = "a"*40
URL = "https://danang.gov.vn/web/guest/chi-tiet?id=123"
CLAIM = "vn:destination:candidate:12"
STAMP = "2026-12-30T04:20:00Z"
QUESTION = "[HDVIA_GAP_V1|dst:da-nang|topic:27] Đối chiếu nguồn công khai về Kiến trúc của Đà Nẵng."
SCOPE = dict(entity_id="dst:da-nang", topic_id="topic:27", domain="ARCHITECTURE")
VALUE = "Công trình có bố cục đối xứng."
BASE_CLAIM = dict(**SCOPE, entity="Đà Nẵng", knowledge_id=CLAIM, revision=2,
    status="VERIFIED", origin_candidate_ids=[12], value=VALUE, publication_authorized=True,
    publication_status="APPROVED_FOR_PUBLICATION", rights_status="ORIGINAL_FACT_SUMMARY_WITH_ATTRIBUTION",
    sources=[URL], provenance=[dict(**SCOPE, source="Cổng thông tin", locator="Đoạn 2",
                                     url=URL, status="VERIFIED")])
BASE_CANDIDATE = dict(id=12, job_id=None, status="APPROVED", payload=dict(**SCOPE,
    origin="national_practice", claim_id=CLAIM, source_url=URL,
    retest=dict(mode="ONLINE", state="ONLINE_VERIFIED", sha=SHA, revision=2,
                tested_at=STAMP, source_urls=[URL])))
BASE_RESULT = dict(data_status="PARTIAL", answer="Kính thưa quý khách. "+VALUE,
    cognition=dict(action="GUIDE_SCRIPT", total=1, complete=False, fulfilled=1,
        coverage=[dict(entity_id=SCOPE["entity_id"], topic_id=SCOPE["topic_id"], subject="Đà Nẵng",
                       status="AVAILABLE", fact_count=1, conflict_count=0)]),
    knowledge_evidence=[dict(entity_id=SCOPE["entity_id"], claim_key=SCOPE["topic_id"],
       fact=VALUE, source="HDVIA Verified Knowledge Warehouse", status="VERIFIED",
       claim_ids=[CLAIM], source_urls=[URL], claim_revisions=[dict(knowledge_id=CLAIM, revision=2)])])
NOW = datetime(2026,12,30,5,tzinfo=timezone.utc)

class PublicCandidateDB(FakePostgres):
    def execute(self, sql, args=()):
        sql=sql.replace("payload_json IS JSON OBJECT THEN payload_json::jsonb->>'origin'",
                        "json_valid(payload_json) THEN json_extract(payload_json,'$.origin')")
        return super().execute(sql,args)

class LifecycleTests(unittest.TestCase):
    def setUp(self):
        self.env=patch.dict(os.environ, {"VERCEL_ENV":"production","HDVIA_AUTOMATION_STOP":"0",
                                         "HDVIA_AUTO_KNOWLEDGE_ENRICH":"1"})
        self.env.start()
        self.addCleanup(self.env.stop)
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db=Path(tmp.name)/"gap.db"
        with sqlite3.connect(self.db) as db:
            db.execute("CREATE TABLE knowledge_update_jobs(id INTEGER PRIMARY KEY, question TEXT, place TEXT, domain TEXT, status TEXT, last_error TEXT)")
            db.execute("CREATE TABLE knowledge_candidates(id INTEGER PRIMARY KEY, job_id INTEGER, status TEXT, payload_json TEXT)")
            db.execute("INSERT INTO knowledge_update_jobs VALUES(1,?,?,?,?,?)",(QUESTION,"Đà Nẵng","ARCHITECTURE","GAP_CANDIDATE_STAGED","GAP_CANDIDATE_V1|12"))
            db.execute("INSERT INTO knowledge_update_jobs VALUES(2,'private query','Đà Nẵng','ARCHITECTURE','PENDING',NULL)")
            self.write_candidate(db, BASE_CANDIDATE)

    def write_candidate(self, db, c):
        db.execute("INSERT OR REPLACE INTO knowledge_candidates VALUES(?,?,?,?)",
                   (c["id"],c["job_id"],c["status"],json.dumps(c["payload"])))

    def run_report(self, result=None, claim=None, sha=SHA):
        # Absence of the new consumer is an assertion failure on the old main.
        observe=getattr(lane,"observe_learning",None)
        self.assertTrue(callable(observe),"No real guide-gap learning consumer")
        return observe(deepcopy(BASE_RESULT if result is None else result),
          open_db=lambda:PublicCandidateDB(self.db), current_claim=lambda cid:deepcopy(BASE_CLAIM if claim is None else claim),
          commit=sha, instant=NOW)

    def test_exact_verified_partial_guide_receipt_not_complete_guide(self):
        report=self.run_report()
        self.assertEqual(report["counts"],{"GAP_ONLINE_VERIFIED":1})
        self.assertEqual(report["receipts"],[dict(job_id=1,candidate_id=12,claim_id=CLAIM,
            revision=2,sha=SHA,entity_id="dst:da-nang",topic_id="topic:27")])
        self.assertNotIn("private",str(report))
        # Actual reply is partial, only one claim/facet observed. Read-only.
        with sqlite3.connect(self.db) as db:
            self.assertEqual(db.execute("SELECT status FROM knowledge_update_jobs WHERE id=1").fetchone()[0],"GAP_CANDIDATE_STAGED")

    def test_references_pending_without_approved_link(self):
        with sqlite3.connect(self.db) as db:
            db.execute("UPDATE knowledge_update_jobs SET status='GAP_REVIEW_PENDING',last_error='REFERENCE_REVIEW_REQUIRED|https://vi.wikipedia.org/w/index.php?oldid=12' WHERE id=1")
        self.assertEqual(self.run_report()["counts"],{"GAP_REVIEW_PENDING":1})

    def test_cross_scope_or_no_lineage_cannot_close(self):
        for change in [dict(entity_id="adm:48"),dict(topic_id="topic:18"),dict(domain="DESTINATION"),dict(origin_candidate_ids=[99]),dict(publication_authorized=False),dict(status="REVOKED")]:
            with self.subTest(change=change):
                r=self.run_report(claim={**BASE_CLAIM,**change})
                self.assertFalse(r["receipts"])
                self.assertEqual(r["counts"],{"GAP_REVIEW_HOLD":1})

    def test_wrong_retest_sha_revision_or_source_does_not_close(self):
        for change in [dict(sha="b"*40),dict(revision=1),dict(state="ONLINE_ANSWER_ONLY"),dict(source_urls=["https://example.org/other"]),dict(tested_at="bad"),dict(mode="OFFLINE"),dict(tested_at="2027-01-01T00:00:00Z")]:
            c=deepcopy(BASE_CANDIDATE)
            c["payload"]["retest"].update(change)
            with self.subTest(change=change), sqlite3.connect(self.db) as db:
                self.write_candidate(db,c)
            self.assertEqual(self.run_report()["counts"],{"GAP_RETEST_PENDING":1})

    def test_wrong_guide_or_untraceable_fact_returns_recheck_failed(self):
        for change in [dict(answer="Thông tin khác."),dict(knowledge_evidence=[])]:
            r=self.run_report(result={**BASE_RESULT,**change})
            self.assertEqual(r["counts"],{"GAP_RECHECK_FAILED":1})
            self.assertFalse(r["receipts"])

    def test_candidate_status_not_approved(self):
        c={**BASE_CANDIDATE,"status":"CANDIDATE"}
        with sqlite3.connect(self.db) as db: self.write_candidate(db,c)
        self.assertEqual(self.run_report()["counts"],{"GAP_CANDIDATE_STAGED":1})

    def test_ambiguous_or_period_specific_guide_never_reads_db(self):
        for extra in [dict(requested_year=1900),dict(time_scope_unresolved=True)]:
            r=deepcopy(BASE_RESULT)
            r["cognition"].update(extra)
            self.assertEqual(self.run_report(result=r)["counts"],{})
        r=deepcopy(BASE_RESULT)
        r["cognition"]["coverage"]*=2
        self.assertEqual(self.run_report(result=r)["counts"],{})

    def test_stop_prevents_any_db_access(self):
        with patch.dict(os.environ, {"HDVIA_AUTOMATION_STOP":"1"}):
            self.assertEqual(self.run_report()["counts"],{})

    def test_closed_receipt_is_revalidated_against_current_revision(self):
        with sqlite3.connect(self.db) as db:
            db.execute("UPDATE knowledge_update_jobs SET status='GAP_ONLINE_VERIFIED' WHERE id=1")
        self.assertEqual(self.run_report(claim={**BASE_CLAIM,"revision":3})["counts"],{"GAP_RETEST_PENDING":1})
