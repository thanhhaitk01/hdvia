"""Initialize an empty staging project with a protected static page only."""
import json
import os
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

from deploy_preview import (
    Hold, PROJECT, PROJECT_NAME, SHA, TEAM, admit_request, require,
    vercel_api, verify_anonymous_protection, verify_project_identity,
)

MARKER = f"Request HDVIA staging bootstrap {SHA}"
CLI = "vercel@69.5.1"


def publish(token, root, env, run_id):
    cli = root / "tool"
    install = subprocess.run(
        ["npm", "install", "--prefix", str(cli), "--ignore-scripts", "--no-audit", "--no-fund", CLI],
        cwd=root, env=env, capture_output=True, timeout=240,
    )
    require(install.returncode == 0, "Could not install pinned Vercel CLI")
    project = root / "static-bootstrap"
    output = project / ".vercel" / "output"
    static = output / "static"
    static.mkdir(parents=True)
    (static / "index.html").write_text(
        '<!doctype html><html lang="vi"><meta charset="utf-8">'
        '<title>Staging</title><p>Môi trường thử nghiệm.</p></html>\n',
        encoding="utf-8",
    )
    (output / "config.json").write_text('{"version":3}\n')
    (project / ".vercel" / "project.json").write_text(json.dumps(
        {"projectId": PROJECT, "orgId": TEAM, "projectName": PROJECT_NAME}))
    require(not existing_history(token), "The project acquired deployment history; retry as Preview")
    # Do not forward credentials via the shell, npm, deployment files, or CLI output.
    auth = root / "cli-config"
    auth.mkdir(mode=0o700)
    (auth / "auth.json").touch(mode=0o600)
    (auth / "auth.json").write_text(json.dumps({"token": token}))
    (auth / "config.json").write_text("{}")
    result = subprocess.run(
        [str(cli / "node_modules" / ".bin" / "vercel"), "--global-config", str(auth), "deploy",
         "--prebuilt", "--prod", "--skip-domain", "--yes", "--scope", "thanhhaitk01",
         "--meta", f"hdviaBootstrapRun={run_id}"],
        cwd=project, env=env, capture_output=True, text=True, timeout=420,
    )
    require(result.returncode == 0, "Bootstrap CLI did not confirm success; inspect project history before retrying")
    urls = [line.strip() for line in result.stdout.splitlines()
            if re.fullmatch(r"https://[a-z0-9-]+\.vercel\.app", line.strip())]
    require(len(set(urls)) == 1, "Bootstrap CLI did not return one verifiable deployment URL")
    return urlsplit(urls[0]).hostname


def existing_history(token):
    project = vercel_api(token, "GET", f"/v9/projects/{PROJECT}")
    verify_project_identity(project)
    rows = vercel_api(token, "GET", "/v7/deployments", query={"projectId": PROJECT, "limit": 1})["deployments"]
    require(all(row.get("projectId") == PROJECT for row in rows), "Unexpected project in deployment history")
    return [row for row in rows if (row.get("id") or row.get("uid")) and not row.get("deletedAt")]


def main():
    admit_request(MARKER)
    token = os.environ.get("VERCEL_STAGING_DEPLOY_TOKEN")
    require(bool(token), "Protected staging token is missing")
    if existing_history(token):
        print("BOOTSTRAP_SKIPPED_EXISTING_HISTORY: exact protected project is eligible for Preview.")
        return
    run_id = os.environ["GITHUB_RUN_ID"]
    require(run_id.isdecimal(), "Invalid GitHub run ID")
    env = {key: os.environ[key] for key in ("PATH", "LANG", "LC_ALL") if key in os.environ}
    with TemporaryDirectory(prefix="hdvia-static-") as temp:
        root = Path(temp)
        env.update(HOME=temp, CI="1", NO_COLOR="1", VERCEL_TELEMETRY_DISABLED="1")
        host = publish(token, root, env, run_id)
    deployment = vercel_api(token, "GET", f"/v13/deployments/{host}")
    require(deployment.get("projectId") == PROJECT and deployment.get("target") == "production"
            and deployment.get("readyState") == "READY"
            and (deployment.get("meta") or {}).get("hdviaBootstrapRun") == run_id,
            "Could not verify the exact protected static bootstrap")
    url, status = verify_anonymous_protection(host)
    deployment_id = deployment.get("id", "")
    require(re.fullmatch(r"dpl_[A-Za-z0-9]+", deployment_id), "Invalid bootstrap deployment ID")
    print(json.dumps({"bootstrap_only": True, "id": deployment_id, "url": url, "anonymous_status": status}))


if __name__ == "__main__":
    try:
        main()
    except Hold as error:
        raise SystemExit(f"HOLD: {error}") from None
    except (KeyError, ValueError, TypeError, OSError, subprocess.SubprocessError) as error:
        raise SystemExit(f"HOLD: bootstrap verification failed ({type(error).__name__})") from None
