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
        self.assertNotIn('{{ version }}', login)
        self.assertNotIn('{{ version }}', register)

    def test_approved_background_lock(self):
        base = (ROOT / "templates/base.html").read_text(encoding="utf-8")
        css = (ROOT / "static/hdvia-1-0-approved-shell.css").read_text(encoding="utf-8")
        self.assertIn('data-hdvia-location-background="disabled"', base)
        self.assertNotIn('navigator.geolocation.getCurrentPosition', base)
        self.assertIn('hdvia-1-0-approved-shell.css', base)
        for name in ('hdvia-home-desktop-approved.jpg', 'hdvia-home-mobile-approved.jpg'):
            self.assertIn(name, css)
            self.assertTrue((ROOT / "static/backgrounds" / name).is_file())

    def test_consolidated_approved_navigation(self):
        base = (ROOT / "templates/base.html").read_text(encoding="utf-8")
        home = (ROOT / "templates/home.html").read_text(encoding="utf-8")
        css = (ROOT / "static/hdvia-1-0-approved-shell.css").read_text(encoding="utf-8")
        self.assertIn("Đăng nhập / Đăng ký", base)
        self.assertEqual(base.count('rel="stylesheet"'), 4)
        self.assertNotIn("hdvia-da-nang-scene", home)
        self.assertEqual(home.count('class="hdvia-path-card '), 4)
        self.assertIn('grid-template-areas:"brand home account menu"', css)
        self.assertIn('grid-template-columns:repeat(4,minmax(0,1fr))', css)
        self.assertIn('grid-template-columns:repeat(2,minmax(0,1fr))', css)
        self.assertIn('hdvia-path-image{display:none!important;background-image:none!important}', css)
        self.assertNotIn("https://", css)
