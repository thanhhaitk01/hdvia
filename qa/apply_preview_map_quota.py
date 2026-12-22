"""Owner-reviewed execution candidate for the exact Neon Preview quota migration.

No production targets, no secrets in logs, no retries on ambiguous commit.
Run from a trusted direct-network runner with the existing migrator DSN injected
as HDVIA_PREVIEW_MIGRATOR_DATABASE_URL. Preflight is read-only by default.
Review branch/compute identity and restore window independently immediately
before --apply; this program is not a workflow or automatic migration.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
from urllib.parse import urlsplit, parse_qsl, unquote

HOST="ep-shy-rain-bive1taj.c-5.ap-southeast-1.aws.neon.tech"
DATABASE="hdvia_preview"
USER="hdvia_migrator"
SQL_SHA="ad9ec6cb45e69f65fc598a34cb6d07e870a216f0527517ea99d0e44834beef77"
SQL_PATH=Path(__file__).resolve().parent/"map_quota_preview_candidate.sql"
DSN_NAME="HDVIA_PREVIEW_MIGRATOR_DATABASE_URL"
# Ubuntu runner OS trust store; libpq binary default CA lookup can differ.
TRUSTED_CA_FILE="/etc/ssl/certs/ca-certificates.crt"
ACL_SQL=r"""SELECT
 (SELECT md5(coalesce(string_agg(concat_ws('|',nspname,nspowner::text,coalesce(nspacl::text,'')), E'\n' ORDER BY nspname),'')) FROM pg_namespace WHERE nspname NOT LIKE 'pg_%' AND nspname NOT IN ('information_schema','map_quota')) AS namespace_acl_digest,
 (SELECT md5(coalesce(string_agg(concat_ws('|',n.nspname,c.relname,c.relkind,c.relowner::text,coalesce(c.relacl::text,'')),E'\n' ORDER BY n.nspname,c.relname),'')) FROM pg_class c JOIN pg_namespace n ON c.relnamespace=n.oid WHERE n.nspname NOT LIKE 'pg_%' AND n.nspname NOT IN ('information_schema','map_quota')) AS existing_rel_acl_digest,
 (SELECT md5(coalesce(datacl::text,'')) FROM pg_database WHERE datname=current_database()) AS db_acl_digest,
 (SELECT count(*) FROM pg_class c JOIN pg_namespace n ON c.relnamespace=n.oid WHERE n.nspname NOT LIKE 'pg_%' AND n.nspname NOT IN ('information_schema','map_quota') AND c.relkind IN ('r','p')) AS existing_table_count"""


class Hold(Exception):
    pass


def require(ok,message):
    if not ok:
        raise Hold(message)


def target_params(uri):
    # Explicit fields only: cannot let a DSN override host, role, TLS or options.
    try:
        p=urlsplit(uri)
        q=parse_qsl(p.query,keep_blank_values=True,strict_parsing=True)
        keys=[k for k,v in q]
        require(p.scheme in ("postgresql","postgres") and p.hostname==HOST and p.port in (None,5432)
                and unquote(p.path)=="/"+DATABASE and unquote(p.username or "")==USER
                and bool(p.password) and not p.fragment, "Wrong direct DSN target or missing credential")
        require(len(keys)==len(set(keys)) and set(keys)<={"sslmode","channel_binding"},
                "Unexpected connection options")
        options=dict(q)
        require(options.get("sslmode","require") in ("require","verify-full")
                and options.get("channel_binding","require") in ("prefer","require"),
                "Unsafe TLS or channel binding option")
        password=unquote(p.password)
        require(bool(password) and "\0" not in password,"Missing credential")
    except (ValueError,TypeError,AttributeError):
        raise Hold("Invalid direct connection URI") from None
    return dict(host=HOST,port=5432,dbname=DATABASE,user=USER,password=password,
                sslmode="verify-full",sslrootcert=TRUSTED_CA_FILE,channel_binding="require",
                gssencmode="disable",connect_timeout=8,application_name="HDVIA-preview-quota-reviewed")


def verified_body(raw):
    require(hashlib.sha256(raw).hexdigest()==SQL_SHA, "Migration digest changed")
    lines=raw.decode("utf-8").splitlines()
    require(lines.count("BEGIN;")==1 and lines[-1]=="COMMIT;","Unexpected transaction framing")
    # The psycopg context owns BEGIN/COMMIT; postconditions are checked before commit.
    return "\n".join(lines[lines.index("BEGIN;")+1:-1])


def preflight(db):
    data=db.execute("""SELECT current_database(),current_user,session_user,pg_is_in_recovery(),
       current_setting('transaction_read_only'),to_regnamespace('map_quota') IS NULL,
       NOT EXISTS(SELECT 1 FROM pg_roles WHERE rolname='hdvia_preview_map_quota_owner'),
       EXISTS(SELECT 1 FROM pg_roles WHERE rolname='hdvia_runtime' AND rolcanlogin AND NOT
          (rolsuper OR rolcreatedb OR rolcreaterole OR rolinherit OR rolbypassrls)),
       has_database_privilege('hdvia_runtime',current_database(),'CONNECT'),
       (SELECT rolcreaterole FROM pg_roles WHERE rolname=current_user),
       pg_current_wal_lsn()::text,clock_timestamp()::text""").fetchone()
    require(data[:10]==(DATABASE,USER,USER,False,"off",True,True,True,True,True),
            "Live target is not fresh or role/permissions mismatch")
    return {"wal_lsn":data[10],"utc_checkpoint":data[11],"existing_acl":list(db.execute(ACL_SQL).fetchone())}


def verify_objects(db,before):
    # The migrator has SET membership, not inherited schema privileges.
    # Use the NOLOGIN owner for catalog checks requiring regclass/regprocedure
    # resolution; do not grant the migrator any runtime/schema privileges.
    db.execute("SET LOCAL ROLE hdvia_preview_map_quota_owner")
    result=db.execute("""SELECT
       (SELECT NOT rolcanlogin AND NOT rolsuper AND NOT rolcreatedb AND NOT rolcreaterole
          AND NOT rolinherit AND NOT rolbypassrls FROM pg_roles WHERE rolname='hdvia_preview_map_quota_owner'),
       (SELECT pg_get_userbyid(nspowner)='hdvia_preview_map_quota_owner' FROM pg_namespace WHERE nspname='map_quota'),
       (SELECT prosecdef AND proconfig=ARRAY['search_path=pg_catalog'] AND pg_get_userbyid(proowner)='hdvia_preview_map_quota_owner'
          FROM pg_proc WHERE oid='map_quota.reserve_tile(integer)'::regprocedure),
       has_schema_privilege('hdvia_runtime','map_quota','USAGE'),
       has_function_privilege('hdvia_runtime','map_quota.reserve_tile(integer)','EXECUTE'),
       NOT has_schema_privilege('hdvia_runtime','map_quota','CREATE'),
       NOT has_table_privilege('hdvia_runtime','map_quota.budget','SELECT,INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER'),
       NOT pg_has_role('hdvia_runtime','hdvia_preview_map_quota_owner','SET'),
       NOT EXISTS(SELECT 1 FROM pg_proc p CROSS JOIN LATERAL aclexplode(coalesce(p.proacl,acldefault('f',p.proowner))) a
          WHERE p.oid='map_quota.reserve_tile(integer)'::regprocedure AND a.grantee=0),
       NOT EXISTS(SELECT 1 FROM pg_namespace n CROSS JOIN LATERAL aclexplode(coalesce(n.nspacl,acldefault('n',n.nspowner))) a
          WHERE n.nspname='map_quota' AND a.grantee=0),
       NOT EXISTS(SELECT 1 FROM pg_class c CROSS JOIN LATERAL aclexplode(coalesce(c.relacl,acldefault('r',c.relowner))) a
          WHERE c.oid='map_quota.budget'::regclass AND a.grantee=0)""").fetchone()
    require(result==(True,)*11,"Quota owner, SECURITY DEFINER or ACL postcondition failed")
    row=db.execute("SELECT (SELECT count(*) FROM map_quota.budget),map_quota.reserve_tile(1),map_quota.reserve_tile(786433)").fetchone()
    require(row==(0,False,False),"Quota must remain empty and closed")
    db.execute("RESET ROLE")
    require(list(db.execute(ACL_SQL).fetchone())==before["existing_acl"],"Existing ACL changed")
    return {"acl_checks":11,"empty_budget":True,"reserve_denied":True,"existing_acl_unchanged":True}


def operational_category(exc):
    """Return only an allowlisted category; never emit connection/error text."""
    state=getattr(exc,"sqlstate",None)
    mapped={"28P01":"AUTH_PASSWORD","28000":"AUTH_ACCESS","3D000":"DB_MISSING",
            "42501":"SQL_PERMISSION","53300":"SERVER_CAPACITY","57P03":"SERVER_UNAVAILABLE"}
    if state in mapped:
        return mapped[state]
    msg=str(exc).lower()
    checks=(
        ("AUTH_CHANNEL_BINDING",("channel binding","channel-binding")),
        ("AUTH_PASSWORD",("password authentication failed","authentication failed","sasl authentication failed","scram authentication failed")),
        ("AUTH_CREDENTIAL_REQUIRED",("no password supplied","password is required")),
        ("AUTH_ROLE",("role","does not exist")),
        ("AUTH_ACCESS",("no pg_hba.conf entry","not allowed to connect","access denied","not permitted")),
        ("TLS_CA_OR_CERT",("certificate verify failed","root certificate","certificate verification","certificate has expired","certificate does not match","certificate validation")),
        ("TLS_PROTOCOL",("ssl error","ssl handshake","tls handshake","server does not support ssl","ssl syscall")),
        ("DNS",("could not translate host name","name or service not known","temporary failure in name resolution","could not resolve")),
        ("TCP_REFUSED",("connection refused",)),
        ("TCP_TIMEOUT",("timeout expired","connection timed out","timeout","timed out")),
        ("NETWORK",("network is unreachable","no route to host","host is unreachable")),
        ("SERVER_TERMINATED",("server closed the connection","connection reset","terminating connection")),
        ("SERVER_CAPACITY",("too many connections","remaining connection slots")),
        ("SERVER_UNAVAILABLE",("database system is starting up","compute is not available","endpoint is disabled")),
    )
    for category,phrases in checks:
        if category=="AUTH_ROLE":
            if all(p in msg for p in phrases):
                return category
        elif any(p in msg for p in phrases):
            return category
    return "UNCLASSIFIED"


def trusted_ca_file():
    path=Path(TRUSTED_CA_FILE)
    require(path.is_file() and path.stat().st_size>0,"Ubuntu CA bundle unavailable")
    st=path.stat()
    require(st.st_uid==0 and not (st.st_mode & 0o022),"Ubuntu CA bundle is not root-owned and read-only to other users")
    return str(path)


def run(apply):
    import psycopg
    require(not any(k.startswith("PG") for k in os.environ),
            "Remove implicit libpq PG environment settings before running")
    require(psycopg.pq.version()>=170000,"libpq too old for system CA validation")
    raw=SQL_PATH.read_bytes()
    body=verified_body(raw)
    params=target_params(os.environ.get(DSN_NAME,""))
    require(params["sslrootcert"]==trusted_ca_file(),"Trusted CA bundle mismatch")
    if apply:
        require(os.environ.get("HDVIA_PREVIEW_MIGRATION_APPROVED")=="1"
                and os.environ.get("HDVIA_AUTOMATION_STOP")=="1"
                and os.environ.get("HDVIA_BASEMAP_STOP")=="1",
                "Explicit reviewed approval and both STOP flags required")
    phase="connect"
    try:
        with psycopg.connect(**params) as db:
            phase="preflight"
            # Successful verify-full connection with gssencmode=disable proves
            # client TLS to the exact direct host; Neon may terminate TLS upstream.
            require(db.info.host==HOST and db.info.dbname==DATABASE and db.info.user==USER,
                    "Connected endpoint identity mismatch")
            cfg=db.info.get_parameters()
            require(cfg.get("sslmode")=="verify-full" and cfg.get("gssencmode")=="disable"
                    and cfg.get("sslrootcert")==TRUSTED_CA_FILE and cfg.get("channel_binding")=="require",
                    "TLS verification settings not effective")
            before=preflight(db)
            receipt={"target":"preview-d28e05d2/hdvia_preview","direct_tls":"verify-full",
                "migration_sha256":SQL_SHA,"checkpoint":before}
            if not apply:
                db.rollback()
                receipt["status"]="READ_ONLY_PREFLIGHT"
            else:
                phase="migration"
                db.execute(body,prepare=False)
                receipt.update(verify_objects(db,before))
                phase="commit"
                # Context commits only after all invariants have passed.
                receipt["status"]="COMMITTED_PREVIEW_QUOTA_STOPPED"
        print(json.dumps(receipt,sort_keys=True))
    except Hold:
        raise
    except Exception as exc:
        # Do not print DB exceptions; they can contain connection details.
        if phase=="commit":
            raise Hold("Commit result uncertain; inspect catalog read-only, DO NOT retry") from None
        category=operational_category(exc)
        raise Hold("Direct connection or transaction failed; phase="+phase+" category="+category+
                   "; inspect catalog read-only before retry") from None


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--apply",action="store_true",help="Apply only with independently reviewed approval")
    args=parser.parse_args()
    try:
        run(args.apply)
    except Hold as exc:
        raise SystemExit("HOLD: "+str(exc)) from None
    except Exception as exc:
        raise SystemExit("HOLD: "+type(exc).__name__) from None
