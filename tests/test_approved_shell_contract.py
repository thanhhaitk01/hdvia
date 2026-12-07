from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]

class ApprovedShellContract(unittest.TestCase):
    def test_auth_consent_precedes_submit(self):
        login = (ROOT / "templates/login.html").read_text(encoding="utf-8")
        register = (ROOT / "templates/register.html").read_text(encoding="utf-8")
        self.assertLess(login.index('name="remember"'), login.index('id="policy-consent"'))
        self.assertLess(login.index('id="policy-consent"'), login.index('class="login-submit"'))
        self.assertLess(register.index('name="accept_policies"'), register.index('type="submit"'))
        self.assertIn('name="csrf_token"', login)
        self.assertIn('name="csrf_token"', register)
        self.assertIn('name="accept_policies" value="1" required', register)
        self.assertIn('{{ version }}', login)
        self.assertIn('{{ version }}', register)

    def test_approved_background_lock(self):
        base = (ROOT / "templates/base.html").read_text(encoding="utf-8")
        css = (ROOT / "static/hdvia-1-0-approved-shell.css").read_text(encoding="utf-8")
        self.assertIn('data-hdvia-location-background="disabled"', base)
        self.assertNotIn('navigator.geolocation.getCurrentPosition', base)
        self.assertIn('hdvia-1-0-approved-shell.css', base)
        for name in ('hdvia-home-desktop-approved.jpg', 'hdvia-home-mobile-approved.jpg'):
            self.assertIn(name, css)
            self.assertTrue((ROOT / "static/backgrounds" / name).is_file())
