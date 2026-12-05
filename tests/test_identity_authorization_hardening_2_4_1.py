from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
APP = (ROOT / "app.py").read_text(encoding="utf-8")
PROFILE = (ROOT / "templates" / "profile.html").read_text(encoding="utf-8")
COMMUNITY = (ROOT / "templates" / "community.html").read_text(encoding="utf-8")


def test_identity_profile_state_is_authoritative_for_pending_and_verified_accounts():
    assert 'identity=c.execute("SELECT * FROM user_identity_profiles WHERE user_id=?"' in APP
    assert "at = identity.account_type if identity else 'TRAVELER'" in PROFILE
    assert "vs = identity.verification_status if identity else 'UNVERIFIED'" in PROFILE
    assert "Hồ sơ HDV · Đang chờ duyệt" in PROFILE
    assert "Hồ sơ Đối tác · Đang chờ duyệt" in PROFILE


def test_public_community_does_not_expose_private_email():
    assert "SELECT u.id,u.name,u.role,u.status,u.created_at,p.account_type,p.verification_status" in APP
    assert "u.email LIKE" not in APP
    assert 'href="/cong-dong/{{u.id}}"' in COMMUNITY


def test_session_version_invalidates_old_sessions_after_privilege_change():
    assert 'session["session_version"]' in APP
    assert "actual_version == expected_version" in APP
    assert "session_version=session_version+1" in APP


def test_rejected_or_more_info_guide_is_downgraded_and_identity_synced():
    assert "verification_status='REJECTED'" in APP
    assert "verification_status='PENDING'" in APP
    assert "role='USER',trust_level='L1',session_version=session_version+1" in APP


def test_admin_cannot_manually_bypass_verification_for_guide_or_partner():
    assert "Chỉ hồ sơ đã VERIFIED mới được cấp quyền HDV/Đối tác." in APP


def test_ai_connect_uses_verified_effective_role_not_raw_user_role():
    start = APP.index("def ai_connect_guard(")
    end = APP.index("def permission_required(", start)
    guard = APP[start:end]
    assert "role=effective_role(u)" in guard
    assert 'PERMISSIONS.get(role,set())' in guard
    assert 'PERMISSIONS.get(u["role"],set())' not in guard


def test_effective_role_requires_verified_account_type_to_match_role():
    start = APP.index("def effective_role(")
    end = APP.index("def establish_session(", start)
    block = APP[start:end]
    assert 'role == "GUIDE" and account_type != "GUIDE"' in block
    assert 'role == "PARTNER" and account_type not in {"TOUR_OPERATOR","TRANSPORT","HOTEL","RESTAURANT","SHOPPING"}' in block


def test_admin_role_change_requires_matching_verified_business_identity():
    start = APP.index("def admin_user_update(")
    end = APP.index("@app.get(\"/admin/kho-du-lieu-8\")", start)
    block = APP[start:end]
    assert "account_type='GUIDE'" in block
    assert "account_type IN ('TOUR_OPERATOR','TRANSPORT','HOTEL','RESTAURANT','SHOPPING')" in block
    assert "Nhóm nghiệp vụ không khớp hoặc hồ sơ chưa VERIFIED" in block


def test_data_acquisition_admin_checks_use_effective_role():
    start = APP.index("def data_acquisition_fetch(")
    end = APP.index("@app.get(\"/api/v1/data-warehouse/<kind>\")", start)
    block = APP[start:end]
    assert block.count("effective_role(current_user())") == 2
    assert 'current_user().get("role")' not in block
