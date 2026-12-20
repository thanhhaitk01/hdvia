"""Render a temporary compiled tile pack in the actual Journey workspace."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright

from map_release import RELEASE_PATH
from map_tile_release import ARCHIVE_PATH, REVIEW_PATH, REVIEWS
from qa.assistant_browser import WORKSPACE, local_website, new_context
from qa.journey_external_fixture import deny_outbound


def compile_fixture(root):
    scripts = Path(__file__).resolve().parents[1] / "scripts"
    sys.path.insert(0, str(scripts))
    from build_reviewed_map_bundle import REQUIRED_REVIEWS, compile_bundle
    from build_reviewed_map_tiles import write_pack

    source = {"type": "FeatureCollection", "features": [
        {"type": "Feature", "properties": {},
         "geometry": {"type": "LineString", "coordinates": [[108.05, 16.18], [108.19, 16.02], [108.35, 15.91]]}}]}
    raw = json.dumps(source).encode()
    (root / "qa-river.json").write_bytes(raw)
    approved = {"status": "PASS", "reviewer": "Synthetic QA", "evidence": "Temporary fixture"}
    manifest = {"status": "APPROVED_FOR_PUBLICATION", "version": "synthetic-browser-qa",
                "reviews": dict.fromkeys(REQUIRED_REVIEWS, approved),
                "layers": [{"id": "river", "file": "qa-river.json", "sha256": sha256(raw).hexdigest(),
                            "status": "APPROVED", "license": "Fixture only", "attribution": "Synthetic map QA"}]}
    bundle = compile_bundle(manifest, root)
    bundle_pin = sha256(bundle).hexdigest()
    archive = root / ARCHIVE_PATH
    pack = write_pack(manifest, root, archive)
    (root / RELEASE_PATH).write_bytes(bundle)
    review = json.dumps({"status": "APPROVED_FOR_PUBLICATION", "archive_sha256": pack["archive_sha256"],
                         "source_bundle_sha256": bundle_pin, "reviews": dict.fromkeys(REVIEWS, approved)}).encode()
    (root / REVIEW_PATH).write_bytes(review)
    return bundle_pin, sha256(review).hexdigest()


def capture_canvas(canvas, path):
    canvas.evaluate("(node) => node.scrollIntoView({block: 'center', behavior: 'instant'})")
    canvas.screenshot(path=path)


def run_view(browser, origin, cookie, saved, width, archive, output):
    context = new_context(browser, origin, width, "dark")
    context.add_cookies([cookie])
    page = context.new_page()
    errors, responses, checks = [], [], []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("response", lambda response: responses.append(response.status)
            if "/api/v1/maps/view/" in response.url else None)
    page.on("response", lambda response: checks.append(response.status)
            if "/api/v1/maps/release-status?" in response.url else None)
    page.goto(f"{origin}{WORKSPACE}?saved={saved}", wait_until="domcontentloaded")
    if width <= 430:
        page.locator('[data-mobile-target="journey-map"]').click()
    root = page.locator("#workspace-map-content")
    canvas = root.locator('svg[role="img"]')
    expect(canvas).to_be_visible()
    expect(root.locator('[data-map-layer="river"] path').first).to_be_visible(timeout=15000)
    page.wait_for_function("""() => {
        const map = document.getElementById('workspace-map-content');
        const canvas = map?.querySelector('svg[role="img"]');
        return canvas?.viewBox.baseVal.width === Math.max(300, Math.min(760, map.clientWidth));
    }""")
    pan_buttons = root.locator(".map-pan-controls button")
    assert all(44 <= height <= 48 for height in pan_buttons.evaluate_all(
        "(nodes) => nodes.map((node) => node.getBoundingClientRect().height)"))
    assert 200 in responses
    root.get_by_text("Nguồn dữ liệu bản đồ").click()
    expect(root.get_by_text("Synthetic map QA", exact=False)).to_be_visible()
    capture_canvas(canvas, output / f"map-{width}-approved.png")

    context.set_offline(True)
    # WebKit on Linux may not synthesize a connectivity event from Playwright.
    page.evaluate("window.dispatchEvent(new Event('offline'))")
    expect(root.locator('[data-map-layer="river"]')).to_have_count(0)
    expect(canvas.locator("circle").first).to_be_visible()
    context.set_offline(False)
    page.evaluate("window.dispatchEvent(new Event('online'))")
    expect(root.locator('[data-map-layer="river"] path').first).to_be_visible(timeout=15000)
    assert 204 in checks

    hidden = archive.with_suffix(".withdrawn")
    archive.rename(hidden)
    try:
        # Use the browser's real interval. Advancing a virtual clock can also
        # advance the request's abort timer before WebKit delivers its response.
        page.wait_for_event("response", predicate=lambda response: "/api/v1/maps/release-status?" in response.url
                            and response.status == 404, timeout=50000)
        expect(root.get_by_text("Sơ đồ tuyến tham khảo. Bản đồ nền chưa sẵn sàng.")).to_be_visible()
        expect(root.locator('[data-map-layer="river"]')).to_have_count(0)
        expect(canvas.locator("circle").first).to_be_visible()
        capture_canvas(canvas, output / f"map-{width}-withdrawn.png")
        assert not errors, errors
    finally:
        hidden.rename(archive)
        context.close()
    return {"width": width, "successful_view_responses": responses.count(200),
            "release_status_checks": checks, "page_errors": errors}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--browser", choices=("chromium", "webkit"), default="chromium")
    parser.add_argument("--executable")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="hdvia-map-browser-qa-") as folder:
        root = Path(folder)
        bundle, tiles = compile_fixture(root)
        with (patch("socket.socket.connect", deny_outbound),
              patch("socket.socket.connect_ex", deny_outbound),
              local_website(root / "runtime") as (origin, cookies, saved, _, _),
              sync_playwright() as playwright):
            from app import app

            # The Playwright driver talks through local pipes. Browser requests
            # are intercepted to restrict them to the server's loopback origin.
            with (patch("app.BASE", str(root)),
                  patch.dict(app.config, HDVIA_MAP_RELEASE_SHA256=bundle, HDVIA_MAP_TILE_RELEASE_SHA256=tiles)):
                browser_type = getattr(playwright, args.browser)
                browser = browser_type.launch(executable_path=args.executable)
                version = browser.version
                try:
                    result = [run_view(browser, origin, cookies["GUIDE"], saved, width, root / ARCHIVE_PATH,
                                       args.output) for width in (1280, 390)]
                finally:
                    browser.close()
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    report = {"revision": revision, "browser": args.browser, "version": version,
              "evidence": "SYNTHETIC", "results": result}
    (args.output / "result.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report))


if __name__ == "__main__":
    main()
