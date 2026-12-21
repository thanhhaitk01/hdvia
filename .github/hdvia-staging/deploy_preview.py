"""Deploy the one approved HDVIA tree after GitHub Environment review."""

from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import re
import ssl
import subprocess
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

SHA = "cf3d3cac9de86c519e32fd8c1823989c2bc7b3e4"
TREE = "63b3affa195e8b8bddc84bd5d0c4976517a13496"
REF = "refs/heads/infra/hdvia-staging-deploy-d28e05d2"
CANDIDATE_BRANCH = "codex/hdvia-1-0-operational-readiness"
PROJECT = "prj_7X9v10t5kbVXetyCjHA4t8oG7wNY"
PROJECT_NAME = "hdvia-1-0-staging"
TEAM = "team_dCxLQU9lC6k6FpfTOIVSi83B"
REQUEST_MESSAGE = f"Request HDVIA Preview {SHA}"
IDENTITY_FILE = "_hdvia_build_identity.py"
MAP_RELEASE_DIR = "data/maps/releases"


class Hold(Exception):
    """Only use fixed messages and validation results in this exception."""


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def require(condition, message):
    if not condition:
        raise Hold(message)


def git(source, *args):
    return subprocess.check_output(["git", "-C", str(source), *args])


def admit_request(message):
    require(os.environ.get("GITHUB_ACTIONS") == "true", "GitHub Actions is required")
    require(os.environ.get("GITHUB_RUN_ATTEMPT") == "1", "A deployment request cannot be rerun")
    require(os.environ.get("GITHUB_REPOSITORY") == "thanhhaitk01/hdvia", "Wrong repository")
    require(os.environ.get("GITHUB_EVENT_NAME") == "push" and os.environ.get("GITHUB_REF") == REF,
            "Wrong request event or infrastructure ref")
    event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text())
    request = event.get("head_commit") or {}
    require(request.get("message") == message and request.get("id") == os.environ.get("GITHUB_SHA"),
            "Explicit deployment request is missing")
    require(os.environ.get("HDVIA_REPOSITORY_STOP") == "1", "Repository STOP must be 1")


def admit(source):
    admit_request(REQUEST_MESSAGE)
    require(git(source, "rev-parse", "HEAD", "HEAD^{tree}").decode().splitlines() == [SHA, TREE],
            "Wrong source commit or tree")
    require(not git(source, "status", "--porcelain", "--untracked-files=all"), "The application checkout must be clean")
    config = json.loads((source / "vercel.json").read_text())
    require(config.get("git", {}).get("deploymentEnabled") is False and not config.get("crons"),
            "Candidate must keep Git deploys and cron disabled")


def vercel_api(token, method, path, *, payload=None, query=None, digest=None):
    query = urlencode({"teamId": TEAM, **(query or {})})
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
    if digest is not None:
        headers.update({"Content-Type": "application/octet-stream", "x-vercel-digest": digest})
    elif payload is not None:
        headers["Content-Type"] = "application/json"
        payload = json.dumps(payload).encode()
    request = Request(f"https://api.vercel.com{path}?{query}", data=payload,
                      headers=headers, method=method)
    upload = method == "POST" and path == "/v2/files"
    if upload:
        require(isinstance(payload, bytes) and hashlib.sha1(payload).hexdigest() == digest,
                "File content changed before upload")
    # Retry only read-only requests without data and byte-identical file uploads.
    # A deployment creation is never safe to replay after a transport error.
    read_only = method == "GET" and payload is None and digest is None
    attempts = 3 if upload or read_only else 1
    for attempt in range(1, attempts + 1):
        try:
            with build_opener(NoRedirect()).open(request, timeout=60 if upload else 45) as response:
                if upload:
                    require(response.status in (200, 201), "Unexpected file upload response")
                    return None
                raw = response.read(2_000_000)
            break
        except HTTPError as error:
            raise Hold(f"Vercel {method} {path} returned HTTP {error.code}") from None
        except OSError as error:
            cause = getattr(error, "reason", error)
            temporary = isinstance(cause, (TimeoutError, ConnectionResetError, ConnectionAbortedError, BrokenPipeError))
            if not temporary or isinstance(cause, ssl.SSLError) or attempt >= attempts:
                raise Hold(f"Vercel {method} {path} unconfirmed after {attempt} attempt(s): {type(cause).__name__}") from None
            action = "File upload" if upload else "Read-only check"
            print(f"{action} transient {type(cause).__name__}, retry {attempt}/2")
            time.sleep(2 ** attempt)
    return json.loads(raw)


def targets(variable):
    value = variable.get("target")
    return [value] if isinstance(value, str) else value or []


def verify_project_identity(project):
    require(project.get("id") == PROJECT and project.get("name") == PROJECT_NAME
            and project.get("accountId") == TEAM and not project.get("deletedAt"),
            "Token did not resolve the exact staging project and team")
    require((project.get("ssoProtection") or {}).get("deploymentType") == "all",
            "Vercel Authentication must protect all deployments")
    domains = [alias.get("domain", "") for alias in (project.get("alias") or [])]
    require(not any(host == "hdvia.vn" or host.endswith(".hdvia.vn") for host in domains),
            "The staging project must not own an HDVIA production domain")


def verify_project(project, variables, read_config=None):
    verify_project_identity(project)
    applicable = {}
    for variable in variables:
        if "preview" in targets(variable) and variable.get("gitBranch") in (None, CANDIDATE_BRANCH):
            applicable.setdefault(variable.get("key"), []).append(variable)

    require(not applicable.get("HDVIA_SELF_DELETE_ACCOUNT_IP"),
            "Account policy should be scoped to the single Preview deployment")
    for key in ("HDVIA_PREVIEW_DATABASE_URL", "HDVIA_SECRET_KEY"):
        entries = applicable.get(key, [])
        require(bool(entries) and all(targets(e) == ["preview"] and e.get("type") in ("encrypted", "sensitive")
                                      for e in entries), f"{key} must be a Preview-only secret")
    for key, value in (("HDVIA_AUTOMATION_STOP", "1"), ("HDVIA_PRODUCTION_LEDGER_READ", "0"),
                       ("HDVIA_NATIVE_CRON_ENABLED", "0"), ("HDVIA_BASEMAP_STOP", "1")):
        entries = applicable.get(key, [])
        if key in {"HDVIA_AUTOMATION_STOP", "HDVIA_PRODUCTION_LEDGER_READ", "HDVIA_BASEMAP_STOP"}:
            require(bool(entries), f"{key} Preview Config is missing")
        for entry in entries:
            kind = entry.get("type")
            require(kind in ("plain", "encrypted"), f"{key} must be readable as Config")
            actual = entry.get("value")
            if kind == "encrypted" or actual is None:
                require(read_config is not None, f"{key} needs an individual Config read")
                actual = read_config(entry)
            require(isinstance(actual, str), f"{key} Config value is unavailable")
            require(actual == value, f"{key} Preview Config does not match the required value {value}")


def read_vercel_config(token, entry):
    # v9+ list reads leave encrypted values encrypted. Read only the selected
    # safety Config entry, never the DSN or session secret.
    key, kind, env_id = entry.get("key"), entry.get("type"), entry.get("id")
    require(key in {"HDVIA_AUTOMATION_STOP", "HDVIA_PRODUCTION_LEDGER_READ", "HDVIA_NATIVE_CRON_ENABLED", "HDVIA_BASEMAP_STOP"}
            and kind in ("plain", "encrypted") and isinstance(env_id, str)
            and re.fullmatch(r"[A-Za-z0-9_-]+", env_id), "Invalid staging Config entry")
    detail = vercel_api(token, "GET", f"/v1/projects/{PROJECT}/env/{env_id}")
    require(detail.get("key") == key and detail.get("type") == kind
            and detail.get("id", env_id) == env_id and set(targets(detail)) == set(targets(entry))
            and detail.get("gitBranch") == entry.get("gitBranch"),
            f"{key} Config identity or scope changed during verification")
    require(kind == "plain" or detail.get("decrypted") is True,
            f"{key} Config could not be read at its actual value")
    return detail.get("value")


def verify_preview_preflight(token):
    project = vercel_api(token, "GET", f"/v9/projects/{PROJECT}")
    environment = vercel_api(token, "GET", f"/v10/projects/{PROJECT}/env", query={"decrypt": "false"})
    verify_project(project, environment["envs"], lambda entry: read_vercel_config(token, entry))

    # Vercel always uses Production for a new project's first deployment,
    # even though the create API otherwise defaults to Preview without target.
    history = vercel_api(token, "GET", "/v7/deployments", query={"projectId": PROJECT, "limit": 1})
    # Existing deployments count regardless of build result. Deleted ones do not.
    require(any(row.get("projectId") == PROJECT and (row.get("id") or row.get("uid"))
                and not row.get("deletedAt") for row in history["deployments"]),
            "No existing deployment found. Vercel assigns the first deployment to Production.")


def identity_bytes():
    # The pinned SHA is independently admitted against the checkout and tree
    # before any network or upload. This artifact contains no configuration.
    require(re.fullmatch(r"[0-9a-f]{40}", SHA) is not None,
            "Invalid pinned release identity")
    return ("COMMIT_SHA = " + repr(SHA) + "\n").encode("ascii")


def source_files(source):
    tracked = set(os.fsdecode(p) for p in git(source, "ls-files", "-z").split(b"\0") if p)
    # This candidate is STOP-only, with no independently approved map pack.
    # Reject even ignored/untracked material and dangling links before selection.
    require(not any(name == MAP_RELEASE_DIR or name.startswith(MAP_RELEASE_DIR + "/") for name in tracked),
            "No map release artifact may be tracked in the STOP-only candidate")
    release = source / MAP_RELEASE_DIR
    require(not os.path.lexists(release), "Unexpected map release path in STOP-only candidate")
    for parent in release.parents:
        if parent == source:
            break
        require(not parent.is_symlink(), "Symlinked map release ancestor")
    require(IDENTITY_FILE not in tracked and not os.path.lexists(source / IDENTITY_FILE),
            "Candidate unexpectedly contains a generated release identity")
    excluded = set(os.fsdecode(p) for p in git(source, "ls-files", "--cached", "--ignored", "-z",
                                              "--exclude-from=.vercelignore").split(b"\0") if p)
    files, content = [], {}
    for name in sorted(tracked - excluded):
        path = source / name
        if any(part in {".git", ".vercel", ".env"} or part.startswith(".env.")
               for part in path.relative_to(source).parts):
            continue
        require(path.is_file() and not path.is_symlink() and path.resolve().is_relative_to(source),
                "Unexpected tracked source file type")
        raw = path.read_bytes()
        # Vercel uploads use the documented SHA-1 digest for file integrity.
        digest = hashlib.sha1(raw).hexdigest()
        files.append({"file": name, "size": len(raw), "sha": digest})
        content[digest] = raw

    selected = {item["file"] for item in files}
    require({"app.py", "requirements.txt", "vercel.json", "release_identity.py"} <= selected,
            "The candidate application or build configuration is missing")
    # Append the single deterministic public artifact without editing the checkout.
    raw = identity_bytes()
    digest = hashlib.sha1(raw).hexdigest()
    files.append({"file": IDENTITY_FILE, "size": len(raw), "sha": digest})
    content[digest] = raw
    return files, content


def preview_payload(files):
    # The Vercel v13 API uses Preview when target is omitted. No alias,
    # custom environment, Git integration source, or production target is sent.
    return {
        "name": PROJECT_NAME,
        "project": PROJECT,
        # Per-deployment runtime config. Do not mutate project settings.
        "env": {"HDVIA_SELF_DELETE_ACCOUNT_IP": "1"},
        "files": files,
        "gitMetadata": {"commitSha": SHA, "commitRef": CANDIDATE_BRANCH},
        "meta": {"hdviaAccountIPPolicy": "omit-v1", "hdviaCandidateSHA": SHA, "hdviaCandidateTree": TREE,
                 "hdviaIdentityArtifactSHA1": hashlib.sha1(identity_bytes()).hexdigest(),
                 "hdviaDeploymentTarget": "preview", "hdviaMapAdmission": "NONE_STOPPED",
                 "hdviaGithubRun": os.environ["GITHUB_RUN_ID"]},
    }


def verify_deployment(deployment, deployment_id):
    require(deployment.get("id") == deployment_id and deployment.get("projectId") == PROJECT,
            "Vercel returned a different deployment or project")
    require(deployment.get("target") in (None, "preview") and not deployment.get("customEnvironmentId"),
            "Vercel did not identify the deployment as a standard Preview")
    meta = deployment.get("meta") or {}
    require(meta.get("hdviaAccountIPPolicy") == "omit-v1" and meta.get("hdviaCandidateSHA") == SHA and meta.get("hdviaCandidateTree") == TREE
            and meta.get("hdviaIdentityArtifactSHA1") == hashlib.sha1(identity_bytes()).hexdigest()
            and meta.get("hdviaDeploymentTarget") == "preview"
            and meta.get("hdviaMapAdmission") == "NONE_STOPPED"
            and meta.get("hdviaGithubRun") == os.environ["GITHUB_RUN_ID"],
            "Vercel deployment metadata did not match this request and candidate")


def wait_ready(token, deployment_id):
    for _ in range(90):
        deployment = vercel_api(token, "GET", f"/v13/deployments/{deployment_id}")
        verify_deployment(deployment, deployment_id)
        state = deployment.get("readyState")
        if state == "READY":
            return deployment
        require(state in {"QUEUED", "INITIALIZING", "BUILDING"}, "Preview did not reach READY")
        time.sleep(8)
    raise Hold("Timed out while verifying Preview readiness")


def verify_anonymous_protection(host):
    require(isinstance(host, str) and re.fullmatch(r"[a-z0-9-]+\.vercel\.app", host),
            "Unexpected Preview hostname")
    url = f"https://{host}"
    try:
        with build_opener(NoRedirect()).open(Request(url), timeout=20):
            raise Hold("An unauthenticated request reached the Preview")
    except HTTPError as error:
        location = urlsplit(error.headers.get("Location", ""))
        if error.code in {301, 302, 303, 307, 308} and location.scheme == "https" \
                and location.hostname == "vercel.com" and location.path.startswith(("/login", "/sso-api")):
            return url, error.code
        body = error.read(16_384).lower() if error.code in {401, 403} else b""
        require(b"authentication required" in body and b"vercel" in body,
                "The anonymous response did not prove Vercel Authentication")
        return url, error.code
    except (TimeoutError, URLError, OSError):
        raise Hold("Could not verify the anonymous Preview response") from None


def main():
    source = Path(sys.argv[1]).resolve()
    admit(source)
    token = os.environ.get("VERCEL_STAGING_DEPLOY_TOKEN")
    require(bool(token), "The protected environment did not provide the deployment secret")
    verify_preview_preflight(token)
    print("Verified staging identity, Preview secret scopes, automation/ledger/basemap gates, "
          "protection, and existing deployment history.")
    files, content = source_files(source)

    with ThreadPoolExecutor(max_workers=4) as pool:
        uploads = [pool.submit(vercel_api, token, "POST", "/v2/files", payload=raw, digest=digest)
                   for digest, raw in content.items()]
        for upload in uploads:
            upload.result()

    verify_preview_preflight(token)
    created = vercel_api(token, "POST", "/v13/deployments", payload=preview_payload(files))
    deployment_id = created.get("id")
    require(isinstance(deployment_id, str) and re.fullmatch(r"dpl_[A-Za-z0-9]+", deployment_id),
            "The create response did not contain a confirmed deployment ID")
    print(f"Vercel deployment ID: {deployment_id}")
    deployed = wait_ready(token, deployment_id)
    url, anonymous_status = verify_anonymous_protection(deployed.get("url"))
    receipt = {"requested_ip_policy": "omit-v1", "target": "preview", "sha": SHA, "tree": TREE,
               "identity_artifact_sha1": hashlib.sha1(identity_bytes()).hexdigest(), "map_admission": "NONE_STOPPED",
               "project_id": PROJECT, "deployment_id": deployment_id,
               "url": url, "anonymous_http_status": anonymous_status}
    print(json.dumps(receipt, sort_keys=True))
    with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a") as summary:
        summary.write("### Protected HDVIA Preview\n\n")
        summary.write(f"- Candidate SHA: `{SHA}`\n- Deployment ID: `{deployment_id}`\n")
        summary.write(f"- URL: {url}\n- Anonymous response: HTTP {anonymous_status}\n")


if __name__ == "__main__":
    try:
        main()
    except Hold as error:
        raise SystemExit(f"HOLD: {error}") from None
    except (KeyError, TypeError, ValueError, OSError, subprocess.SubprocessError) as error:
        raise SystemExit(f"HOLD: {type(error).__name__} while validating the deployment request") from None
