"""Approved clean genesis backup/restore verifier, no retained artifacts."""
import hashlib, json, os, re, subprocess, tempfile, time, uuid, sys
from pathlib import Path
from psycopg import connect
from genesis import CANDIDATE, Hold, ensure, target_conninfo, check_client_tls, check_final

def docker(args, env=None, data=None, out=None, check=True):
    r=subprocess.run(['docker',*args],env=env,input=data,stdout=out if out is not None else subprocess.PIPE,stderr=subprocess.PIPE,timeout=150)
    if check and r.returncode:
        # Remote pg_dump may include secret-adjacent metadata: suppress all diagnostics.
        detail='operation='+args[0]
        if args[0]=='exec' and len(args)>2:
            detail+=' local='+('pg_restore' if 'pg_restore' in args else 'psql' if 'psql' in args else 'other')
            raw=r.stderr.decode(errors='replace').lower()
            categories={'already exists':'already_exists','does not exist':'missing_object','permission denied':'permission_denied','connection refused':'connection_refused','could not connect':'connect_error','not a valid archive':'invalid_archive','could not execute query':'query_error','is not running':'container_stopped','authentication':'authentication','syntax error':'syntax_error','must be owner':'owner_error','cannot be dropped':'dependency_error'}
            detail+=' categories='+','.join(v for k,v in categories.items() if k in raw)
            if re.search(r'role "[^"\n]+" does not exist',raw): detail+=' missing_role=true'
            if re.search(r'schema "[^"\n]+" does not exist',raw): detail+=' missing_schema=true'
            if re.search(r'extension "[^"\n]+"[^\n]*(?:not available|does not exist)',raw): detail+=' missing_extension=true'
            # Non-sensitive SQLSTATE and exit code only; omit raw text and identifiers.
        raise Hold('Docker PostgreSQL operation failed; '+detail+' exit='+str(r.returncode))
    return r

def identifier(s):
    ensure(re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*',s) is not None,'Unexpected identifier')
    return '"'+s+'"'

def json_sql(q):
    return "SELECT coalesce(jsonb_agg(to_jsonb(x)),'[]'::jsonb)::text FROM ("+q+") x"

def main():
    ensure((Path(__file__).parent/'genesis-request.txt').is_file() and (Path(__file__).parent/'genesis-request.txt').read_text().strip()=="AUTHORIZE CLEAN GENESIS 5411ca69c1fbeb0e042721a084b53f8f465345bf AFTER REHEARSAL 50476567117", 'Explicit genesis request missing; no connection attempted')
    ensure(os.environ.get('GITHUB_REF')=='refs/heads/infra/neon-genesis-5411ca6' and os.environ.get('HDVIA_AUTOMATION_STOP')=='1','Wrong branch or STOP')
    dsn,parts=target_conninfo()
    check_client_tls(parts['host'],parts.get('port') or '5432')
    name='hdvia-restore-'+uuid.uuid4().hex[:10]
    started=False
    stage='verified baseline'
    queries = {
      'columns': "SELECT table_schema,table_name,column_name,data_type,is_nullable,column_default,is_identity,identity_generation FROM information_schema.columns WHERE table_schema IN ('public','hdvia_knowledge') ORDER BY 1,2,ordinal_position",
      'indexes': "SELECT schemaname,tablename,indexname,indexdef FROM pg_indexes WHERE schemaname IN ('public','hdvia_knowledge') ORDER BY 1,2,3",
      'constraints': "SELECT n.nspname,c.relname,con.conname,pg_get_constraintdef(con.oid) FROM pg_constraint con JOIN pg_class c ON c.oid=con.conrelid JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname IN ('public','hdvia_knowledge') ORDER BY 1,2,3",
      'owners': "SELECT n.nspname,c.relname,c.relkind,pg_get_userbyid(c.relowner) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname IN ('public','hdvia_knowledge') AND c.relkind IN ('r','p','v','S','m') ORDER BY 1,2,3",
      'acl': "SELECT n.nspname,c.relname,CASE WHEN a.grantee=0 THEN 'PUBLIC' ELSE pg_get_userbyid(a.grantee) END AS grantee,pg_get_userbyid(a.grantor) AS grantor,a.privilege_type,a.is_grantable FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace CROSS JOIN LATERAL aclexplode(coalesce(c.relacl,acldefault(CASE WHEN c.relkind='S' THEN 's'::\"char\" ELSE 'r'::\"char\" END,c.relowner))) a WHERE n.nspname IN ('public','hdvia_knowledge') AND c.relkind IN ('r','p','v','S','m') ORDER BY 1,2,3,4,5,6",
      'acl_raw': "SELECT n.nspname,c.relname,CASE WHEN a.grantee=0 THEN 'PUBLIC' ELSE pg_get_userbyid(a.grantee) END AS grantee,pg_get_userbyid(a.grantor) AS grantor,a.privilege_type,a.is_grantable FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace CROSS JOIN LATERAL aclexplode(c.relacl) a WHERE n.nspname IN ('public','hdvia_knowledge') AND c.relkind IN ('r','p','v','S','m') ORDER BY 1,2,3,4,5,6",
      'acl_form': "SELECT n.nspname,c.relname,c.relacl IS NULL AS implicit_default,coalesce(c.relacl=acldefault(CASE WHEN c.relkind='S' THEN 's'::\"char\" ELSE 'r'::\"char\" END,c.relowner),true) AS default_equivalent FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname IN ('public','hdvia_knowledge') AND c.relkind IN ('r','p','v','S','m') ORDER BY 1,2",
      'schema_acl': "SELECT n.nspname,pg_get_userbyid(n.nspowner) AS owner,CASE WHEN a.grantee=0 THEN 'PUBLIC' ELSE pg_get_userbyid(a.grantee) END AS grantee,pg_get_userbyid(a.grantor) AS grantor,a.privilege_type,a.is_grantable FROM pg_namespace n CROSS JOIN LATERAL aclexplode(coalesce(n.nspacl,acldefault('n',n.nspowner))) a WHERE n.nspname IN ('public','hdvia_knowledge') ORDER BY 1,2,3,4,5,6",
      'routine_acl': "SELECT n.nspname,p.proname,pg_get_function_identity_arguments(p.oid) AS args,pg_get_userbyid(p.proowner) AS owner,CASE WHEN a.grantee=0 THEN 'PUBLIC' ELSE pg_get_userbyid(a.grantee) END AS grantee,pg_get_userbyid(a.grantor) AS grantor,a.privilege_type,a.is_grantable FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace CROSS JOIN LATERAL aclexplode(coalesce(p.proacl,acldefault('f',p.proowner))) a WHERE n.nspname IN ('public','hdvia_knowledge') ORDER BY 1,2,3,4,5,6,7,8",
      'column_acl': "SELECT n.nspname,c.relname,at.attname,CASE WHEN a.grantee=0 THEN 'PUBLIC' ELSE pg_get_userbyid(a.grantee) END AS grantee,pg_get_userbyid(a.grantor) AS grantor,a.privilege_type,a.is_grantable FROM pg_attribute at JOIN pg_class c ON c.oid=at.attrelid JOIN pg_namespace n ON n.oid=c.relnamespace CROSS JOIN LATERAL aclexplode(at.attacl) a WHERE n.nspname IN ('public','hdvia_knowledge') AND at.attnum>0 AND NOT at.attisdropped ORDER BY 1,2,3,4,5,6,7",
      'reader': "SELECT has_table_privilege('hdvia_production_reader','hdvia_knowledge.current_claim','SELECT') AS r,has_table_privilege('hdvia_production_reader','hdvia_knowledge.ledger_version','SELECT') AS v,has_table_privilege('hdvia_production_reader','hdvia_knowledge.claim_revision','INSERT') AS i,has_function_privilege('hdvia_production_reader','hdvia_knowledge.append_revision(text,integer,jsonb)','EXECUTE') AS e",
    }
    try:
        with connect(dsn) as c:
            ensure(c.execute('SELECT current_database(),current_user').fetchone()==(parts['dbname'],parts['user']),'Wrong identity')
            counts,_=check_final(c)
            public_baseline=c.execute("SELECT pg_get_userbyid(n.nspowner),i.initprivs::text FROM pg_namespace n JOIN pg_init_privs i ON i.objoid=n.oid AND i.classoid='pg_namespace'::regclass AND i.objsubid=0 WHERE n.nspname='public' AND i.privtype='i'").fetchone()
            ensure(public_baseline is not None and public_baseline[0]=='pg_database_owner' and public_baseline[1] is not None,'Unexpected source public bootstrap privileges')
            owner=c.execute('SELECT pg_get_userbyid(datdba) FROM pg_database WHERE datname=current_database()').fetchone()[0]
            # Include provider-defined ACL principals in local-only restore. They are
            # all recreated NOLOGIN, with no provider credentials, in the network-none VM.
            principals={name for (name,) in c.execute("SELECT rolname FROM pg_roles WHERE rolname NOT LIKE 'pg_%' AND rolname<>'postgres'") if re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*',name)}
            for t in sorted(counts):
                queries['rows:'+t]='SELECT to_jsonb(t) AS row FROM '+'.'.join(map(identifier,t.split('.')))+' t ORDER BY to_jsonb(t)::text'
            expected={k:json.loads(c.execute(json_sql(q)).fetchone()[0]) for k,q in queries.items()}
        stage='PG18 backup'
        image=docker(['image','inspect','--format','{{.Id}}','postgres:18']).stdout.decode().strip()
        ensure(re.fullmatch(r'sha256:[0-9a-f]{64}',image) is not None,'Image digest missing')
        version=docker(['run','--rm','--network','none',image,'pg_dump','--version']).stdout.decode().strip()
        ensure(' 18.' in version,'pg_dump major mismatch')
        env=dict(os.environ,PGHOST=parts['host'],PGPORT=parts.get('port') or '5432',PGDATABASE=parts['dbname'],PGUSER=parts['user'],PGPASSWORD=parts['password'],PGSSLMODE='verify-full',PGSSLROOTCERT='/tmp/ca.pem',PGCHANNELBINDING='require',PGCONNECT_TIMEOUT='10')
        cmd=['run','--rm','--network','host']
        for k in ('PGHOST','PGPORT','PGDATABASE','PGUSER','PGPASSWORD','PGSSLMODE','PGSSLROOTCERT','PGCHANNELBINDING','PGCONNECT_TIMEOUT'): cmd+=['-e',k]
        cmd+=['-v','/etc/ssl/certs/ca-certificates.crt:/tmp/ca.pem:ro',image,'pg_dump','--schema=public','--schema=hdvia_knowledge','--no-publications','--no-subscriptions']
        with tempfile.TemporaryDirectory(dir=os.environ.get('RUNNER_TEMP'),prefix='hdvia-restore-') as tmp:
            schema=Path(tmp)/'schema.sql'; backup=Path(tmp)/'full.dump'
            with schema.open('wb') as f: docker(cmd+['--schema-only','--format=plain'],env=env,out=f)
            with backup.open('wb') as f: docker(cmd+['--format=custom'],env=env,out=f)
            ensure(schema.stat().st_size and backup.stat().st_size,'Empty backup')
            env.pop('PGPASSWORD',None)
            print('PASS: schema and full backup created without public artifact',flush=True)
            stage='local isolated restore'
            docker(['run','-d','--rm','--network','none','--name',name,'-e','POSTGRES_HOST_AUTH_METHOD=trust',image]); started=True
            for _ in range(60):
                if docker(['exec',name,'pg_isready','-h','127.0.0.1','-U','postgres'],check=False).returncode==0: break
                time.sleep(1)
            else: raise Hold('Local restore database unavailable')
            time.sleep(2)
            roles=principals|{owner,parts['user'],'hdvia_production_reader'}
            create='\n'.join('CREATE ROLE '+identifier(r)+' NOLOGIN '+('NOINHERIT' if r=='hdvia_production_reader' else 'INHERIT')+';' for r in sorted(roles))+'\nCREATE DATABASE hdvia OWNER '+identifier(owner)+';\n'
            docker(['exec','-i',name,'psql','-X','-v','ON_ERROR_STOP=1','-U','postgres','-d','postgres'],data=create.encode())
            # pg_dump can include a CREATE SCHEMA public entry while relying on
            # PostgreSQL bootstrap privileges (pg_init_privs) for the public
            # schema's baseline. Preserve that existing EMPTY schema only after
            # proving its owner and full ACL equal the source's initial ACL;
            # skip exactly its redundant CREATE entry, not its ACL/data entries.
            local_baseline=docker(['exec',name,'psql','-X','-At','-F','|','-v','ON_ERROR_STOP=1','-U','postgres','-d','hdvia','-c',"SELECT pg_get_userbyid(nspowner),nspacl::text FROM pg_namespace WHERE nspname='public'"]).stdout.decode().strip().split('|')
            ensure(tuple(local_baseline)==tuple(public_baseline),'Local public bootstrap ACL mismatch')
            local_empty=docker(['exec',name,'psql','-X','-At','-v','ON_ERROR_STOP=1','-U','postgres','-d','hdvia','-c',"SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname='public'"]).stdout.decode().strip()
            ensure(local_empty=='0','Local public schema is not empty')
            toc=docker(['exec','-i',name,'pg_restore','--list'],data=backup.read_bytes()).stdout.decode()
            toc_lines=toc.splitlines()
            matching=[i for i,line in enumerate(toc_lines) if re.search(r'^\d+;[^\n]*\bSCHEMA - public\b',line)]
            ensure(len(matching)<=1,'Unexpected duplicate public schema creation')
            restore_args=['exec','-i',name,'pg_restore','--exit-on-error','-U','postgres','-d','hdvia']
            if matching:
                toc_lines[matching[0]]=';'+toc_lines[matching[0]]
                docker(['exec','-i',name,'sh','-c','cat > /tmp/hdvia-restore.list'],data=('\n'.join(toc_lines)+'\n').encode())
                restore_args+=['--use-list=/tmp/hdvia-restore.list']
            docker(restore_args,data=backup.read_bytes())
            print('PASS: retained empty public schema with source-equivalent PostgreSQL bootstrap ACL',flush=True)
            stage='row and catalog verification'
            observed={}
            for k,q in queries.items():
                observed[k]=json.loads(docker(['exec',name,'psql','-X','-At','-v','ON_ERROR_STOP=1','-U','postgres','-d','hdvia','-c',json_sql(q)]).stdout)
                if k not in ('acl_raw','acl_form'):
                    ensure(observed[k]==expected[k],'Restored comparison differs: '+k)
            # NULL relacl denotes built-in defaults, not empty privileges.
            # pg_dump may omit an explicit ACL exactly equal to acldefault().
            # Require full normalized grantor/grantee/privilege/grant-option equality
            # above, plus prove every raw difference is implicit-vs-explicit defaults.
            def forms(rows):
                return {(r['nspname'],r['relname']):r for r in rows}
            before,after=forms(expected['acl_form']),forms(observed['acl_form'])
            ensure(before.keys()==after.keys(),'ACL form object mismatch')
            equivalent=set()
            for key in before:
                a,b=before[key],after[key]
                if a!=b:
                    ensure(a['default_equivalent'] and b['default_equivalent'] and a['implicit_default']!=b['implicit_default'],'Non-default ACL representation changed')
                    equivalent.add(key)
            def rawset(rows):
                return {json.dumps(r,sort_keys=True) for r in rows}
            diff=rawset(expected['acl_raw'])^rawset(observed['acl_raw'])
            keys={(json.loads(r)['nspname'],json.loads(r)['relname']) for r in diff}
            ensure(keys==equivalent,'Unexpected raw ACL change')
            print(json.dumps({'acl_normalized':'PASS','raw_default_representation_only':'PASS','equivalent_objects':sorted('.'.join(k) for k in equivalent),'raw_acl_delta_entries':len(diff),'schema_routine_column_acl':'PASS'},sort_keys=True),flush=True)
            with connect(dsn) as c:
                recent,_=check_final(c)
                ensure(recent==counts and all(json.loads(c.execute(json_sql(q)).fetchone()[0])==expected[k] for k,q in queries.items()),'Source changed during backup')
            print(json.dumps({'candidate':CANDIDATE,'backup_restore':'PASS_EPHEMERAL','retained_backup':'NOT_CREATED','tables':len(counts),'catalog_and_acl_groups':9,'effective_acl':'PASS','raw_acl_default_equivalence':'PASS','row_content':'PASS','source_unchanged':'PASS','schema_sha256':hashlib.sha256(schema.read_bytes()).hexdigest(),'backup_sha256':hashlib.sha256(backup.read_bytes()).hexdigest(),'image':image},sort_keys=True),flush=True)
    except Hold: raise
    except BaseException as e: raise Hold(stage+': '+type(e).__name__) from None
    finally:
        if started: docker(['rm','-f','-v',name],check=False)

if __name__=='__main__':
    try: main()
    except Hold as e: print('HOLD:',e,file=sys.stderr); raise SystemExit(1) from None
