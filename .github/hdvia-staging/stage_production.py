"""Stage and verify the approved Production build without assigning domains."""
import json
import os
from pathlib import Path
import re
import secrets
import shlex
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
from urllib.parse import quote, urlencode
from urllib.error import HTTPError, URLError
from urllib.request import Request, build_opener

from psycopg import OperationalError
from psycopg.conninfo import conninfo_to_dict, make_conninfo

from bootstrap import CLI
from deploy_preview import (
    Hold, NoRedirect, PROJECT, PROJECT_NAME, TEAM, admit_request, git, read_vercel_config,
    require, targets, vercel_api, verify_anonymous_protection, verify_project_identity,
)


SHA = "19c7ca14334bcb4330a9c94145f0b4750753ede4"
TREE = "59dc67c84bfcc1891ee520ec282da59eb7097043"
REQUEST = "Request protected HDVIA Production stage 19c7ca14"
VERIFY_REQUEST = "Verify existing protected HDVIA Production stage 19c7ca14"
RECOVERY_RUN = "50587615829"
RECOVERY_DEPLOYMENT = "dpl_9T12asUxKLqph3HEx8WpXgr2E44K"
RECOVERY_URL = "https://hdvia-1-0-staging-cj7k4g4v0-thanhhaitk01.vercel.app"
HOST = "ep-old-art-bis8vjzu.c-5.ap-southeast-1.aws.neon.tech"
CA_BUNDLE = "/etc/ssl/certs/ca-certificates.crt"
STOP = {"HDVIA_AUTOMATION_STOP": "1", "HDVIA_PRODUCTION_LEDGER_READ": "0",
        "HDVIA_NATIVE_CRON_ENABLED": "0"}
RUNTIME = "HDVIA_RUNTIME_DATABASE_URL"
SESSION = "HDVIA_SECRET_KEY"
URI_PREFIXES = ("postgresql://", "postgres://")
LIVE_STATES = {"READY", "QUEUED", "INITIALIZING", "BUILDING"}
TERMINAL_STATES = {"ERROR", "CANCELED"}
ID_PATTERN = r"[A-Za-z0-9_-]+"


def parse_runtime_secret(raw, receipt):
    value = raw.strip().removeprefix("\ufeff").strip()
    require(bool(value), "Missing HDVIA_RELEASE_RUNTIME_DATABASE_URL")
    receipt["runtime_input_format"] = "uri" if value.startswith(URI_PREFIXES) else "libpq_or_wrapper"
    if not value.startswith(URI_PREFIXES):
        words = shlex.split(value)
        if words[:2] in (["psql", "-d"], ["psql", "--dbname"]):
            words = words[2:]
        elif words[:1] in (["psql"], ["export"]):
            words = words[1:]
        if len(words) == 1:
            key, sep, rhs = words[0].partition("=")
            if sep and key in {"DATABASE_URL", RUNTIME, "HDVIA_RELEASE_RUNTIME_DATABASE_URL", "--dbname"}:
                words = [rhs]
            if words[0].startswith(URI_PREFIXES):
                value = words[0]
                receipt["runtime_input_format"] = "wrapped_uri"
    parts = conninfo_to_dict(value)
    approved_hosts = {HOST, HOST.replace(".", "-pooler.", 1)}
    require(parts.get("host") in approved_hosts and parts.get("dbname") == "hdvia"
            and parts.get("user") == "hdvia_runtime" and parts.get("port", "5432") == "5432"
            and bool(parts.get("password")), "Secret does not identify the approved Neon Production runtime")
    return parts


def safe_login_error(error):
    message = str(error).lower()
    reasons = {
        "neon_tls_certificate": ("certificate verify failed", "root certificate", "certificate store", "certificate file", "does not match host"),
        "neon_password_rejected": ("password authentication failed", "password is required", "no password supplied"),
        "neon_channel_binding": ("channel binding", "channel_binding"),
        "neon_dns": ("could not translate host name", "name or service not known"),
        "neon_tcp_timeout": ("timeout expired", "connection timed out"),
        "neon_tcp_refused": ("connection refused",),
        "neon_network_unreachable": ("network is unreachable", "no route to host"),
        "neon_connection_closed": ("server closed the connection unexpectedly",),
    }
    for reason, patterns in reasons.items():
        if any(pattern in message for pattern in patterns):
            return reason
    return "neon_login_unclassified"


def runtime_url(source, receipt):
    receipt["phase"] = "runtime_secret_parse"
    parts = parse_runtime_secret(os.environ.pop("HDVIA_RELEASE_RUNTIME_DATABASE_URL", ""), receipt)
    password = quote(parts["password"], safe="")
    # psycopg's bundled OpenSSL may otherwise look for the build machine's trust store.
    tls = {"sslmode": "verify-full", "sslrootcert": CA_BUNDLE, "channel_binding": "require"}
    options = urlencode(tls)
    url = f"postgresql://hdvia_runtime:{password}@{HOST}:5432/hdvia?{options}"

    sys.path.insert(0, str(source))
    from persistent_db import PersistentConnection
    from runtime_db_contract import RuntimeDatabaseHold, verify_runtime

    receipt["phase"] = "neon_tls_login"
    require(Path(CA_BUNDLE).is_file(), "GitHub runner trust bundle is unavailable")
    runner_conninfo = make_conninfo(host=HOST, port=5432, dbname="hdvia", user="hdvia_runtime",
                                   password=parts["password"], **tls)
    for attempt in range(1, 4):
        receipt["neon_login_attempts"] = attempt
        try:
            connection = PersistentConnection(runner_conninfo, backend="postgres")
            break
        except OperationalError as error:
            reason = safe_login_error(error)
            if attempt == 3 or reason not in {"neon_tcp_timeout", "neon_connection_closed"}:
                raise Hold(reason) from None
            time.sleep(attempt * 2)
    try:
        require(connection.raw.pgconn.ssl_in_use, "Neon runtime TLS is inactive")
        receipt["runtime_login_tls"] = "verify-full"
        receipt["runtime_ca_bundle"] = CA_BUNDLE
        receipt["phase"] = "neon_b2_contract"
        try:
            with connection.raw.transaction():
                connection.raw.execute("""SET TRANSACTION READ ONLY;
                    SET LOCAL lock_timeout = '3s'; SET LOCAL statement_timeout = '5s'""")
                verify_runtime(connection)
                launch = connection.raw.execute(
                    "SELECT setting_value FROM public.championship_settings WHERE setting_key='launch_at'"
                ).fetchone()
        except RuntimeDatabaseHold as error:
            code = error.code if re.fullmatch(r"HDVIA_DB_[A-Z_]+", error.code) else "B2 verification failed"
            raise Hold(code) from None
        require(launch == ("2030-01-01T20:00:00+07:00",), "Approved competition lock differs")
        receipt["neon_b2_verified"] = True
    finally:
        connection.close()
    return url


def inspect_project(token):
    project = vercel_api(token, "GET", f"/v9/projects/{PROJECT}")
    verify_project_identity(project)
    listing = vercel_api(token, "GET", f"/v9/projects/{PROJECT}/domains", query={"limit": 100})
    require(not (listing.get("pagination") or {}).get("next"), "Staging domain list is incomplete")
    owned = sorted(d["name"] for d in listing["domains"])
    require(not any(d == "hdvia.vn" or d.endswith(".hdvia.vn") for d in owned),
            "The staging project owns an official domain")
    previous_production = ((project.get("targets") or {}).get("production") or {}).get("id")
    envs = vercel_api(token, "GET", f"/v10/projects/{PROJECT}/env", query={"decrypt": "false"})["envs"]
    return owned, previous_production, envs


def production_config(token, envs):
    require(all(targets(e) == ["preview"] and not e.get("customEnvironmentIds")
                for e in envs if e.get("key") == "HDVIA_PREVIEW_DATABASE_URL"),
            "Preview database configuration crosses scope")
    require(all(targets(e) == ["production"] for e in envs if e.get("key") == RUNTIME),
            "Runtime database configuration crosses scope")
    config = {}
    for key in (*STOP, RUNTIME, SESSION):
        rows = [e for e in envs if e.get("key") == key and "production" in targets(e)]
        require(len(rows) <= 1, f"Duplicate Production variable for {key}")
        if not rows:
            continue
        row = rows[0]
        require(not row.get("gitBranch") and not row.get("customEnvironmentIds")
                and re.fullmatch(ID_PATTERN, row.get("id") or ""), f"Unexpected Production scope for {key}")
        if key in STOP:
            require(read_vercel_config(token, row) == STOP[key], f"Production Config differs for {key}")
        else:
            require(targets(row) == ["production"] and row.get("type") in ("encrypted", "sensitive"),
                    f"Production secret crosses scope for {key}")
        config[key] = row
    return config


def configure_production(token, config, url):
    # Existing secrets remain unreadable. On a new build, write the URL just
    # authenticated above to the single validated Production-only entry.
    for key, value in STOP.items():
        if key not in config:
            vercel_api(token, "POST", f"/v10/projects/{PROJECT}/env",
                       payload={"key": key, "value": value, "type": "plain", "target": ["production"]})
    if SESSION not in config:
        vercel_api(token, "POST", f"/v10/projects/{PROJECT}/env",
                   payload={"key": SESSION, "value": secrets.token_urlsafe(48),
                            "type": "sensitive", "target": ["production"]})
    if RUNTIME in config:
        identifier = config[RUNTIME]["id"]
        vercel_api(token, "PATCH", f"/v9/projects/{PROJECT}/env/{identifier}", payload={"value": url})
        return "updated_existing_production_secret"
    vercel_api(token, "POST", f"/v10/projects/{PROJECT}/env",
               payload={"key": RUNTIME, "value": url, "type": "sensitive", "target": ["production"]})
    return "created_production_secret"


def require_config(token):
    _, _, envs = inspect_project(token)
    config = production_config(token, envs)
    require(set(config) == {*STOP, RUNTIME, SESSION}, "Required Production configuration is missing")
    return config


def prepare_cli(source, token, folder, env):
    tool = folder / "tool"
    result = subprocess.run(["npm", "install", "--prefix", str(tool), "--ignore-scripts",
                             "--no-audit", "--no-fund", CLI], cwd=folder, env=env,
                            capture_output=True, timeout=240)
    require(result.returncode == 0, f"Pinned Vercel CLI installation failed (exit {result.returncode})")
    auth = folder / "cli-config"
    auth.mkdir(mode=0o700)
    tokenfile = auth / "auth.json"
    tokenfile.touch(mode=0o600)
    tokenfile.write_text(json.dumps({"token": token}))
    (auth / "config.json").write_text("{}")
    link = source / ".vercel"
    link.mkdir()
    (link / "project.json").write_text(json.dumps(
        {"projectId": PROJECT, "orgId": TEAM, "projectName": PROJECT_NAME}))
    return [str(tool / "node_modules" / ".bin" / "vercel"), "--global-config", str(auth)]


def find_deployment(token, run_id):
    query = {"projectId": PROJECT, "target": "production", "limit": 100}
    matching = []
    for _ in range(8):
        page = vercel_api(token, "GET", "/v7/deployments", query=query)
        for item in page["deployments"]:
            meta = item.get("meta") or {}
            if meta.get("hdviaReleaseSha") != SHA or meta.get("hdviaReleaseRun") != run_id:
                continue
            require(item.get("projectId") == PROJECT and item.get("target") == "production",
                    "An existing stage does not match its project scope")
            identifier = item.get("uid") or item.get("id") or ""
            require(re.fullmatch(r"dpl_[A-Za-z0-9]+", identifier) is not None, "Invalid existing deployment ID")
            state = item.get("readyState") or item.get("state")
            require(state in LIVE_STATES | TERMINAL_STATES, "Unknown state for an existing stage")
            if state in LIVE_STATES and not item.get("deletedAt"):
                matching.append(identifier)
        cursor = (page.get("pagination") or {}).get("next")
        if cursor is None:
            break
        require(isinstance(cursor, int) and cursor > 0 and
                ("until" not in query or cursor < query["until"]), "Deployment history cursor is invalid")
        query["until"] = cursor
    else:
        raise Hold("Deployment history is incomplete")
    require(len(set(matching)) <= 1, "Multiple live staged deployments exist for this run")
    return matching[0] if matching else None


def deploy(cli, source, env, token, run_id, attempt, receipt):
    identifier = find_deployment(token, run_id)
    if identifier:
        receipt["deployment_action"] = "reused"
        return identifier
    receipt["deployment_action"] = "requested"
    try:
        result = subprocess.run(
            [*cli, "deploy", "--prod", "--skip-domain", "--no-wait", "--yes", "--scope", "thanhhaitk01",
             "--meta", f"hdviaReleaseSha={SHA}", "--meta", f"hdviaReleaseRun={run_id}",
             "--meta", f"hdviaReleaseAttempt={attempt}"],
            cwd=source, env=env, capture_output=True, text=True, timeout=300,
        )
        receipt["vercel_cli_exit"] = result.returncode
    except subprocess.TimeoutExpired:
        receipt["vercel_cli_timeout"] = True
    # Even an ambiguous CLI reply can mean Vercel accepted the request. Resolve
    # the stable run metadata before allowing any later attempt to create again.
    for delay in (0, 3, 8):
        if delay:
            time.sleep(delay)
        identifier = find_deployment(token, run_id)
        if identifier:
            return identifier
    raise Hold("Vercel did not confirm a staged deployment; no second creation was attempted")


def wait_stage(token, identifier, run_id):
    for _ in range(60):
        deployment = vercel_api(token, "GET", f"/v13/deployments/{identifier}")
        meta = deployment.get("meta") or {}
        require(deployment.get("id") == identifier and deployment.get("projectId") == PROJECT
                and deployment.get("target") == "production" and meta.get("hdviaReleaseSha") == SHA
                and meta.get("hdviaReleaseRun") == run_id, "Could not prove exact staged Production identity")
        state = deployment.get("readyState")
        if state == "READY":
            return deployment
        require(state in LIVE_STATES, "Vercel deployment finished without reaching READY")
        time.sleep(10)
    raise Hold("Timed out while verifying staged deployment readiness")



def protected_probe(url, path, key):
    require(url == RECOVERY_URL and path in ("/health", "/api/v1/auth/persistence", "/dang-nhap"),
            "Unexpected protected smoke target")
    request = Request(url + path, headers={
        "x-vercel-protection-bypass": key,
        "Accept": "application/json" if path != "/dang-nhap" else "text/html",
        "Cache-Control": "no-cache",
    }, method="GET")
    try:
        with build_opener(NoRedirect()).open(request, timeout=25) as response:
            return response.status, response.read(262144), response.headers.get("Content-Type", "")
    except HTTPError as error:
        return error.code, error.read(8192), error.headers.get("Content-Type", "")
    except (TimeoutError, URLError, OSError):
        return 0, b"", ""


def smoke_report(url, key):
    result = {}
    for path in ("/health", "/api/v1/auth/persistence", "/dang-nhap"):
        status, raw, content_type = protected_probe(url, path, key)
        body = {}
        if "json" in content_type.lower():
            try:
                candidate = json.loads(raw)
                body = candidate if isinstance(candidate, dict) else {}
            except (ValueError, UnicodeError):
                pass
        if path == "/health":
            passed = status == 200 and body.get("status") == "ok" and body.get("service") == "HDVIA" and body.get("version") == "HDVIA 1.0"
        elif path == "/api/v1/auth/persistence":
            passed = status == 200 and body.get("ok") is True and body.get("persistent") is True and body.get("backend") == "postgres"
        else:
            passed = status == 200 and "html" in content_type.lower() and b"<form" in raw.lower()
        row = {"http_status": status, "result": "PASS" if passed else "HOLD"}
        code = body.get("code")
        if isinstance(code, str) and re.fullmatch(r"HDVIA_[A-Z0-9_]{1,80}", code):
            row["application_code"] = code
        if path == "/api/v1/auth/persistence" and body.get("backend") in ("postgres", "unavailable", "sqlite"):
            row["backend"] = body["backend"]
        result[path] = row
    return result


def verify_existing_online(token, url, receipt):
    require(url == RECOVERY_URL, "Recovery must use the exact staged deployment URL")
    endpoint = f"/v1/projects/{PROJECT}/protection-bypass"
    key = secrets.token_hex(16)
    receipt["automation_auth"] = "temporary_project_secret"
    receipt["automation_auth_cleanup"] = "not_confirmed"
    try:
        # The existing protected-environment token must have explicit Vercel permission.
        # Do not change SSO, aliases, DNS, existing bypasses, or environment variables.
        # The random key stays in memory and is never passed to logs, artifacts, or URLs.
        try:
            vercel_api(token, "PATCH", endpoint, payload={"generate": {
                "secret": key, "note": f"HDVIA one-time existing-stage smoke {os.environ['GITHUB_RUN_ID']}"
            }})
        except Hold as error:
            receipt["automation_auth_create_error"] = str(error)
            if re.search(r"returned HTTP (400|401|403|404|422)$", str(error)):
                receipt["automation_auth_cleanup"] = "creation_rejected"
            raise
        receipt["automation_auth_created"] = True
        receipt["online_smoke"] = smoke_report(url, key)
    finally:
        # Attempt revocation even when creation returned an ambiguous response.
        if receipt["automation_auth_cleanup"] != "creation_rejected":
            try:
                vercel_api(token, "PATCH", endpoint, payload={"revoke": {"secret": key, "regenerate": False}})
                status, _, _ = protected_probe(url, "/health", key)
                require(status in {301, 302, 303, 307, 308, 401, 403},
                        "Revoked automation credential did not prove denied access")
                verify_anonymous_protection(url.removeprefix("https://"))
                receipt["automation_auth_cleanup"] = "revoked_and_access_denied"
            except Hold:
                receipt["automation_auth_cleanup"] = "not_confirmed"
                raise Hold("Temporary automation credential cleanup is unconfirmed; inspect the staging project's uniquely named bypass") from None
    require(all(row["result"] == "PASS" for row in receipt.get("online_smoke", {}).values())
            and len(receipt.get("online_smoke", {})) == 3,
            "Existing deployment runtime smoke failed; do not promote")
    receipt["runtime_online_verified"] = True


def main(receipt):
    source = Path(sys.argv[1]).resolve(strict=True)
    event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text())
    recovery = (event.get("head_commit") or {}).get("message") == VERIFY_REQUEST
    admit_request(VERIFY_REQUEST if recovery else REQUEST)
    require(git(source, "rev-parse", "HEAD", "HEAD^{tree}").decode().splitlines() == [SHA, TREE]
            and not git(source, "status", "--porcelain"), "The application candidate differs from the approved SHA")
    config = json.loads((source / "vercel.json").read_text())
    require(config.get("git", {}).get("deploymentEnabled") is False and not config.get("crons"),
            "Candidate Git deployment or cron is enabled")
    run_id, attempt = os.environ["GITHUB_RUN_ID"], os.environ["GITHUB_RUN_ATTEMPT"]
    require(run_id.isdecimal() and attempt.isdecimal(), "Invalid workflow identity")
    receipt["run_attempt"] = int(attempt)

    token = os.environ.pop("VERCEL_STAGING_DEPLOY_TOKEN", "")
    require(bool(token), "Missing the previously approved Vercel deployment token")
    receipt["phase"] = "vercel_project"
    domains, current, envs = inspect_project(token)
    receipt["project_verified"] = True
    verified_url = None if recovery else runtime_url(source, receipt)
    if recovery:
        os.environ.pop("HDVIA_RELEASE_RUNTIME_DATABASE_URL", None)
        receipt["runtime_secret_action"] = "not_read_or_changed"
    receipt["phase"] = "vercel_config_read"
    production_config(token, envs)

    with TemporaryDirectory(prefix="hdvia-vercel-stage-", dir=os.environ["RUNNER_TEMP"]) as name:
        root = Path(name)
        env = {key: os.environ[key] for key in ("PATH", "LANG", "LC_ALL") if key in os.environ}
        env.update(HOME=name, CI="1", NO_COLOR="1", VERCEL_TELEMETRY_DISABLED="1")
        receipt["phase"] = "stage_lookup"
        identifier = RECOVERY_DEPLOYMENT if recovery else find_deployment(token, run_id)
        deployment_run = RECOVERY_RUN if recovery else run_id
        if identifier:
            receipt.update(deployment_id=identifier, deployment_action="reused")
            require_config(token)
        else:
            receipt["phase"] = "vercel_cli_prepare"
            cli = prepare_cli(source, token, root, env)
            receipt["phase"] = "vercel_config_write"
            recent_domains, recent_production, recent_envs = inspect_project(token)
            require((recent_domains, recent_production) == (domains, current),
                    "Staging routing changed during preflight")
            config = production_config(token, recent_envs)
            receipt["runtime_config_action"] = configure_production(token, config, verified_url)
            require_config(token)
            receipt["phase"] = "stage_create"
            identifier = deploy(cli, source, env, token, run_id, attempt, receipt)
            receipt["deployment_id"] = identifier
        receipt["production_config_verified"] = True
        receipt["phase"] = "stage_verify"
        deployment = wait_stage(token, identifier, deployment_run)
        aliases = vercel_api(token, "GET", f"/v2/deployments/{identifier}/aliases")["aliases"]
        new_domains, active, _ = inspect_project(token)
        require(not aliases and new_domains == domains and active == current and active != identifier,
                "Deployment aliases or the active Production target changed")
        url, anonymous = verify_anonymous_protection(deployment.get("url"))
        receipt.update(url=url, target="production", staged=True, aliases=0,
                       production_target_unchanged=True, anonymous_http_status=anonymous,
                       infrastructure_stage="PASS")
        receipt["phase"] = "online_smoke"
        if recovery:
            verify_existing_online(token, url, receipt)
            after_domains, after_active, _ = inspect_project(token)
            require(after_domains == domains and after_active == current,
                    "Production target or domains changed during recovery verification")
            receipt["phase"] = "complete"
        else:
            receipt["online_smoke"] = {path: {"result": "member_session_required"}
                                       for path in ("/health", "/api/v1/auth/persistence")}
            raise Hold("Staged deployment is READY; online smoke requires a separate existing-stage verification")


if __name__ == "__main__":
    receipt = {"sha": SHA, "project_id": PROJECT, "phase": "admission", "status": "HOLD"}
    try:
        main(receipt)
        receipt["status"] = "PASS"
    except Hold as error:
        receipt["hold"] = str(error)
    except Exception as error:
        receipt["error_type"] = type(error).__name__
        state = getattr(error, "sqlstate", None)
        if isinstance(state, str) and re.fullmatch(r"[A-Z0-9]{5}", state):
            receipt["sqlstate"] = state
    (Path(os.environ["RUNNER_TEMP"]) / "hdvia-vercel-stage-receipt.json").write_text(
        json.dumps(receipt, indent=2) + "\n", encoding="utf-8",
    )
    print("HDVIA_VERCEL_STAGE " + json.dumps(receipt, sort_keys=True))
    if receipt["status"] != "PASS":
        raise SystemExit(1)
