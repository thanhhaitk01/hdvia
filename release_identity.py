"""Public build identity; no credentials or mutable project settings."""
import os
import re


def resolve_release_commit(native_sha, packaged_sha):
    """Return one valid, consistent SHA or an empty (unverified) identity."""
    values = [value for value in (native_sha, packaged_sha) if value != ""]
    if not values or any(
        not isinstance(value, str) or not re.fullmatch(r"[0-9a-fA-F]{40}", value)
        for value in values
    ):
        return ""
    normalized = {value.lower() for value in values}
    return normalized.pop() if len(normalized) == 1 else ""


def deployment_commit():
    # File-upload deployments can lack the native Vercel Git environment.
    # The reviewed controller must supply this deployment-local module from
    # its verified checkout, not from a mutable project-level environment.
    try:
        import _hdvia_build_identity
    except ModuleNotFoundError as exc:
        if exc.name != "_hdvia_build_identity":
            raise
        packaged_sha = ""
    else:
        packaged_sha = getattr(_hdvia_build_identity, "COMMIT_SHA", None)
    return resolve_release_commit(
        os.environ.get("VERCEL_GIT_COMMIT_SHA", ""), packaged_sha
    )
