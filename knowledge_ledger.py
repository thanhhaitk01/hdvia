"""Shared PostgreSQL revision ledger, explicitly enabled for isolated QA."""
from __future__ import annotations

import json
import os
from functools import lru_cache
from threading import Lock
from urllib.parse import urlsplit

from knowledge_claims import LedgerFormatError, validate_ledger_record


class LedgerUnavailable(RuntimeError):
    """The configured ledger cannot serve a trustworthy revision."""


def postgres_enabled():
    return os.environ.get("HDVIA_KNOWLEDGE_LEDGER_BACKEND", "file") != "file"


def configured_postgres():
    dsn = os.environ.get("HDVIA_QA_KNOWLEDGE_DATABASE_URL", "").strip()
    if (os.environ.get("HDVIA_KNOWLEDGE_LEDGER_BACKEND") != "postgres" or not dsn
            or os.environ.get("VERCEL_ENV") == "production"):
        raise LedgerUnavailable("Isolated PostgreSQL knowledge ledger is unavailable")
    try:
        import psycopg
        from psycopg.conninfo import conninfo_to_dict
    except ImportError:
        raise LedgerUnavailable("PostgreSQL driver is unavailable") from None
    try:
        config = conninfo_to_dict(dsn)
    except psycopg.Error:
        raise LedgerUnavailable("Invalid isolated knowledge database configuration") from None
    host = config.get("host", "")
    if not host or not config.get("dbname") or "," in host or config.get("hostaddr"):
        raise LedgerUnavailable("Isolated knowledge database requires an explicit endpoint")
    for key in ("NEON_DATABASE_URL", "NEON_POSTGRES_URL", "NEON_DATABASE_URL_UNPOOLED",
                "DATABASE_URL", "POSTGRES_URL", "POSTGRES_PRISMA_URL", "SUPABASE_DB_URL"):
        shared = os.environ.get(key)
        if not shared:
            continue
        try:
            shared_host = urlsplit(shared).hostname or ""
        except ValueError:
            continue
        if shared == dsn or (shared_host and host.lower().replace("-pooler.", ".") ==
                             shared_host.lower().replace("-pooler.", ".")):
            raise LedgerUnavailable("Knowledge ledger endpoint is not isolated")
    return _postgres(dsn)


@lru_cache(maxsize=1)
def _postgres(dsn):
    return PostgresKnowledgeLedger(dsn)


class PostgresKnowledgeLedger:
    def __init__(self, dsn):
        import psycopg

        self._driver = psycopg
        self._dsn = dsn
        self._lock = Lock()
        self._version = None
        self._rows = ()

    def _connect(self):
        return self._driver.connect(self._dsn, connect_timeout=3, prepare_threshold=None)

    @staticmethod
    def _timeouts(connection):
        connection.execute("SET LOCAL statement_timeout = '2s'")
        connection.execute("SET LOCAL lock_timeout = '1s'")

    @staticmethod
    def _payload(row):
        from psycopg.types.json import Jsonb

        return Jsonb({key: value for key, value in row.items() if key not in {"knowledge_id", "revision"}})

    @staticmethod
    def _record(raw):
        claim_id, revision, payload = raw
        if not isinstance(payload, dict) or {"knowledge_id", "revision"}.intersection(payload):
            raise LedgerFormatError("Invalid database payload")
        row = {**payload, "knowledge_id": claim_id, "revision": revision}
        validate_ledger_record(row)
        return row

    def snapshot(self):
        """Verify generation even on a warm read and read rows in the same snapshot."""
        with self._lock:
            try:
                with self._connect() as connection:
                    connection.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
                    self._timeouts(connection)
                    version = connection.execute(
                        "SELECT epoch, generation FROM hdvia_knowledge.ledger_version WHERE singleton AND ready"
                    ).fetchone()
                    if version is None:
                        raise LedgerUnavailable("Knowledge ledger is not initialized")
                    if self._version != version:
                        rows = connection.execute(
                            "SELECT claim_id, revision, payload FROM hdvia_knowledge.current_claim ORDER BY claim_id"
                        )
                        refreshed = tuple(json.dumps(self._record(row), sort_keys=True, allow_nan=False) for row in rows)
                    else:
                        refreshed = self._rows
                # Cache only after the read transaction exits successfully.
                self._version, self._rows = version, refreshed
                return refreshed
            except (self._driver.Error, ValueError, LedgerUnavailable):
                self._version, self._rows = None, ()
                raise LedgerUnavailable("Could not verify the knowledge ledger") from None

    def current(self, claim_id):
        try:
            with self._connect() as connection:
                self._timeouts(connection)
                row = connection.execute(
                    "SELECT c.claim_id, c.revision, c.payload "
                    "FROM hdvia_knowledge.ledger_version v LEFT JOIN hdvia_knowledge.current_claim c "
                    "ON c.claim_id=%s WHERE v.singleton AND v.ready",
                    (claim_id,),
                ).fetchone()
                if row is None:
                    raise LedgerUnavailable("Knowledge ledger is not initialized")
                return self._record(row) if row[0] is not None else None
        except (self._driver.Error, ValueError):
            raise LedgerUnavailable("Could not read the current knowledge revision") from None

    def append(self, row, *, expected_revision):
        claim_id = validate_ledger_record(row)
        if type(expected_revision) is not int or not 0 <= expected_revision < 2147483647:
            raise LedgerFormatError("Invalid expected revision")
        if row.get("revision", expected_revision + 1) != expected_revision + 1:
            raise LedgerFormatError("Revision does not follow the expected revision")
        try:
            with self._connect() as connection:
                self._timeouts(connection)
                status = connection.execute(
                    "SELECT hdvia_knowledge.append_revision(%s, %s, %s)",
                    (claim_id, expected_revision, self._payload(row)),
                ).fetchone()[0]
        except (self._driver.Error, ValueError):
            raise LedgerUnavailable("Knowledge ledger write could not be confirmed") from None
        return "COMMITTED" if status == "STAGED" else status

    def initialize_empty_foundation(self, *, expected_epoch):
        """Explicit one-time genesis for a newly provisioned isolated QA database.

        Never call from a worker, request handler, migration retry or recovery
        path. An independently reviewed operator must identify the new epoch.
        No existing revisions or checkpoints may be discarded.
        """
        from uuid import UUID
        if os.environ.get("VERCEL_ENV") not in {"qa", "preview"}:
            raise LedgerUnavailable("Clean foundation initialization is isolated QA only")
        try:
            epoch = UUID(str(expected_epoch))
        except (ValueError, TypeError, AttributeError):
            raise LedgerFormatError("Explicit reviewed database epoch required") from None
        try:
            with self._connect() as connection:
                self._timeouts(connection)
                # Exclude concurrent inserts before checking either journal.
                # The ordinary append path takes a relation lock before the
                # ledger-generation update; keep the same lock order.
                connection.execute(
                    "LOCK TABLE hdvia_knowledge.claim_revision, "
                    "hdvia_knowledge.task_checkpoint_revision IN SHARE ROW EXCLUSIVE MODE"
                )
                version = connection.execute(
                    "SELECT epoch, generation, ready FROM hdvia_knowledge.ledger_version "
                    "WHERE singleton FOR UPDATE"
                ).fetchone()
                if version != (epoch, 0, False):
                    raise LedgerUnavailable("Clean foundation requires a new uninitialized epoch")
                occupied = connection.execute(
                    "SELECT EXISTS (SELECT 1 FROM hdvia_knowledge.claim_revision) "
                    "OR EXISTS (SELECT 1 FROM hdvia_knowledge.task_checkpoint_revision)"
                ).fetchone()[0]
                if occupied:
                    raise LedgerUnavailable("Clean foundation must not contain prior research")
                connection.execute(
                    "UPDATE hdvia_knowledge.ledger_version "
                    "SET ready=true, generation=generation+1 WHERE singleton"
                )
        except (self._driver.Error, ValueError):
            raise LedgerUnavailable("Clean foundation initialization could not be confirmed") from None

    def initialize(self, records):
        """Import explicitly reviewed revision history with migration-owner credentials."""
        records = tuple(records)
        if not records:
            raise LedgerFormatError("An empty ledger cannot be initialized")
        for row in records:
            validate_ledger_record(row)
            if "revision" not in row:
                raise LedgerFormatError("Backfill requires explicit revisions")
        revoked = set()
        for row in sorted(records, key=lambda row: row["revision"]):
            claim_id = validate_ledger_record(row)
            if row["status"] == "REVOKED":
                revoked.add(claim_id)
            elif claim_id in revoked:
                raise LedgerFormatError("Backfill may not restore a revoked claim")
        try:
            with self._connect() as connection:
                self._timeouts(connection)
                row = connection.execute(
                    "SELECT ready FROM hdvia_knowledge.ledger_version WHERE singleton FOR UPDATE"
                ).fetchone()
                if row != (False,) or connection.execute(
                    "SELECT EXISTS (SELECT 1 FROM hdvia_knowledge.claim_revision)"
                ).fetchone()[0]:
                    raise LedgerUnavailable("Knowledge ledger has already been initialized")
                with connection.cursor() as cursor:
                    cursor.executemany(
                        "INSERT INTO hdvia_knowledge.claim_revision (claim_id, revision, payload) VALUES (%s,%s,%s)",
                        [(validate_ledger_record(row), row["revision"], self._payload(row)) for row in records],
                    )
                connection.execute(
                    "UPDATE hdvia_knowledge.ledger_version SET ready=true, generation=generation+1 WHERE singleton"
                )
        except (self._driver.Error, ValueError):
            raise LedgerUnavailable("Knowledge ledger import could not be confirmed") from None
