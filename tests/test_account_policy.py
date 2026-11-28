from pathlib import Path


def test_one_admin_policy_artifacts_exist():
    root=Path(__file__).resolve().parents[1]
    text=(root / "app.py").read_text(encoding="utf-8")
    script=(root / "scripts_cleanup_accounts.py").read_text(encoding="utf-8")
    assert "HDVIA_ADMIN_EMAIL" in text
    assert "SUPER_ADMIN" in text
    assert "--admin-email" in script
    assert "--yes" in script
    assert "DELETE FROM users" in script
