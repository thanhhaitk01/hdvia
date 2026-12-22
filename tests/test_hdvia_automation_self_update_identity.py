"""Exercise the exact GitHub identities admitted for scheduled and manual updates."""
import unittest
import github_actions_oidc as oidc


class UpdateIdentity(unittest.TestCase):
    def test_immutable_subject(self):
        claims = dict(repository_owner_id="78336399",
                      sub="repo:thanhhaitk01@78336399/hdvia@1467246052:ref:refs/heads/main")
        self.assertTrue(oidc.self_update_subject_matches(claims))
        for old, new in (("78336399", "42"), ("1467246052", "1"), ("main", "feature"),
                         ("hdvia@", "other@"), ("refs/heads", "refs/tags")):
            with self.subTest(old=old):
                self.assertFalse(oidc.self_update_subject_matches(
                    {**claims, "sub": claims["sub"].replace(old, new)}))
        self.assertFalse(oidc.self_update_subject_matches({**claims, "repository_owner_id": "17"}))
        self.assertFalse(oidc.self_update_subject_matches({"sub": claims["sub"]}))
        self.assertFalse(oidc.self_update_subject_matches({}))

    def test_strict_actual_window(self):
        valid=oidc.self_update_time_valid
        self.assertTrue(valid(1000,700,1300,1000))
        self.assertFalse(valid(1000,700,1300,999))
        self.assertFalse(valid(1000,700,1300,1300))
        self.assertFalse(valid(1000,700,1601,1001))
        self.assertFalse(valid(1000,1002,1300,1001))
