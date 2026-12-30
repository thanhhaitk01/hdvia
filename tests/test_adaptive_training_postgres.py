"""Disposable PostgreSQL integration, never a production database."""
import os
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

from qa import adaptive_training as ate


@unittest.skipUnless(os.getenv("HDVIA_TRAINING_PG_DSN"),"Isolated PostgreSQL service not configured")
class PostgresQueueTests(unittest.TestCase):
    def setUp(self):
        import psycopg
        from psycopg.conninfo import make_conninfo
        self.root=os.environ["HDVIA_TRAINING_PG_DSN"]
        self.schema="ate_test_"+uuid.uuid4().hex
        with psycopg.connect(self.root,autocommit=True) as conn:
            name=conn.execute("SELECT current_database()").fetchone()[0]
            self.assertTrue(name.startswith("hdvia_training_"))
            conn.execute(f"CREATE SCHEMA {self.schema}")
        self.dsn=make_conninfo(self.root,options="-c search_path="+self.schema)
        env=patch.dict(os.environ,HDVIA_TRAINING_ISOLATED_DB="1")
        env.start();self.addCleanup(env.stop)
        self.addCleanup(self.cleanup_schema)
        self.identity={"version":ate.VERSION,"target_sha":"a"*40,"snapshot_sha256":"b"*64}
        self.case=ate.Case("c"*64,"qa:one",1,"qa:entity","CULTURE",1,"development",
                           "bare","accented","A fixed QA prompt?")

    def cleanup_schema(self):
        import psycopg
        with psycopg.connect(self.root,autocommit=True) as conn:
            conn.execute(f"DROP SCHEMA {self.schema} CASCADE")

    def queue(self):
        q=ate.TrainingQueue(None,self.identity,postgres_dsn=self.dsn)
        self.addCleanup(q.close)
        return q

    def test_two_connections_lease_fencing_and_durable_resume(self):
        a=self.queue();b=self.queue()
        self.assertEqual(a.seed([self.case]),1)
        self.assertEqual(b.seed([self.case]),0)
        claim=a.claim("development",10)
        self.assertIsNotNone(claim)
        self.assertIsNone(b.claim("development",11))
        other=b.claim("development",131)
        self.assertIsNotNone(other)
        self.assertFalse(a.finish(claim,ate.Observation("PASS","PASS",False),132))
        self.assertTrue(b.finish(other,ate.Observation("PASS","PASS",False),132))
        self.assertEqual(a.stats()["done"],1)
        self.assertEqual(a.freeze(),())
        self.assertEqual(b.policy(),())
        self.assertEqual(len(list(b.results("development"))),1)

    def test_isolated_database_opt_in(self):
        with patch.dict(os.environ,HDVIA_TRAINING_ISOLATED_DB="0"):
            with self.assertRaises(ValueError):
                ate.TrainingQueue(None,self.identity,postgres_dsn=self.dsn)


if __name__=="__main__":
    unittest.main()
