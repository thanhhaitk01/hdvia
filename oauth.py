import os
from secrets import token_urlsafe

from flask import redirect, request, session
from authlib.oidc.core import UserInfo
from authlib.integrations.flask_client import OAuth

oauth = OAuth()
PROVIDERS = ("google", "facebook", "apple", "zalo")
APPLE_ISSUER = "https://appleid.apple.com"

def init_oauth(app):
    oauth.init_app(app)
    if os.getenv('GOOGLE_CLIENT_ID') and os.getenv('GOOGLE_CLIENT_SECRET'):
        oauth.register(
            name='google',
            client_id=os.getenv('GOOGLE_CLIENT_ID'),
            client_secret=os.getenv('GOOGLE_CLIENT_SECRET'),
            server_metadata_url='https://accounts.google.com/.well-known/openid-configuration',
            client_kwargs={'scope': 'openid email profile'},
        )
    if os.getenv('FACEBOOK_CLIENT_ID') and os.getenv('FACEBOOK_CLIENT_SECRET'):
        oauth.register(
            name='facebook',
            client_id=os.getenv('FACEBOOK_CLIENT_ID'),
            client_secret=os.getenv('FACEBOOK_CLIENT_SECRET'),
            access_token_url='https://graph.facebook.com/oauth/access_token',
            authorize_url='https://www.facebook.com/dialog/oauth',
            api_base_url='https://graph.facebook.com/',
            client_kwargs={'scope': 'public_profile,email'},
        )
    if os.getenv("APPLE_CLIENT_ID", "").strip() and os.getenv("APPLE_CLIENT_SECRET", "").strip():
        # The operator provisions a signed, expiring client-secret JWT. No
        # Apple private key belongs to the Flask application or its sessions.
        oauth.register(
            name="apple",
            client_id=os.environ["APPLE_CLIENT_ID"].strip(),
            client_secret=os.environ["APPLE_CLIENT_SECRET"].strip(),
            authorize_url=APPLE_ISSUER + "/auth/authorize",
            access_token_url=APPLE_ISSUER + "/auth/token",
            jwks_uri=APPLE_ISSUER + "/auth/keys",
            issuer=APPLE_ISSUER,
            id_token_signing_alg_values_supported=["RS256"],
            client_kwargs={"token_endpoint_auth_method": "client_secret_post"},
        )
    if os.getenv('ZALO_CLIENT_ID') and os.getenv('ZALO_CLIENT_SECRET'):
        oauth.register(
            name='zalo',
            client_id=os.getenv('ZALO_CLIENT_ID'),
            client_secret=os.getenv('ZALO_CLIENT_SECRET'),
            access_token_url='https://oauth.zaloapp.com/v4/access_token',
            authorize_url='https://oauth.zaloapp.com/v4/permission',
            api_base_url='https://graph.zalo.me/v2.0/',
            client_kwargs={'scope': 'id_name'},
        )
    return oauth

def provider_enabled(name):
    return bool(oauth.create_client(name))


def apple_origin_allowed():
    # Exact HTTPS origins only. Never redirect identity responses to an
    # unapproved host or to a different domain than the session cookie.
    allowed = {h.strip().lower() for h in os.getenv(
        "HDVIA_ALLOWED_HOSTS", "hdvia.vn,www.hdvia.vn").split(",")}
    return request.is_secure and request.host.lower() in allowed


def clear_apple_flow():
    session.pop("oauth_apple_state", None)
    for key in list(session):
        if key.startswith("_state_apple_"):
            session.pop(key, None)


def start_apple(client):
    # Identity only. No name/email scopes, no cross-site POST, no change to
    # the application's SameSite=Lax session. Keep the nonce in Authlib's
    # saved state so authorize_access_token validates the signed ID token.
    if not apple_origin_allowed():
        raise ValueError("URL đăng nhập Apple chưa được cấu hình.")
    callback = request.host_url.rstrip("/") + "/auth/apple/callback"
    nonce = token_urlsafe(32)
    auth = client.create_authorization_url(callback, nonce=nonce, response_mode="query")
    client.save_authorize_data(redirect_uri=callback, state=auth["state"], nonce=nonce)
    session["oauth_apple_state"] = auth["state"]
    return redirect(auth["url"])


def apple_token(client):
    state = session.pop("oauth_apple_state", None)
    if (not apple_origin_allowed() or not state or request.args.getlist("state") != [state]
            or not request.args.get("code") or len(request.args.getlist("code")) != 1):
        raise ValueError("Phiên đăng nhập Apple không còn hợp lệ.")
    return client.authorize_access_token(claims_options={
        "iss": {"essential": True, "value": APPLE_ISSUER},
        "aud": {"essential": True, "value": client.client_id},
    })


def apple_profile(token, client_id):
    # The raw response is untrusted. Authlib constructs UserInfo only after
    # signature, issuer, audience, nonce and lifetime checks have succeeded.
    claims = token.get("userinfo")
    if (not token.get("id_token") or not isinstance(claims, UserInfo)
            or claims.get("iss") != APPLE_ISSUER or claims.get("aud") != client_id
            or not claims.get("nonce") or not isinstance(claims.get("sub"), str)
            or not claims["sub"].strip()):
        raise ValueError("Không xác minh được danh tính Apple.")
    return {"id": claims["sub"], "name": "Người dùng Apple"}
