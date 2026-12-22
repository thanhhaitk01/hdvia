from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]

class ApprovedShellContract(unittest.TestCase):
    def test_auth_consent_precedes_submit(self):
        login = (ROOT / "templates/login.html").read_text(encoding="utf-8")
        register = (ROOT / "templates/register.html").read_text(encoding="utf-8")
        consent = (ROOT / "templates/policy_consent.html").read_text(encoding="utf-8")
        include = "{% include 'policy_consent.html' %}"
        self.assertLess(login.index('name="remember"'), login.index(include))
        self.assertLess(login.index(include), login.index('class="login-submit"'))
        self.assertEqual(register.count(include), 2)
        self.assertEqual(register.count("consent_required=true"), 2)
        self.assertLess(register.index(include), register.index('type="submit"'))
        self.assertIn('name="csrf_token"', login)
        self.assertIn('name="csrf_token"', register)
        self.assertIn('name="accept_policies" value="1"', consent)
        self.assertIn('name="accept_privacy" value="1"', consent)
        self.assertEqual(consent.count("{% if consent_required %} required{% endif %}"), 2)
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
        self.assertIn('href="/dang-nhap">Đăng nhập', base)
        self.assertIn('href="/dang-ky">Đăng ký', base)
        self.assertEqual(base.count('rel="stylesheet"'), 5)
        self.assertIn("hdvia-design-tokens.css", base)
        self.assertNotIn("hdvia-da-nang-scene", home)
        self.assertNotIn("hdvia-path-card", home)
        self.assertNotIn("hdvia-design-tile", home)
        self.assertEqual(base.count("data-resume-operations"), 1)
        self.assertEqual(base.count('aria-label="Điều hướng chính"'), 1)
        self.assertNotIn('class="mobile-module-nav"', base)
        self.assertIn('grid-template: "brand nav menu"', css)
        self.assertIn('grid-template: "brand menu" "nav nav"', css)
        self.assertIn('grid-template-columns: repeat(2, minmax(0, 1fr))', css)
        self.assertIn('.hdvia-reference-nav { display: flex; flex-wrap: wrap; }', css)
        self.assertIn('<span class="hdvia-nav-short">Trợ lý</span>', base)
        self.assertIn('.hdvia-reference-nav .hdvia-nav-short { display: inline; }', css)
        self.assertIn("body .page .hdvia-home-hero h1", css)
        self.assertNotIn("https://", css)
