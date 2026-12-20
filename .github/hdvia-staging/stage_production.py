"""Stage a protected Vercel Production build without assigning domains."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
from urllib.parse import quote, urlencode

from psycopg.conninfo import conninfo_to_dict

from bootstrap import CLI
from deploy_preview import (
    Hold, PROJECT, PROJECT_NAME, TEAM, read_vercel_config, require, targets,
    vercel_api, verify_anonymous_protection, verify_project_identity,
)


SHA = "19c7ca14334bcb4330a9c94145f0b4750753ede4"
STOP = {"HDVIA_AUTOMATION_STOP": "1", "HDVIA_PRODUCTION_LEDGER_READ": "0",
        "HDVIA_NATIVE_CRON_ENABLED": "0"}
RUNTIME = "HDVIA_RUNTIME_DATABASE_URL"


def runtime_url(source):
    raw = os.environ.pop("HDVIA_RELEASE_RUNTIME_DATABASE_URL", "")
    require(bool(raw), "Missing protected secret HDVIA_RELEASE_RUNTIME_DATABASE_URL")
    parts = conninfo_to_dict(raw)
    host = parts.get("host", "")
    require(host.replace("-pooler.", ".") == "ep-old-art-bis8vjzu.c-5.ap-southeast-1.aws.neon.tech"
            and parts.get("dbname") == "hdvia" and parts.get("user") == "hdvia_runtime"
            and parts.get("port", "5432") == "5432" and bool(parts.get("password")),
            "The secret does not identify the approved Neon Production runtime")
    password = quote(parts["password"], safe="")
    options = urlencode({"sslmode": "verify-full", "sslrootcert": "system", "channel_binding": "require"})
    url = f"postgresql://hdvia_runtime:{password}@{host}:5432/hdvia?{options}"
    sys.path.insert(0, str(source))
    from persistent_db import PersistentConnection
    from runtime_db_contract import verify_runtime

    connection = PersistentConnection(url, backend="postgres")
    try:
        require(connection.raw.pgconn.ssl_in_use, "Neon runtime TLS is inactive")
        verify_runtime(connection)
        launch = connection.raw.execute(
            "SELECT setting_value FROM public.championship_settings WHERE setting_key='launch_at'"
        ).fetchone()
        require(launch == ("2030-01-01T20:00:00+07:00",), "The approved competition lock differs")
    finally:
        connection.close()
    return url


def inspect_project(token):
    project = vercel_api(token, "GET", f"/v9/projects/{PROJECT}")
    verify_project_identity(project)
    domains = vercel_api(token, "GET", f"/v9/projects/{PROJECT}/domains")["domains"]
    owned = sorted(d["name"] for d in domains)
    require(not any(d == "hdvia.vn" or d.endswith(".hdvia.vn") for d in owned),
            "The staging project owns an official domain")
    previous_production = ((project.get("targets") or {}).get("production") or {}).get("id")
    envs = vercel_api(token, "GET", f"/v10/projects/{PROJECT}/env", query={"decrypt": "false"})["envs"]
    return owned, previous_production, envs


def configure_production(token, envs, url):
    def entries(key, scope):
        return [item for item in envs if item.get("key") == key and scope in targets(item)]

    require(not entries("HDVIA_PREVIEW_DATABASE_URL", "production")
            and all(targets(e) == ["preview"] for e in entries("HDVIA_PREVIEW_DATABASE_URL", "preview")),
            "Preview database configuration crosses scope")
    require(not any(e.get("key") == RUNTIME for e in envs),
            "Runtime DSN already exists. Review its provenance before replacing it.")
    planned = [(RUNTIME, url, "sensitive")]
    for key, value in STOP.items():
        rows = entries(key, "production")
        require(len(rows) <= 1, f"Duplicate Production Config for {key}")
        if rows:
            require(read_vercel_config(token, rows[0]) == value, f"Production Config differs for {key}")
        else:
            planned.append((key, value, "plain"))
    session = entries("HDVIA_SECRET_KEY", "production")
    require(len(session) <= 1 and all(targets(e) == ["production"] and
                                     e.get("type") in ("encrypted", "sensitive") for e in session),
            "Production session secret crosses scope")
    if not session:
        import secrets
        planned.append(("HDVIA_SECRET_KEY", secrets.token_urlsafe(48), "sensitive"))
    for key, value, kind in planned:
        vercel_api(token, "POST", f"/v10/projects/{PROJECT}/env",
                   payload={"key": key, "value": value, "type": kind, "target": ["production"]})


def verify_effective_config(token):
    _, _, envs = inspect_project(token)
    for key in (*STOP, RUNTIME, "HDVIA_SECRET_KEY"):
        rows = [item for item in envs if item.get("key") == key and "production" in targets(item)]
        require(len(rows) == 1, f"Production variable scope differs for {key}")
        if key in STOP:
            require(read_vercel_config(token, rows[0]) == STOP[key], f"Production Config differs for {key}")
        else:
            require(targets(rows[0]) == ["production"] and rows[0].get("type") in ("encrypted", "sensitive"),
                    f"Production secret is missing or crosses scope for {key}")


def prepare_cli(source, token, folder, env):
    tool = folder / "tool"
    result = subprocess.run(["npm", "install", "--prefix", str(tool), "--ignore-scripts",
                             "--no-audit", "--no-fund", CLI], cwd=folder, env=env,
                            capture_output=True, timeout=240)
    require(result.returncode == 0, "Pinned Vercel CLI installation did not succeed")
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


def deploy(cli, source, env):
    result = subprocess.run(
        [*cli, "deploy", "--prod", "--skip-domain", "--yes", "--scope", "thanhhaitk01",
         "--meta", f"hdviaReleaseSha={SHA}", "--meta", f"hdviaReleaseRun={os.environ['GITHUB_RUN_ID']}"],
        cwd=source, env=env, capture_output=True, text=True, timeout=840,
    )
    require(result.returncode == 0, "Vercel did not confirm staged deployment. Inspect history before retrying.")
    urls = {line.strip() for line in result.stdout.splitlines()
            if re.fullmatch(r"https://[a-z0-9-]+\.vercel\.app", line.strip())}
    require(len(urls) == 1, "Vercel did not return one verifiable deployment URL")
    return urls.pop()


def smoke(cli, source, env, url):
    checks = {}
    for path, expected in (("/health", {"status": "ok", "service": "HDVIA"}),
                           ("/api/v1/auth/persistence", {"ok": True, "persistent": True, "backend": "postgres"})):
        # Use the existing deployment identity, with no protection changes.
        try:
            result = subprocess.run(
                [*cli, "curl", path, "--deployment", url, "--", "--silent", "--fail", "--max-time", "15"],
                cwd=source, env=env, capture_output=True, text=True, timeout=30,
            )
            payload = json.loads(result.stdout) if not result.returncode else {}
            checks[path] = "PASS" if all(payload.get(k) == v for k, v in expected.items()) else "HOLD"
        except (ValueError, subprocess.TimeoutExpired):
            checks[path] = "HOLD"
    return checks


def main():
    source = Path(sys.argv[1]).resolve(strict=True)
    actual = subprocess.check_output(["git", "-C", str(source), "rev-parse", "HEAD"], text=True).strip()
    require(actual == SHA and not subprocess.check_output(
        ["git", "-C", str(source), "status", "--porcelain"], text=True
    ).strip(), "The application candidate differs from the approved SHA")
    require(os.environ.get("HDVIA_REPOSITORY_STOP") == "1", "Repository STOP gate differs")
    config = json.loads((source / "vercel.json").read_text())
    require(config.get("git", {}).get("deploymentEnabled") is False and not config.get("crons"),
            "Candidate Git deployment or cron is enabled")
    token = os.environ.pop("VERCEL_STAGING_DEPLOY_TOKEN", "")
    require(bool(token), "Missing the previously approved Vercel deployment token")
    domains, current, envs = inspect_project(token)
    url = runtime_url(source)
    with TemporaryDirectory(prefix="hdvia-vercel-stage-", dir=os.environ.get("RUNNER_TEMP")) as name:
        root = Path(name)
        env = {key: os.environ[key] for key in ("PATH", "LANG", "LC_ALL") if key in os.environ}
        env.update(HOME=name, CI="1", NO_COLOR="1", VERCEL_TELEMETRY_DISABLED="1")
        cli = prepare_cli(source, token, root, env)
        # Mutate only this reviewed staging project after the authenticated DB probe.
        require(inspect_project(token) == (domains, current, envs),
                "Staging configuration changed during preflight")
        configure_production(token, envs, url)
        verify_effective_config(token)
        deployment_url = deploy(cli, source, env)
        host = deployment_url.removeprefix("https://")
        deployment = vercel_api(token, "GET", f"/v13/deployments/{host}")
        identifier = deployment.get("id", "")
        require(bool(re.fullmatch(r"dpl_[A-Za-z0-9]+", identifier)), "Invalid deployment ID")
        meta = deployment.get("meta") or {}
        require(deployment.get("projectId") == PROJECT and deployment.get("target") == "production"
                and deployment.get("readyState") == "READY" and meta.get("hdviaReleaseSha") == SHA
                and meta.get("hdviaReleaseRun") == os.environ["GITHUB_RUN_ID"],
                "Could not prove the exact staged Production deployment")
        aliases = vercel_api(token, "GET", f"/v2/deployments/{identifier}/aliases")["aliases"]
        new_domains, active, _ = inspect_project(token)
        require(not aliases and new_domains == domains and active == current,
                "Deployment aliases or the active Production target changed")
        _, anonymous = verify_anonymous_protection(host)
        receipt = {
            "project_id": PROJECT, "deployment_id": identifier, "sha": SHA, "url": deployment_url,
            "target": "production", "staged": True, "aliases": 0, "production_target_unchanged": True,
            "anonymous_http_status": anonymous, "runtime_login_tls": "verify-full",
            "online_smoke": smoke(cli, source, env, deployment_url),
        }
    output = Path(os.environ["RUNNER_TEMP"]) / "hdvia-vercel-stage-receipt.json"
    output.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    print("HDVIA_VERCEL_STAGE " + json.dumps(receipt, sort_keys=True))


if __name__ == "__main__":
    try:
        main()
    except Hold as error:
        raise SystemExit(f"HOLD: {error}") from None
    except Exception as error:
        raise SystemExit(f"HOLD: staged deployment verification failed ({type(error).__name__})") from None
