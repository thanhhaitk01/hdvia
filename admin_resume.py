"""Resume verification of the already-created sole administrator; never create another account."""
import contextlib
import io
import os
from pathlib import Path
import re
import secrets
import socket
import subprocess
import sys
import tempfile
from psycopg import connect
from genesis import CANDIDATE, Hold, ensure, target_conninfo, check_client_tls, check_final, counts, structure, validate_reader, repo_sha

REQUEST = "VERIFY EXISTING INITIAL HDVIA ADMIN AFTER 50478365965 ATTEMPT 2 ON 5411ca69c1fbeb0e042721a084b53f8f465345bf"
BASELINE = {'public.schema_migrations':7,'public.role_permissions':11,'hdvia_knowledge.ledger_version':1,
            'public.users':1,'public.user_identity_profiles':1,'public.hdvia_runtime_bootstrap':1}

def verify_admin(conn,email,password,marker,check_password_hash):
    inventory=counts(conn)
    ensure(len(inventory)==32 and all(inventory.get(k)==v for k,v in BASELINE.items())
           and all(v==BASELINE.get(k,0) for k,v in inventory.items()),'Unexpected baseline row counts after admin provisioning')
    user=conn.execute("SELECT id,email,password_hash,role,trust_level,status FROM public.users").fetchone()
    ensure(user is not None and user[1]==email and user[3:]==('SUPER_ADMIN','L4','ACTIVE') and check_password_hash(user[2],password),'Admin identity/credential or role mismatch')
    ensure(conn.execute("SELECT user_id,account_type,verification_status FROM public.user_identity_profiles").fetchone()==(user[0],'SUPER_ADMIN','VERIFIED'),'Admin identity profile mismatch')
    ensure(conn.execute("SELECT fingerprint FROM public.hdvia_runtime_bootstrap WHERE name='warehouse'").fetchone()==(marker,),'Runtime bootstrap marker mismatch')
    ensure(conn.execute("SELECT generation,ready FROM hdvia_knowledge.ledger_version WHERE singleton").fetchone()==(0,False),'Knowledge ledger not stopped')
    validate_reader(conn)
    return inventory,structure(conn),user[0],user[2]

def main():
    ensure(os.environ.get('GITHUB_REF')=='refs/heads/infra/neon-genesis-5411ca6' and os.environ.get('HDVIA_AUTOMATION_STOP')=='1','Wrong scope or STOP')
    request=Path(__file__).parent/'admin-resume-request.txt'
    ensure(request.is_file() and request.read_text().strip()==REQUEST,'Explicit admin verification request absent')
    candidate=Path(sys.argv[1]).resolve()
    ensure(repo_sha(candidate)==CANDIDATE and not subprocess.check_output(['git','-C',str(candidate),'status','--porcelain'],text=True).strip(),'Wrong candidate or dirty checkout')
    email=os.environ.pop('HDVIA_BOOTSTRAP_ADMIN_EMAIL','').strip().lower()
    password=os.environ.pop('HDVIA_BOOTSTRAP_ADMIN_PASSWORD','')
    ensure(len(email)<=254 and re.fullmatch(r'[^@\s]+@[^@\s]+\.[^@\s]+',email) is not None,'Admin email secret missing or invalid')
    ensure(16<=len(password)<=256 and password==password.strip() and password.lower()!=email,'Use a unique admin password of at least 16 characters')
    dsn,parts=target_conninfo()
    stage='preflight'
    try:
        check_client_tls(parts['host'],parts.get('port') or '5432')
        with connect(dsn) as conn:
            ensure(conn.execute("SELECT current_database(),current_user,current_setting('server_version_num')::int").fetchone()[:2]==(parts['dbname'],parts['user']),'Unexpected database identity')
            ensure(180000<=conn.execute("SELECT current_setting('server_version_num')::int").fetchone()[0]<190000,'PostgreSQL 18 required')
            ensure(conn.execute("SELECT count(*) FROM public.users").fetchone()[0]==1,'Expected exactly one pre-existing admin; no creation allowed')
            ensure(conn.execute("SELECT count(*) FROM public.hdvia_runtime_bootstrap WHERE name='warehouse'").fetchone()[0]==1,'Expected existing bootstrap marker')
        print('PASS: existing singleton admin detected; no new account creation permitted',flush=True)
        stage='bootstrap'
        for key in ('NEON_DATABASE_URL','NEON_POSTGRES_URL','NEON_DATABASE_URL_UNPOOLED','DATABASE_URL','POSTGRES_URL','POSTGRES_PRISMA_URL','SUPABASE_DB_URL','HDVIA_PREVIEW_DATABASE_URL','VERCEL','VERCEL_ENV','HDVIA_ADMIN_EMAIL','HDVIA_DEMO_ADMIN_PASSWORD'):
            os.environ.pop(key,None)
        os.environ.update(NEON_DATABASE_URL=dsn,HDVIA_AUTOMATION_STOP='1',HDVIA_PRODUCTION_LEDGER_READ='0',HDVIA_SECRET_KEY=secrets.token_urlsafe(32),HDVIA_ADMIN_EMAIL=email,HDVIA_DEMO_ADMIN_PASSWORD=password)
        with tempfile.TemporaryDirectory(prefix='hdvia-admin-') as tmp:
            os.environ['HDVIA_RUNTIME_ROOT']=tmp
            sys.path.insert(0,str(candidate))
            os.chdir(candidate)
            addresses={i[4][0] for i in socket.getaddrinfo(parts['host'],5432,type=socket.SOCK_STREAM)}
            def limit_network(event,args):
                if event=='socket.connect':
                    addr=args[1]
                    if not (isinstance(addr,tuple) and len(addr)>=2 and addr[0] in addresses|{parts['host']} and addr[1]==5432):
                        raise PermissionError('Outbound connection blocked')
                if event=='socket.getaddrinfo' and args[0] not in addresses|{parts['host']}:
                    raise PermissionError('External DNS blocked')
            sys.addaudithook(limit_network)
            with contextlib.redirect_stdout(io.StringIO()),contextlib.redirect_stderr(io.StringIO()):
                import app
                from werkzeug.security import check_password_hash
                first_marker=app._bootstrap_fingerprint()
            with connect(dsn) as conn:
                before=verify_admin(conn,email,password,first_marker,check_password_hash)
            stage='credential-free runtime fingerprint'
            os.environ.pop('HDVIA_ADMIN_EMAIL',None)
            os.environ.pop('HDVIA_DEMO_ADMIN_PASSWORD',None)
            with contextlib.redirect_stdout(io.StringIO()),contextlib.redirect_stderr(io.StringIO()):
                app.init_db()
                runtime_marker=app._bootstrap_fingerprint()
                ensure(runtime_marker!=first_marker,'Runtime fingerprint did not change')
                app.init_db()
            with connect(dsn) as conn:
                after=verify_admin(conn,email,password,runtime_marker,check_password_hash)
                ensure(before==after,'Reinitialization changed admin, privileges or inventory')
            print('PASS: existing sole active SUPER_ADMIN verified against the authorized password and exact candidate profile; credential-free runtime marker and idempotence verified; no operational data imported',flush=True)
    except Hold: raise
    except BaseException as exc: raise Hold(stage+': '+type(exc).__name__+' SQLSTATE='+str(getattr(exc,'sqlstate',None) or 'NA')) from None
    finally:
        for key in ('NEON_DATABASE_URL','HDVIA_ADMIN_EMAIL','HDVIA_DEMO_ADMIN_PASSWORD'):
            os.environ.pop(key,None)

if __name__=='__main__':
    try: main()
    except Hold as e: print('HOLD:',str(e),file=sys.stderr); raise SystemExit(1) from None
