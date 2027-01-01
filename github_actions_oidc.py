"""Verify short-lived, workflow-specific GitHub Actions OIDC identities."""
from __future__ import annotations
import base64
import logging
import json
import time
import urllib.request
from typing import Any

ISSUER = "https://token.actions.githubusercontent.com"
AUDIENCE = "hdvia-weather-watch"
REPOSITORY = "thanhhaitk01/hdvia"
REF = "refs/heads/main"
WORKFLOW_REF = "thanhhaitk01/hdvia/.github/workflows/hdvia-weather-watch.yml@refs/heads/main"
REPOSITORY_ID = "1467246052"
SELF_UPDATE_AUDIENCE = "hdvia-self-update"
SELF_UPDATE_WORKFLOW_REF = "thanhhaitk01/hdvia/.github/workflows/hdvia-self-update.yml@refs/heads/main"
_JWKS_CACHE: dict[str, Any] = {"expires": 0, "keys": None}


def _b64url(data: str) -> bytes:
    return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4))


def _jwks() -> dict:
    now = time.time()
    if _JWKS_CACHE["keys"] and now < _JWKS_CACHE["expires"]:
        return _JWKS_CACHE["keys"]
    req = urllib.request.Request(
        ISSUER + "/.well-known/jwks",
        headers={"User-Agent": "HDVIA-GitHub-OIDC/1.0"},
    )
    with urllib.request.urlopen(req, timeout=5) as response:
        payload = json.loads(response.read(200000).decode("utf-8"))
    if not isinstance(payload, dict) or not isinstance(payload.get("keys"), list):
        raise ValueError("invalid_jwks")
    _JWKS_CACHE.update({"keys": payload, "expires": now + 300})
    return payload


REPOSITORY_OWNER_ID = "78336399"


def self_update_time_valid(iat, nbf, exp, current):
    # Accept bounded issuer backdating, never use it to extend actual validity.
    return (iat - 300 <= nbf < exp and max(iat, nbf) <= current < exp
            and 0 < exp - iat <= 600)


def self_update_subject_matches(claims):
    """Match GitHub legacy and immutable formats, never arbitrary subjects."""
    owner, repo = REPOSITORY.split("/")
    subject = claims.get("sub")
    owner_id = claims.get("repository_owner_id")
    if subject == f"repo:{REPOSITORY}:ref:{REF}":
        return owner_id is None or str(owner_id) == REPOSITORY_OWNER_ID
    expected = f"repo:{owner}@{REPOSITORY_OWNER_ID}/{repo}@{REPOSITORY_ID}:ref:{REF}"
    return subject == expected and str(owner_id) == REPOSITORY_OWNER_ID


def _verify_oidc(token: str, *, audience: str, workflow_ref: str, strict_self_update: bool = False,
                 now: int | None = None, expected_sha: str | None = None) -> bool:
    """Verify the signature and a fixed, endpoint-specific identity."""
    try:
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.asymmetric import padding, rsa

        token = str(token or "")
        if len(token) > 16384:
            return False
        parts = token.split(".")
        if len(parts) != 3:
            return False
        header = json.loads(_b64url(parts[0]))
        claims = json.loads(_b64url(parts[1]))
        if header.get("alg") != "RS256" or not header.get("kid"):
            return False
        key = next(
            item for item in _jwks().get("keys", [])
            if item.get("kid") == header["kid"] and item.get("kty") == "RSA"
        )
        public_key = rsa.RSAPublicNumbers(
            int.from_bytes(_b64url(key["e"]), "big"),
            int.from_bytes(_b64url(key["n"]), "big"),
        ).public_key()
        signed = (parts[0] + "." + parts[1]).encode("ascii")
        public_key.verify(_b64url(parts[2]), signed, padding.PKCS1v15(), hashes.SHA256())

        current = int(time.time()) if now is None else int(now)
        aud = claims.get("aud")
        audiences = aud if isinstance(aud, list) else [aud]
        if claims.get("iss") != ISSUER or audience not in audiences:
            return False
        if int(claims.get("exp", 0)) < current - 30:
            return False
        if int(claims.get("nbf", 0)) > current + 30:
            return False
        if claims.get("repository") != REPOSITORY:
            return False
        if claims.get("ref") != REF or claims.get("workflow_ref") != workflow_ref:
            return False
        if strict_self_update:
            if expected_sha is not None and (not expected_sha or claims.get("sha") != expected_sha
                                              or str(claims.get("run_attempt")) != "1"):
                return False
            if str(claims.get("repository_id", "")) != REPOSITORY_ID:
                return False
            if claims.get("event_name") not in ("schedule", "workflow_dispatch"):
                return False
            if not self_update_subject_matches(claims):
                logging.warning("Self-update identity subject mismatch")
                return False
            iat, exp, nbf = (int(claims[k]) for k in ("iat", "exp", "nbf"))
            if not self_update_time_valid(iat, nbf, exp, current):
                logging.warning("Self-update identity time mismatch")
                return False
            if not claims.get("jti"):
                logging.warning("Self-update identity lifetime or identifier mismatch")
                return False
            if audiences != [audience]:
                return False
        return True
    except Exception:
        return False


def verify_weather_watch_oidc(token: str, *, now: int | None = None) -> bool:
    return _verify_oidc(token, audience=AUDIENCE, workflow_ref=WORKFLOW_REF, now=now)


def verify_self_update_oidc(token: str, *, now: int | None = None, expected_sha: str | None = None) -> bool:
    """Allow only scheduled/manual self-update from this repository on main."""
    return _verify_oidc(token, audience=SELF_UPDATE_AUDIENCE, workflow_ref=SELF_UPDATE_WORKFLOW_REF,
                        strict_self_update=True, now=now, expected_sha=expected_sha)
