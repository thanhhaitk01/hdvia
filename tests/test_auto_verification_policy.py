import unittest
from dataclasses import replace
from datetime import datetime, timezone, timedelta
from auto_verification_policy import Evidence, ReviewContext, REQUIRED, assess

class VerificationPolicyTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 7, tzinfo=timezone.utc)
        self.ctx = ReviewContext(1, 2, "GUIDE", "ACTIVE", "USER", "PENDING_REVIEW", "PENDING", False, False, True)
        self.ev = Evidence(1, 2, "GUIDE", self.now, REQUIRED["GUIDE"])
    def result(self, ctx=None, ev=None):
        return assess(ctx or self.ctx, ev or self.ev, now=self.now)
    def test_complete_guide_shadow_only(self):
        self.assertEqual(self.result().status, "ELIGIBLE_SHADOW_ONLY")
        self.assertEqual(self.result().candidate_role, "GUIDE")
    def test_each_partner_scope(self):
        for kind in REQUIRED.keys() - {"GUIDE", "SHOPPING"}:
            with self.subTest(kind=kind):
                result = self.result(replace(self.ctx, account_type=kind), replace(self.ev, account_type=kind, checks=REQUIRED[kind]))
                self.assertEqual((result.status, result.candidate_role), ("ELIGIBLE_SHADOW_ONLY", "PARTNER"))
    def test_missing_official_source(self):
        self.assertEqual(self.result(replace(self.ctx, source_authorized=False)).reason, "OFFICIAL_EVIDENCE_UNAVAILABLE")
        self.assertEqual(assess(self.ctx, None, now=self.now).status, "MANUAL_REVIEW")
    def test_admin_actions_precede_evidence(self):
        for field, value in [("moderator_hold", True), ("permanent_ban", True), ("user_status", "SUSPENDED"), ("user_status", "DELETED"), ("current_role", "ADMIN"), ("current_role", "SUPER_ADMIN"), ("application_status", "REJECTED"), ("verification_status", "SUSPENDED"), ("verification_status", "REJECTED")]:
            with self.subTest(field=field,value=value):
                result = self.result(replace(self.ctx, **{field:value}))
                self.assertEqual(result.status, "MANUAL_REVIEW")
                self.assertIsNone(result.candidate_role)
    def test_all_required_checks(self):
        for kind, required in REQUIRED.items():
            if kind == "SHOPPING":
                continue
            for check in required:
                with self.subTest(kind=kind,check=check):
                    self.assertEqual(self.result(replace(self.ctx, account_type=kind), replace(self.ev, account_type=kind, checks=required-{check})).reason, "REQUIRED_CHECKS_MISSING")
    def test_conflicts_scope_and_time(self):
        for ev in [replace(self.ev, conflicting=True), replace(self.ev, account_id=99), replace(self.ev, application_id=99), replace(self.ev, account_type="HOTEL"), replace(self.ev, checked_at=self.now-timedelta(hours=25)), replace(self.ev, checked_at=self.now+timedelta(seconds=1)), replace(self.ev, checked_at=self.now.replace(tzinfo=None))]:
            with self.subTest(ev=ev):
                self.assertEqual(self.result(ev=ev).status, "MANUAL_REVIEW")
    def test_untrusted_payload_and_default_hold(self):
        self.assertEqual(assess(self.ctx, {"verified": True}, now=self.now).status, "MANUAL_REVIEW")
        self.assertEqual(self.result(ReviewContext(1,2,"GUIDE","ACTIVE","USER","PENDING_REVIEW","PENDING")).reason, "MODERATOR_LOCK")
    def test_shopping_always_requires_administrator(self):
        ctx = replace(self.ctx, account_type="SHOPPING")
        ev = replace(self.ev, account_type="SHOPPING", checks=REQUIRED["SHOPPING"])
        for evidence in (ev, None):
            for authorized in (True, False):
                with self.subTest(evidence=bool(evidence), authorized=authorized):
                    decision = assess(replace(ctx, source_authorized=authorized), evidence, now=self.now)
                    self.assertEqual(decision.reason, "SHOPPING_ADMIN_REVIEW_REQUIRED")
                    self.assertEqual(decision.status, "MANUAL_REVIEW")
                    self.assertIsNone(decision.candidate_role)
        self.assertEqual(assess(replace(ctx, moderator_hold=True), ev, now=self.now).reason, "MODERATOR_LOCK")
    def test_unknown_scope(self):
        self.assertEqual(self.result(replace(self.ctx, account_type="SUPER_ADMIN")).reason, "UNKNOWN_SCOPE")

if __name__ == "__main__":
    unittest.main()
