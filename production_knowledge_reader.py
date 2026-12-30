"""Explicit read-only Production knowledge consumer.

Uses a separately provisioned production reader role, never QA credentials.
No changes to the isolated QA writer or task-checkpoint guards.
"""
import os
from functools import lru_cache
from urllib.parse import urlsplit

from knowledge_ledger import LedgerUnavailable, PostgresKnowledgeLedger

def production_read_enabled(env=None):
    env = os.environ if env is None else env
    return (env.get("VERCEL_ENV") == "production"
            and env.get("HDVIA_PRODUCTION_LEDGER_READ") == "1")

def reader_dsn(env):
    if not production_read_enabled(env):
        raise LedgerUnavailable("Production knowledge reader is disabled")
    # Never fall back to the application owner or QA writer credentials.
    dsn=env.get("HDVIA_PRODUCTION_KNOWLEDGE_READ_URL","").strip()
    if not dsn:
        raise LedgerUnavailable("Production knowledge reader is not configured")
    try:
        from psycopg.conninfo import conninfo_to_dict
        config=conninfo_to_dict(dsn)
        host=config.get("host","").lower().replace("-pooler.",".")
        runtime=env.get("HDVIA_RUNTIME_DATABASE_URL", "").strip()
        app=runtime or ("" if env.get("VERCEL") else
                        env.get("NEON_DATABASE_URL") or env.get("DATABASE_URL") or "")
        app_host=(urlsplit(app).hostname or "").lower().replace("-pooler.",".")
        qa=env.get("HDVIA_QA_KNOWLEDGE_DATABASE_URL","")
        if (not host or "," in host or config.get("hostaddr")
                or not app_host or app_host!=host
                or config.get("user")!="hdvia_production_reader"
                or (runtime and urlsplit(runtime).path.lstrip("/") != config.get("dbname"))
                or not config.get("dbname") or config.get("sslmode") not in {"require","verify-ca","verify-full"}
                or dsn==app or dsn==qa):
            raise LedgerUnavailable("Invalid production reader endpoint or role")
    except LedgerUnavailable:
        raise
    except Exception:
        raise LedgerUnavailable("Invalid production reader configuration") from None
    return dsn

class ProductionKnowledgeReader(PostgresKnowledgeLedger):
    @staticmethod
    def _verify_snapshot_authority(conn):
        row=conn.execute(
            "SELECT current_user, r.rolsuper, r.rolcreatedb, r.rolcreaterole, "
            "has_table_privilege(current_user,'hdvia_knowledge.claim_revision','INSERT,UPDATE,DELETE,TRUNCATE'), "
            "has_function_privilege(current_user,'hdvia_knowledge.append_revision(text,integer,jsonb)','EXECUTE') "
            "FROM pg_roles r WHERE r.rolname=current_user"
        ).fetchone()
        if row != ("hdvia_production_reader",False,False,False,False,False):
            raise LedgerUnavailable("Production reader privilege check failed")

    def _snapshot_connect(self):
        # Snapshot validates the same role inside its bounded repeatable-read,
        # read-only transaction; avoid a second transaction/rollback first.
        return super()._connect()

    def _connect(self):
        conn=super()._connect()
        try:
            conn.execute("SET TRANSACTION READ ONLY")
            self._timeouts(conn)
            self._verify_snapshot_authority(conn)
            # End the privilege-check transaction before the parent starts
            # its repeatable-read snapshot. This does not issue any writes.
            conn.rollback()
            return conn
        except Exception:
            conn.close()
            raise

    def append(self, *args, **kwargs):
        raise LedgerUnavailable("Production reader cannot append")
    def initialize(self, *args, **kwargs):
        raise LedgerUnavailable("Production reader cannot initialize")

@lru_cache(maxsize=1)
def _reader(dsn):
    return ProductionKnowledgeReader(dsn)

def production_snapshot():
    return _reader(reader_dsn(os.environ)).snapshot()

def production_current_claim(claim_id):
    """Exact read via the existing production-only reader; no new credentials."""
    return _reader(reader_dsn(os.environ)).current(claim_id)
