"""Private, checksum-pinned vector resources; no outbound network or SQLite fallback for quota."""
import gzip
import hashlib
import io
import re
import sqlite3
import zlib
from contextlib import closing
from functools import lru_cache
from pathlib import Path

from map_release import release_file_identity
from persistent_db import database_url

BUNDLE_PATH = "data/maps/releases/private-vector-v1.sqlite"
MAX_PACK = 128 * 1024 * 1024
MAX_RESOURCE = 768 * 1024
PIN = re.compile(r"[0-9a-f]{64}")
FORMAT = "HDVIA_PRIVATE_VECTOR_V1"


def _connect(path):
    db = sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)
    db.execute("PRAGMA query_only=ON")
    db.execute("PRAGMA trusted_schema=OFF")
    return db


@lru_cache(maxsize=2)
def _verified(root, pin, identity):
    try:
        path = (Path(root) / BUNDLE_PATH).resolve(strict=True)
        if not path.is_relative_to(Path(root).resolve()) or not 0 < identity[2] <= MAX_PACK:
            return None
        with path.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != pin:
                return None
        with closing(_connect(path)) as db:
            if db.execute("SELECT format FROM metadata LIMIT 2").fetchall() != [(FORMAT,)]:
                return None
            # Required schema is checked before any asset can be delivered.
            db.execute("SELECT r.path,r.content_type,b.encoding,b.raw_size,b.raw_sha,b.payload FROM resources r JOIN blobs b ON r.blob_id=b.id LIMIT 0")
        return path if release_file_identity(root, BUNDLE_PATH) == identity else None
    except (OSError, ValueError, sqlite3.Error):
        return None


def verified_bundle(root, pin):
    if not isinstance(pin, str) or not PIN.fullmatch(pin):
        return None
    identity = release_file_identity(root, BUNDLE_PATH)
    if not identity:
        return None
    path = _verified(str(Path(root).resolve()), pin, identity)
    return (path, identity) if path and release_file_identity(root, BUNDLE_PATH) == identity else None


def reserve(size):
    """Reserve bytes + one request in a durable shared transaction before data is served.

    No retry on uncertainty: a commit might have succeeded. Runtime role can only
    execute the separately reviewed PostgreSQL function; no automatic DDL/budget setup.
    """
    if type(size) is not int or not 1 <= size <= MAX_RESOURCE:
        return 503
    url = database_url()
    if not url:
        return 503
    try:
        import psycopg
        with psycopg.connect(url, connect_timeout=2) as db:
            db.execute("SET LOCAL statement_timeout = '1500ms'")
            db.execute("SET LOCAL lock_timeout = '1000ms'")
            result = db.execute("SELECT map_quota.reserve_tile(%s)", (size,)).fetchone()
        # Only return success after commit, not before.
        return 200 if result == (True,) else 429 if result == (False,) else 503
    except Exception:
        # Fail closed without leaking DSN/SQL errors to users or logs.
        return 503


def read_resource(root, pin, path, content_type):
    """Called only after application STOP, host, authenticated user and style pin gates."""
    pack = verified_bundle(root, pin)
    if not pack:
        return None, 503
    file, identity = pack
    try:
        with closing(_connect(file)) as db:
            row = db.execute(
                "SELECT r.content_type,b.encoding,b.raw_size,b.raw_sha,length(b.payload),b.id "
                "FROM resources r JOIN blobs b ON r.blob_id=b.id WHERE r.path=?", (path,)
            ).fetchone()
            if row is None:
                if content_type != "application/vnd.mapbox-vector-tile":
                    return None, 404
                status = reserve(1)
                if release_file_identity(root, BUNDLE_PATH) != identity:
                    return None, 503
                return (b"", 200) if status == 200 else (None, status)
            actual, encoding, size, digest, encoded_size, blob_id = row
            if (actual != content_type or encoding not in ("identity", "gzip")
                    or type(size) is not int or not 0 < size <= MAX_RESOURCE
                    or not isinstance(digest, str) or not PIN.fullmatch(digest)
                    or type(encoded_size) is not int or not 0 < encoded_size <= MAX_RESOURCE):
                return None, 502
            status = reserve(size)
            if status != 200:
                return None, status
            encoded = db.execute("SELECT payload FROM blobs WHERE id=?", (blob_id,)).fetchone()
            if not encoded or not isinstance(encoded[0], bytes) or len(encoded[0]) != encoded_size:
                return None, 502
            if encoding == "gzip":
                with gzip.GzipFile(fileobj=io.BytesIO(encoded[0])) as stream:
                    body = stream.read(MAX_RESOURCE + 1)
            else:
                body = encoded[0]
            if (len(body) != size or hashlib.sha256(body).hexdigest() != digest
                    or release_file_identity(root, BUNDLE_PATH) != identity):
                return None, 502
            return body, 200
    except (OSError, ValueError, TypeError, sqlite3.Error, EOFError, zlib.error):
        return None, 502
