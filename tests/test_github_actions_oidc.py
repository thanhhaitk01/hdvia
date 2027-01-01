import base64
import json
import unittest
from unittest.mock import patch

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa
import github_actions_oidc as oidc


def _b64(data):
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def _token(private, claims):
    numbers=private.public_key().public_numbers()
    header={"alg":"RS256","kid":"test-key","typ":"JWT"}
    jwk={"kty":"RSA","kid":"test-key","alg":"RS256",
         "n":_b64(numbers.n.to_bytes((numbers.n.bit_length()+7)//8,"big")),
         "e":_b64(numbers.e.to_bytes((numbers.e.bit_length()+7)//8,"big"))}
    h=_b64(json.dumps(header,separators=(",",":")).encode())
    p=_b64(json.dumps(claims,separators=(",",":")).encode())
    signature=private.sign((h+"."+p).encode(),padding.PKCS1v15(),hashes.SHA256())
    return h+"."+p+"."+_b64(signature),{"keys":[jwk]}


def _claims():
    return {"iss":oidc.ISSUER,"aud":oidc.AUDIENCE,"exp":2000,"nbf":900,
            "repository":oidc.REPOSITORY,"ref":oidc.REF,"workflow_ref":oidc.WORKFLOW_REF}


class GitHubActionsOIDCTest(unittest.TestCase):
    def setUp(self):
        self.private=rsa.generate_private_key(public_exponent=65537,key_size=2048)

    def test_accepts_only_signed_weather_watch_workflow(self):
        token,jwks=_token(self.private,_claims())
        with patch.object(oidc,"_jwks",return_value=jwks):
            self.assertTrue(oidc.verify_weather_watch_oidc(token,now=1000))

    def test_rejects_wrong_repository(self):
        claims=_claims(); claims["repository"]="attacker/other"
        token,jwks=_token(self.private,claims)
        with patch.object(oidc,"_jwks",return_value=jwks):
            self.assertFalse(oidc.verify_weather_watch_oidc(token,now=1000))

    def test_rejects_wrong_workflow_and_audience(self):
        for change in ({"workflow_ref":"attacker.yml"},{"aud":"wrong-audience"}):
            claims={**_claims(),**change}
            token,jwks=_token(self.private,claims)
            with patch.object(oidc,"_jwks",return_value=jwks):
                self.assertFalse(oidc.verify_weather_watch_oidc(token,now=1000))

    def test_rejects_expired_or_tampered_token(self):
        claims=_claims(); claims["exp"]=900
        token,jwks=_token(self.private,claims)
        with patch.object(oidc,"_jwks",return_value=jwks):
            self.assertFalse(oidc.verify_weather_watch_oidc(token,now=1000))
            self.assertFalse(oidc.verify_weather_watch_oidc(token[:-2]+"aa",now=1000))

    def test_rejects_non_jwt_input(self):
        self.assertFalse(oidc.verify_weather_watch_oidc("not-a-jwt",now=1000))

    def test_self_update_has_distinct_main_only_identity(self):
        claims={**_claims(),"aud":oidc.SELF_UPDATE_AUDIENCE,
                "workflow_ref":oidc.SELF_UPDATE_WORKFLOW_REF,
                "repository_id":oidc.REPOSITORY_ID,
                "sub":f"repo:{oidc.REPOSITORY}:ref:{oidc.REF}",
                "event_name":"schedule","iat":950,"nbf":950,"exp":1250,"jti":"test-jti"}
        token,jwks=_token(self.private,claims)
        with patch.object(oidc,"_jwks",return_value=jwks):
            self.assertTrue(oidc.verify_self_update_oidc(token,now=1000))
            self.assertFalse(oidc.verify_weather_watch_oidc(token,now=1000))
        immutable = {**claims, "repository_owner_id":"78336399",
                     "sub":"repo:thanhhaitk01@78336399/hdvia@1467246052:ref:refs/heads/main"}
        for event in ("workflow_dispatch", "schedule"):
            signed, keys = _token(self.private, {**immutable, "event_name":event})
            with patch.object(oidc,"_jwks",return_value=keys):
                self.assertTrue(oidc.verify_self_update_oidc(signed,now=1000))
                self.assertFalse(oidc.verify_weather_watch_oidc(signed,now=1000))
            for sha,attempt,allowed in (("a"*40,"1",True), ("b"*40,"1",False), ("a"*40,"2",False)):
                signed, keys = _token(self.private, {**immutable, "event_name": event,
                                                     "sha": sha, "run_attempt": attempt})
                with patch.object(oidc,"_jwks",return_value=keys):
                    self.assertEqual(oidc.verify_self_update_oidc(signed,now=1000,
                                     expected_sha="a"*40),allowed)
        # The issuer may backdate not-before. Validity still starts at issuance.
        for changes, valid in (({"nbf":650},True), ({"nbf":649},False),
                               ({"iat":1001},False), ({"nbf":1001},False),
                               ({"nbf":650,"exp":1000},False)):
            signed, keys = _token(self.private, {**immutable, **changes})
            with patch.object(oidc,"_jwks",return_value=keys):
                self.assertEqual(oidc.verify_self_update_oidc(signed,now=1000),valid)
        weather_token,jwks=_token(self.private,_claims())
        with patch.object(oidc,"_jwks",return_value=jwks):
            self.assertFalse(oidc.verify_self_update_oidc(weather_token,now=1000))
        for change in (
            {"repository_id":"42"},{"repository":"other/repo"},
            {"workflow_ref":oidc.WORKFLOW_REF},{"aud":oidc.AUDIENCE},
            {"aud":[oidc.SELF_UPDATE_AUDIENCE,oidc.AUDIENCE]},
            {"event_name":"pull_request"},{"event_name":"push"},
            {"ref":"refs/heads/qa/phase2-source-audit"},
            {"sub":f"repo:{oidc.REPOSITORY}:pull_request"},
            {"exp":1000},{"exp":3000},{"iat":1100},{"nbf":1100},{"jti":""},
        ):
            token,jwks=_token(self.private,{**claims,**change})
            with patch.object(oidc,"_jwks",return_value=jwks):
                self.assertFalse(oidc.verify_self_update_oidc(token,now=1000),change)

    def test_self_update_rejects_missing_claims_and_bad_signature(self):
        claims={**_claims(),"aud":oidc.SELF_UPDATE_AUDIENCE,"workflow_ref":oidc.SELF_UPDATE_WORKFLOW_REF}
        token,jwks=_token(self.private,claims)
        with patch.object(oidc,"_jwks",return_value=jwks):
            self.assertFalse(oidc.verify_self_update_oidc(token,now=1000))
            self.assertFalse(oidc.verify_self_update_oidc(token[:-2]+"xx",now=1000))


if __name__ == "__main__":
    unittest.main()
