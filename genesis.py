"""One-time genesis of the specifically approved clean Neon main; never use a legacy database."""
import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import secrets
import socket
import ssl
import struct
import subprocess
import sys
import tempfile
from psycopg import connect, sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo

CANDIDATE = '5411ca69c1fbeb0e042721a084b53f8f465345bf'
TARGET = '858f8ece413caf7b2d2ec2ea9ce967e664143767092d341839a007ebc2b858b5'
EXPECTED_MIGRATIONS = ('20261206_001', '20261211_001', '20261214_001', '20261214_002', '20261215_001', '20261219_001', '20261219_002')
FILES = ('001_knowledge_ledger.sql', '002_knowledge_ledger_runtime.sql', '003_knowledge_ledger_task_checkpoint.sql', '004_native_vercel_automation.sql', '005_production_knowledge_reader.sql', '006_knowledge_ledger_scoped_read.sql')
ALLOWED_COUNTS = {'public.schema_migrations': 7, 'public.role_permissions': 11, 'hdvia_knowledge.ledger_version': 1}

class Hold(RuntimeError):
    pass

def ensure(ok, label):
    if not ok:
        raise Hold(label)

def repo_sha(path):
    return subprocess.check_output(['git', '-C', str(path), 'rev-parse', 'HEAD'], text=True).strip()

def counts(conn):
    result = {}
    tables = conn.execute("SELECT schemaname, tablename FROM pg_tables WHERE schemaname NOT IN ('pg_catalog','information_schema') AND schemaname NOT LIKE 'pg_temp_%' ORDER BY 1,2").fetchall()
    for schema, table in tables:
        result[f'{schema}.{table}'] = conn.execute(sql.SQL('SELECT count(*) FROM {}.{}').format(sql.Identifier(schema), sql.Identifier(table))).fetchone()[0]
    return result

def structure(conn):
    return conn.execute("SELECT table_schema,table_name,column_name,data_type,is_nullable,column_default,is_identity,identity_generation FROM information_schema.columns WHERE table_schema IN ('public','hdvia_knowledge') ORDER BY table_schema,table_name,ordinal_position").fetchall(), conn.execute("SELECT schemaname,tablename,indexname,indexdef FROM pg_indexes WHERE schemaname IN ('public','hdvia_knowledge') ORDER BY 1,2,3").fetchall(), conn.execute("SELECT n.nspname,c.relname,con.conname,pg_get_constraintdef(con.oid) FROM pg_constraint con JOIN pg_class c ON c.oid=con.conrelid JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname IN ('public','hdvia_knowledge') ORDER BY 1,2,3").fetchall()

def check_client_tls(host, port):
    # Neon terminates TLS at its proxy; pg_stat_ssl describes the proxy-to-backend
    # connection, not necessarily the client's encrypted connection.
    ctx = ssl.create_default_context(cafile='/etc/ssl/certs/ca-certificates.crt')
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    with socket.create_connection((host, int(port)), timeout=10) as raw:
        raw.sendall(struct.pack('!II', 8, 80877103))
        ensure(raw.recv(1) == b'S', 'Endpoint refused PostgreSQL SSL negotiation')
        with ctx.wrap_socket(raw, server_hostname=host) as encrypted:
            ensure(encrypted.version() in ('TLSv1.2','TLSv1.3') and encrypted.getpeercert(), 'TLS certificate or version verification failed')

def target_conninfo():
    value = os.environ.pop('HDVIA_GENESIS_DATABASE_URL', '')
    ensure(bool(value), 'Missing environment secret; no connection attempted')
    try:
        parts = conninfo_to_dict(value)
        port = str(parts.get('port') or '5432')
        check = '|'.join([parts.get('host',''), parts.get('dbname',''), parts.get('user',''), port])
        ensure(hashlib.sha256(check.encode()).hexdigest() == TARGET, 'Wrong endpoint, DB, role or port; no connection attempted')
        ensure(bool(parts.get('password')), 'Password missing')
        ensure(set(parts) <= {'host','dbname','user','port','password','sslmode','channel_binding','sslrootcert','connect_timeout'}, 'Unexpected connection options')
        # Prevent errors from leaking either URI or password in public logs.
        return make_conninfo(host=parts['host'], dbname=parts['dbname'], user=parts['user'], port=port, password=parts['password'], sslmode='verify-full', sslrootcert='/etc/ssl/certs/ca-certificates.crt', channel_binding='require', connect_timeout=10), parts
    except Hold:
        raise
    except Exception:
        raise Hold('Invalid connection string') from None

def validate_reader(conn):
    attrs = conn.execute("SELECT rolcanlogin,rolsuper,rolcreatedb,rolcreaterole,rolinherit FROM pg_roles WHERE rolname='hdvia_production_reader'").fetchone()
    ensure(attrs == (False, False, False, False, False), 'Reader role attributes mismatch')
    grants = conn.execute("SELECT has_table_privilege('hdvia_production_reader','hdvia_knowledge.current_claim','SELECT'),has_table_privilege('hdvia_production_reader','hdvia_knowledge.ledger_version','SELECT'),has_table_privilege('hdvia_production_reader','hdvia_knowledge.claim_revision','INSERT'),has_function_privilege('hdvia_production_reader','hdvia_knowledge.append_revision(text,integer,jsonb)','EXECUTE')").fetchone()
    ensure(grants == (True,True,False,False), 'Reader privileges mismatch')

def check_final(conn):
    migrations = tuple(r[0] for r in conn.execute('SELECT version FROM public.schema_migrations ORDER BY version'))
    ensure(migrations == EXPECTED_MIGRATIONS, 'Python migration ledger mismatch')
    inventory = counts(conn)
    ensure(all(inventory.get(t)==v for t,v in ALLOWED_COUNTS.items()), 'Static baseline rows mismatch')
    ensure(all(n == ALLOWED_COUNTS.get(t,0) for t,n in inventory.items()), 'Unexpected operation data')
    ensure(conn.execute('SELECT generation,ready FROM hdvia_knowledge.ledger_version WHERE singleton').fetchone() == (0,False), 'Knowledge ledger is not gated')
    ensure(conn.execute("SELECT to_regclass('public.hdvia_runtime_bootstrap') IS NULL").fetchone()[0], 'Unexpected admin/bootstrap fingerprint')
    validate_reader(conn)
    return inventory, structure(conn)

def main():
    ensure((Path(__file__).parent/'genesis-request.txt').is_file() and (Path(__file__).parent/'genesis-request.txt').read_text().strip()=="AUTHORIZE CLEAN GENESIS 5411ca69c1fbeb0e042721a084b53f8f465345bf AFTER REHEARSAL 50476567117", 'Explicit genesis request missing; no connection attempted')
    ensure(os.environ.get('GITHUB_REF') == 'refs/heads/infra/neon-genesis-5411ca6', 'Wrong git branch')
    ensure(os.environ.get('HDVIA_AUTOMATION_STOP') == '1', 'STOP not active')
    candidate = Path(sys.argv[1]).resolve()
    ensure(repo_sha(candidate)==CANDIDATE, 'Candidate SHA mismatch')
    ensure(not subprocess.check_output(['git','-C',str(candidate),'status','--porcelain'],text=True).strip(), 'Candidate working tree changed')
    dsn, parts = target_conninfo()
    stage = 'TLS and clean preflight'
    try:
        check_client_tls(parts['host'], parts.get('port') or '5432')
        with connect(dsn) as conn:
            db, user, version, backend_tls = conn.execute("SELECT current_database(),current_user,current_setting('server_version_num')::int,(SELECT ssl FROM pg_stat_ssl WHERE pid=pg_backend_pid())").fetchone()
            ensure(db == parts['dbname'] and user == parts['user'], 'Identity mismatch')
            ensure(180000 <= version < 190000, 'PostgreSQL 18 required')
            params = conn.info.get_parameters()
            ensure(params.get('sslmode') == 'verify-full' and params.get('channel_binding') == 'require', 'Verified TLS and channel binding required')
            # libpq rejects connections failing verify-full or required channel binding.
            if hasattr(conn.pgconn, 'ssl_in_use'):
                ensure(conn.pgconn.ssl_in_use, 'Client connection did not use TLS')
            ensure(not counts(conn), 'Target is not white; no automatic reset')
            ensure(conn.execute("SELECT NOT EXISTS(SELECT 1 FROM pg_roles WHERE rolname='hdvia_production_reader')").fetchone()[0], 'Reader role already exists; no automatic change')
            ensure(conn.execute("SELECT has_schema_privilege(current_user,'public','CREATE'),has_database_privilege(current_user,current_database(),'CREATE')").fetchone() == (True,True),'Genesis DDL permission missing')
        print('PASS: verified target, TLS, PostgreSQL 18, zero application tables', flush=True)
        stage = 'Python migration'
        for key in ('NEON_DATABASE_URL','NEON_POSTGRES_URL','NEON_DATABASE_URL_UNPOOLED','DATABASE_URL','POSTGRES_URL','POSTGRES_PRISMA_URL','SUPABASE_DB_URL','HDVIA_PREVIEW_DATABASE_URL','VERCEL','VERCEL_ENV','HDVIA_ADMIN_EMAIL','HDVIA_DEMO_ADMIN_PASSWORD'):
            os.environ.pop(key, None)
        os.environ['NEON_DATABASE_URL'] = dsn
        os.environ['HDVIA_AUTOMATION_STOP'] = '1'
        os.environ['HDVIA_PRODUCTION_LEDGER_READ'] = '0'
        os.environ['HDVIA_SECRET_KEY'] = secrets.token_urlsafe(32)
        with tempfile.TemporaryDirectory(prefix='hdvia-rehearsal-') as tmp:
            os.environ['HDVIA_RUNTIME_ROOT'] = tmp
            sys.path.insert(0,str(candidate))
            os.chdir(candidate)
            # No arbitrary outbound HTTP calls during the application's initialization.
            addresses = {i[4][0] for i in socket.getaddrinfo(parts['host'], 5432, type=socket.SOCK_STREAM)}
            def limit_network(event, args):
                if event == 'socket.connect':
                    addr = args[1]
                    if not (isinstance(addr, tuple) and len(addr)>=2 and addr[0] in addresses|{parts['host']} and addr[1]==5432):
                        raise PermissionError('Outbound connection blocked in migration rehearsal')
                if event == 'socket.getaddrinfo' and args[0] not in addresses|{parts['host']}:
                    raise PermissionError('External DNS blocked in migration rehearsal')
            sys.addaudithook(limit_network)
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                import app
                from db_migrations import MIGRATIONS
                ensure(tuple(m[0] for m in MIGRATIONS)==EXPECTED_MIGRATIONS,'Unexpected migration source')
                app.init_db()
            stage = 'SQL migration'
            checksums = {}
            with connect(dsn) as conn:
                for file in FILES:
                    raw = (candidate/'migrations'/file).read_bytes()
                    checksums[file] = hashlib.sha256(raw).hexdigest()
                    conn.execute(raw.decode('utf-8'), prepare=False)
            print('PASS: seven Python and six original SQL migrations committed', flush=True)
            stage = 'schema and idempotence'
            with connect(dsn) as conn:
                before, schema_before = check_final(conn)
                ensure((len(before),len(schema_before[1]),len(schema_before[2]))==(31,46,246),'Genesis inventory differs from successful rehearsal')
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                app.init_db()
            with connect(dsn) as conn:
                # 005 is intentionally one-time. Verify attributes/ACL instead of re-creating an existing role.
                for file in FILES:
                    if file != '005_production_knowledge_reader.sql':
                        conn.execute((candidate/'migrations'/file).read_text(encoding='utf-8'), prepare=False)
                after, schema_after = check_final(conn)
                ensure(before==after and schema_before==schema_after, 'Rerun changed schema or row counts')
            stage = 'rollback witness'
            with connect(dsn) as conn:
                conn.execute('CREATE TABLE public.hdvia_genesis_rollback_witness (id integer)')
                conn.rollback()
                ensure(conn.execute("SELECT to_regclass('public.hdvia_genesis_rollback_witness') IS NULL").fetchone()[0], 'DDL rollback failed')
            print(json.dumps({'candidate':CANDIDATE,'python_migrations':7,'sql_migrations':6,'application_tables':len(after),'indexes':len(schema_after[1]),'constraints':len(schema_after[2]),'nonempty_baseline_tables':sum(n>0 for n in after.values()),'idempotence':'PASS','rollback_witness':'PASS','reader_acl':'PASS','admin_fingerprint':'HOLD_NOT_PROVISIONED','backup_restore':'HOLD_NOT_RUN','sha256':checksums},sort_keys=True), flush=True)
            print('GENESIS INITIALIZATION PASS; B2 remains HOLD pending restore and runtime/admin review', flush=True)
    except Hold:
        raise
    except BaseException as error:
        # Never emit psycopg errors, tracebacks or process environment in public workflow log.
        raise Hold(f'{stage}: {type(error).__name__}; SQLSTATE={getattr(error,"sqlstate",None) or "NA"}') from None
    finally:
        os.environ.pop('NEON_DATABASE_URL',None)

if __name__=='__main__':
    try:
        main()
    except Hold as error:
        print('HOLD:', str(error), file=sys.stderr)
        raise SystemExit(1) from None
