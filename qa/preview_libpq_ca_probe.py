"""No password, no protected env, no SQL: verify libpq OS CA path reaches auth gate."""
import json
import os
import sys
import psycopg
from qa.apply_preview_map_quota import HOST,DATABASE,USER,TRUSTED_CA_FILE,trusted_ca_file,operational_category

def probe(root):
    if any(k.startswith("PG") for k in os.environ):
        raise SystemExit("unexpected libpq environment; refusing password-free probe")
    try:
        # Do not give a password and explicitly disable password-file lookup.
        # Even if a passwordless endpoint unexpectedly accepts the connection,
        # close immediately without issuing any query.
        with psycopg.connect(host=HOST,port=5432,dbname=DATABASE,user=USER,
                sslmode="verify-full",sslrootcert=root,channel_binding="require",
                gssencmode="disable",passfile="/dev/null",connect_timeout=8):
            return "UNEXPECTED_PASSWORDLESS_CONNECTION_CLOSED"
    except Exception as exc:
        return operational_category(exc)

if __name__=="__main__":
    assert os.environ.get("GITHUB_ACTIONS")=="true"
    assert os.environ.get("GITHUB_REF")=="refs/heads/qa/hdvia-d31d3196-private-vector-delivery"
    trusted_ca_file()
    system=probe("system")
    explicit=probe(TRUSTED_CA_FILE)
    print("LIBPQ_CA_DIAGNOSIS",json.dumps({"system_ca_lookup":system,"ubuntu_ca_bundle":explicit,
          "libpq_version":psycopg.pq.version(),"password_supplied":False,"sql_statements":0},sort_keys=True))
    if explicit not in ("AUTH_CREDENTIAL_REQUIRED","AUTH_PASSWORD"):
        sys.exit("HOLD: explicit CA bundle did not reach expected password authentication challenge")
