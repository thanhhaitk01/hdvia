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

    def _snapshot_connect(self):
        """Open the snapshot connection; subclasses may validate inside it."""
        return self._connect()

    def _verify_snapshot_authority(self, connection):
        """Optional authority check before reading generation or claim rows."""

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
                with self._snapshot_connect() as connection:
                    connection.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
                    self._timeouts(connection)
                    self._verify_snapshot_authority(connection)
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

    def scoped_version(self):
        """Verify the isolated ledger generation without fetching any claims."""
        if os.environ.get("VERCEL_ENV") != "qa":
            raise LedgerUnavailable("Scoped ledger trial is isolated QA only")
        try:
            with self._connect() as connection:
                connection.execute("SET TRANSACTION READ ONLY")
                self._timeouts(connection)
                version=connection.execute(
                    "SELECT epoch,generation FROM hdvia_knowledge.ledger_version WHERE singleton AND ready"
                ).fetchone()
                if version is None:
                    raise LedgerUnavailable("Knowledge ledger is not initialized")
            return version
        except (self._driver.Error,ValueError):
            raise LedgerUnavailable("Could not verify scoped ledger version") from None

    def scoped_snapshot(self, pairs, *, limit=2000):
        """Bounded exact pair lookup, with readiness and permanent revocation.

        QA only; no production grants or write. The historical index locates
        candidate revisions, but the newer/revoked check is NOT scope-filtered.
        No truncation of a conflict set and no stale cache or full-read fallback.
        """
        from knowledge_claims import explicit_topic_id

        if os.environ.get("VERCEL_ENV") != "qa":
            raise LedgerUnavailable("Scoped ledger trial is isolated QA only")
        if (not isinstance(pairs, (list, tuple)) or not 1 <= len(pairs) <= 128
                or type(limit) is not int or not 1 <= limit <= 2000):
            raise ValueError("Invalid bounded knowledge scope")
        if any(not isinstance(pair, (list, tuple)) or len(pair) != 2
               or not isinstance(pair[0], str) or not 1 <= len(pair[0].strip()) <= 160
               or len(pair[0]) > 160 or not explicit_topic_id(pair[1])
               for pair in pairs):
            raise ValueError("Invalid exact claim pair")
        unique = list(dict.fromkeys(tuple(pair) for pair in pairs))
        entities, topics = zip(*unique)
        try:
            with self._connect() as connection:
                connection.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
                self._timeouts(connection)
                version = connection.execute(
                    "SELECT epoch, generation FROM hdvia_knowledge.ledger_version WHERE singleton AND ready"
                ).fetchone()
                if version is None:
                    raise LedgerUnavailable("Knowledge ledger is not initialized")
                rows = connection.execute(
                    "SELECT r.claim_id, r.revision, r.payload "
                    "FROM unnest(%s::text[], %s::text[]) AS wanted(entity_id, topic_id) "
                    "JOIN hdvia_knowledge.claim_revision r "
                    "ON r.payload->>'entity_id'=wanted.entity_id "
                    "AND r.payload->>'topic_id'=wanted.topic_id "
                    "WHERE r.payload->>'status'='VERIFIED' AND NOT EXISTS ("
                    "SELECT 1 FROM hdvia_knowledge.claim_revision n "
                    "WHERE n.claim_id=r.claim_id AND "
                    "(n.revision>r.revision OR n.payload->>'status'='REVOKED')) "
                    "ORDER BY r.claim_id LIMIT %s",
                    (list(entities), list(topics), limit + 1),
                ).fetchall()
                if len(rows) > limit:
                    raise LedgerUnavailable("Scoped knowledge exceeds safe row budget")
                decoded = tuple(self._record(row) for row in rows)
            return version, decoded
        except (self._driver.Error, ValueError):
            raise LedgerUnavailable("Could not verify scoped knowledge") from None

    def scoped_subject_snapshot(self, entity_ids, *, incoming=False, limit=2000):
        """Isolated read of exact subjects, optionally reviewed incoming edges.

        Both endpoints and incoming edge candidates use the same database
        revision. This is a bounded graph trial, not inferred relationships.
        Candidate limits fail closed. No production cutover or new privileges.
        """
        if os.environ.get("VERCEL_ENV") != "qa":
            raise LedgerUnavailable("Scoped ledger trial is isolated QA only")
        if (not isinstance(entity_ids,(list,tuple)) or not 1 <= len(entity_ids) <= 128
                or type(incoming) is not bool or type(limit) is not int or not 1 <= limit <= 2000
                or any(not isinstance(e,str) or not e.strip() or len(e)>160 for e in entity_ids)):
            raise ValueError("Invalid bounded subject scope")
        ids = list(dict.fromkeys(entity_ids))
        if incoming and len(ids)!=2:
            raise ValueError("Graph trial requires two distinct endpoints")
        try:
            with self._connect() as connection:
                connection.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
                self._timeouts(connection)
                version = connection.execute(
                    "SELECT epoch, generation FROM hdvia_knowledge.ledger_version WHERE singleton AND ready"
                ).fetchone()
                if version is None:
                    raise LedgerUnavailable("Knowledge ledger is not initialized")
                expanded = set(ids)
                if incoming:
                    from psycopg.types.json import Jsonb
                    from knowledge_claims import has_public_evidence
                    for target in ids:
                        # Containment tests exact reviewed target annotations,
                        # not names or inferred entity relationships.
                        candidates = connection.execute(
                            "SELECT r.claim_id,r.revision,r.payload FROM hdvia_knowledge.claim_revision r "
                            "WHERE r.payload->'relation_links' @> %s "
                            "AND r.payload->>'status'='VERIFIED' AND NOT EXISTS ("
                            "SELECT 1 FROM hdvia_knowledge.claim_revision n WHERE n.claim_id=r.claim_id "
                            "AND (n.revision>r.revision OR n.payload->>'status'='REVOKED')) LIMIT %s",
                            (Jsonb([{"target_entity_id":target,
                                     "review_status":"ANNOTATED_EXISTING_REVIEWED_CLAIM"}]),limit+1),
                        ).fetchall()
                        if len(candidates)>limit:
                            raise LedgerUnavailable("Incoming graph exceeds safe row budget")
                        sources=set()
                        for raw in candidates:
                            row=self._record(raw)
                            if has_public_evidence(row):
                                sources.add(row["entity_id"])
                        if len(sources)>128:
                            raise LedgerUnavailable("Incoming graph exceeds safe subject budget")
                        expanded.update(sources)
                    if len(expanded)>258:
                        raise LedgerUnavailable("Expanded graph exceeds safe subject budget")
                rows=connection.execute(
                    "SELECT r.claim_id,r.revision,r.payload FROM hdvia_knowledge.claim_revision r "
                    "WHERE r.payload->>'entity_id'=ANY(%s::text[]) "
                    "AND r.payload->>'status'='VERIFIED' AND NOT EXISTS ("
                    "SELECT 1 FROM hdvia_knowledge.claim_revision n WHERE n.claim_id=r.claim_id "
                    "AND (n.revision>r.revision OR n.payload->>'status'='REVOKED')) "
                    "ORDER BY r.claim_id LIMIT %s",(sorted(expanded),limit+1),
                ).fetchall()
                if len(rows)>limit:
                    raise LedgerUnavailable("Scoped knowledge exceeds safe row budget")
                decoded=tuple(self._record(row) for row in rows)
            return version,decoded
        except (self._driver.Error, ValueError):
            raise LedgerUnavailable("Could not verify scoped subjects") from None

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

