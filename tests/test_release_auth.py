"""Offline cross-route acceptance on the real HDVIA Flask app.

Run via python -m pytest --disable-socket from an HDVIA checkout.
Only synthetic local SQLite rows and in-process provider/delivery doubles.
"""
from contextlib import closing
from types import SimpleNamespace
from uuid import uuid4
from urllib.parse import urlsplit
from unittest.mock import Mock

import pytest
from flask import session
from werkzeug.security import generate_password_hash, check_password_hash
import app as hd
import password_recovery as recovery
from web_schema import create_web_schema, seed_role_permissions
from persistent_db import PersistentConnection

PARTNERS = ('TOUR_OPERATOR', 'TRANSPORT', 'HOTEL', 'RESTAURANT', 'SHOPPING')
ADMIN = '/quan-tri/xac-minh'
WRITE = '/kho-nghe/viet-bai'
RESET = '/quen-mat-khau'


@pytest.fixture
def site(tmp_path, monkeypatch):
    path = str(tmp_path / 'release-auth.sqlite3')
    def connection():
        c = PersistentConnection(path, backend='sqlite')
        c.execute('PRAGMA foreign_keys=ON')
        return c
    def query(sql, args=()):
        with closing(connection()) as c:
            result = c.execute(sql, args).fetchall()
            c.commit()
            return [dict(r) for r in result]
    def row(uid):
        return query('SELECT * FROM users WHERE id=?', (uid,))[0]
    def client(uid=None):
        visitor = hd.app.test_client()
        with visitor.session_transaction() as s:
            if uid:
                s['uid'] = uid
                s['session_version'] = row(uid)['session_version']
            else:
                s['csrf_token'] = 'fixture'
        return visitor
    def csrf(uid):
        with hd.app.test_request_context('/'):
            session['uid'] = uid
            return hd.csrf_token()
    monkeypatch.setattr(hd, 'db', connection)
    monkeypatch.setattr(hd, '_runtime_initialized', True)
    monkeypatch.setattr(hd, 'database_url', lambda: None)
    monkeypatch.setattr(hd.app, 'secret_key', uuid4().hex)
    monkeypatch.setitem(hd.app.config, 'TESTING', True)
    monkeypatch.setitem(hd.app.config, 'SESSION_COOKIE_SECURE', False)
    monkeypatch.setattr(hd, 'render_template', lambda template, **kw: template)
    with closing(connection()) as c:
        create_web_schema(c, now=hd.now)
        seed_role_permissions(c)
        for uid, role in [(1, 'USER'), (2, 'ADMIN'), (3, 'SUPER_ADMIN')]:
            c.execute('INSERT INTO users(id,name,email,role,created_at) VALUES(?,?,?,?,?)',
                      (uid, 'Offline', f'user{uid}@example.invalid', role, hd.now()))
        c.commit()
    return SimpleNamespace(query=query, row=row, client=client, csrf=csrf)


@pytest.mark.parametrize('kind', ['GUIDE', *PARTNERS])
def test_review_grant_and_revoke_invalidates_two_browser_sessions(site, kind):
    guide = kind == 'GUIDE'
    route = '/quan-tri/huong-dan-vien/9' if guide else '/quan-tri/doi-tac/9'
    role = 'GUIDE' if guide else 'PARTNER'
    table = 'guide_applications' if guide else 'partner_applications'
    site.query("INSERT INTO user_identity_profiles(user_id,account_type,verification_status) VALUES(1,?,'PENDING')", (kind,))
    if guide:
        site.query("INSERT INTO guide_applications(id,user_id,card_number,card_type,card_image,created_at) VALUES(9,1,'QA','DOMESTIC','',?)", (hd.now(),))
    else:
        site.query("INSERT INTO partner_applications(id,user_id,account_type,organization_name,contact_name,created_at) VALUES(9,1,?,'Fixture','Fixture',?)", (kind,hd.now()))
    admin = site.client(2)
    original = site.client(1)
    payload = {'action':'APPROVE','review_status':'PENDING_REVIEW'}
    assert original.post(route, data={**payload,'csrf_token':site.csrf(1)}).status_code == 403
    assert admin.post(route, data=payload).status_code == 400
    assert site.row(1)['session_version'] == 1
    assert original.get(WRITE).status_code == 403
    payload['csrf_token'] = site.csrf(2)
    assert admin.post(route, data=payload).status_code == 302
    assert site.query(f'SELECT status FROM {table} WHERE id=9') == [{'status':'APPROVED'}]
    assert site.row(1)['session_version'] == 2
    assert hd.effective_role(site.row(1)) == role
    assert original.get(WRITE).status_code == 302
    with original.session_transaction() as s:
        assert 'uid' not in s
    approved = site.client(1)
    assert approved.get(ADMIN).status_code == 403
    assert approved.get(WRITE).status_code == (200 if guide else 403)
    assert admin.post(route, data={**payload,'action':'REJECT'}).status_code == 409
    assert site.row(1)['session_version'] == 2
    assert admin.post(route, data={**payload,'action':'REJECT','review_status':'APPROVED'}).status_code == 302
    assert site.row(1)['session_version'] == 3 and hd.effective_role(site.row(1)) == 'USER'
    assert approved.get(WRITE).status_code == 302
    assert site.client(1).get(WRITE).status_code == 403
    assert len(site.query('SELECT id FROM notifications WHERE user_id=1')) == 2
    assert len(site.query('SELECT id FROM audit_logs WHERE actor_id=2 AND target_id=9')) == 2
    assert site.query('SELECT verification_status FROM user_identity_profiles WHERE user_id=1') == [{'verification_status':'REJECTED'}]


@pytest.mark.parametrize('uid', [2, 3])
def test_no_reclassification_of_administrators(site, uid):
    member = site.client(2)
    assert member.get('/quan-tri/khoa-api').status_code == 403
    assert site.client(3).get('/quan-tri/khoa-api').status_code == 200
    data = {'csrf_token':site.csrf(2),'verification_status':'VERIFIED','account_type':'GUIDE'}
    before = site.row(uid)
    assert member.post(f'/quan-tri/thanh-vien/{uid}/dinh-danh', data=data).status_code == 403
    assert site.row(uid) == before


@pytest.mark.parametrize('provider', ['google','facebook','zalo'])
@pytest.mark.parametrize('mode', ['declined','unlinked','stale_link'])
def test_external_sign_in_denial_clears_flow_without_binding(site, provider, mode, monkeypatch):
    external = Mock()
    if mode == 'declined':
        external.authorize_access_token.side_effect = RuntimeError('simulated refusal')
    else:
        external.authorize_access_token.return_value = {}
    adapter = Mock()
    adapter.create_client.return_value = external
    monkeypatch.setattr(hd,'oauth',adapter)
    monkeypatch.setattr(hd,'provider_enabled',lambda p: p == provider)
    profile = {'id':'synthetic','name':'Offline','email':'user2@example.invalid','email_verified':True}
    monkeypatch.setattr(hd,'provider_profile',lambda p,token: profile)
    browser = site.client(1 if mode=='stale_link' else None)
    with browser.session_transaction() as s:
        s.update(oauth_provider=provider,oauth_mode='login',oauth_next='/tai-khoan')
        if mode == 'stale_link':
            s['oauth_link_user'] = 1
    if mode == 'stale_link':
        site.query("UPDATE users SET session_version=session_version+1 WHERE id=1")
    response = browser.get(f'/auth/{provider}/callback')
    assert response.status_code == 302 and urlsplit(response.location).path in ('/dang-nhap','/login')
    external.authorize_access_token.assert_called_once()
    with browser.session_transaction() as s:
        assert 'uid' not in s and not any(k.startswith('oauth_') for k in s)
    assert site.query('SELECT id FROM social_accounts') == []
    assert len(site.query('SELECT id FROM users')) == 3
    assert browser.get(ADMIN).status_code == 403


def test_recovery_changes_password_once_and_revokes_existing_session(site, monkeypatch):
    delivery = Mock(return_value=True)
    monkeypatch.setattr(recovery, 'enabled', lambda:True)
    monkeypatch.setattr(recovery, 'deliver', delivery)
    site.query('UPDATE users SET password_hash=?', (generate_password_hash(uuid4().hex),))
    old = site.client(1)
    client = site.client()
    data={'csrf_token':'fixture','email':site.row(1)['email'],'operation':'send'}
    assert client.post(RESET,data={**data,'csrf_token':''}).status_code == 400
    assert client.post(RESET,data={**data,'email':site.row(2)['email']}).status_code == 302
    delivery.assert_not_called()
    assert client.post(RESET,data=data).status_code == 302
    delivery.assert_called_once()
    new = uuid4().hex
    verify={**data,'operation':'verify','password':new,'code':delivery.call_args.args[1]}
    assert client.post(RESET,data=verify).status_code == 302
    row = site.row(1)
    assert row['session_version']==2 and check_password_hash(row['password_hash'],new)
    assert old.get(WRITE).status_code == 302
    with old.session_transaction() as s:
        assert 'uid' not in s
    assert site.client().post(RESET,data={**verify,'password':uuid4().hex}).status_code == 302
    assert site.row(1) == row
    assert len(site.query("SELECT id FROM audit_logs WHERE action='PASSWORD_RECOVERY'"))==1
