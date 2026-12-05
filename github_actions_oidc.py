"""Verify short-lived GitHub Actions OIDC identity for the Weather Watch job."""
from __future__ import annotations
import base64
import json
import time
import urllib.request
from typing import Any

ISSUER = "https://token.actions.githubusercontent.com"
AUDIENCE = "hdvia-weather-watch"
REPOSITORY = "thanhhaitk01/hdvia"
REF = "refs/heads/main"
WORKFLOW_REF = "thanhhaitk01/hdvia/.github/workflows/hdvia-weather-watch.yml@refs/heads/main"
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


def verify_weather_watch_oidc(token: str, *, now: int | None = None) -> bool:
    """Accept only this repository's Weather Watch workflow on main."""
    try:
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.asymmetric import padding, rsa

        parts = str(token or "").split(".")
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
        if claims.get("iss") != ISSUER or AUDIENCE not in audiences:
            return False
        if int(claims.get("exp", 0)) < current - 30:
            return False
        if int(claims.get("nbf", 0)) > current + 30:
            return False
        if claims.get("repository") != REPOSITORY:
            return False
        if claims.get("ref") != REF or claims.get("workflow_ref") != WORKFLOW_REF:
            return False
        return True
    except Exception:
        return False
