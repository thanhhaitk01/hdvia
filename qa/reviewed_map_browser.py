"""Exercise MapLibre, the same-origin provider and journey overlays in real browsers."""
import argparse
from base64 import b64decode
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright

from basemap_provider import Protomaps
from qa.assistant_browser import WORKSPACE, local_website, new_context
from qa.basemap_fixture import KEY, ORIGIN, review_document, vector_tile, write_manifest
from qa.journey_external_fixture import deny_outbound


SPRITE_PNG = b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4nGOQ7Fj4HwAEQgJCagCE5QAAAABJRU5ErkJggg==")


JOURNEY = {
    "journey_id": 1,
    "places": [{"name": "Đà Nẵng", "lat": 16.05, "lon": 108.22},
               {"name": "Hội An", "lat": 15.88, "lon": 108.33},
               {"name": "Huế", "lat": 16.46, "lon": 107.59}, {"name": "Điểm chưa có tọa độ"}],
    "days": [
        {"day": 1, "places": ["Đà Nẵng", "Hội An"], "route_geometry_status": "LIVE_OSRM_GEOJSON",
         "route_geometry": {"type": "LineString", "coordinates": [[108.22, 16.05], [108.26, 15.98], [108.33, 15.88]]}},
        {"day": 2, "places": ["Huế"], "route_geometry_status": "CACHE_OSRM_GEOJSON",
         "route_geometry": {"type": "LineString", "coordinates": [[108.22, 16.05], [107.88, 16.25], [107.59, 16.46]]}},
    ],
    "weather": {"Huế": [{"date": "2030-01-02", "rain": 80}]},
    "risk_map": {"Huế": {"level": "HIGH", "reason": "Dự báo thử nghiệm"}},
    "plan_b": [{"day": 2, "action": "Kiểm tra điểm tham quan trong nhà"}],
}


def show_mobile_map(page):
    link = page.locator('[data-mobile-target="journey-map"]')
    if link.get_attribute("aria-expanded") != "true":
        link.click()


def run_view(browser, origin, cookie, saved, width, theme, manifest, transport, output, extended):
    context = new_context(browser, origin, width, theme)
    context.add_cookies([cookie])
    page = context.new_page()
    errors, resources = [], []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("request", lambda req: resources.append(req.url) if "/resources/" in req.url else None)
    # Exercise the real browser's timer and network stack. Shorten only the
    # polling period so this fixture does not lengthen the release lane.
    page.add_init_script("""(() => {
        const interval = window.setInterval;
        window.setInterval = (callback, delay, ...rest) => interval(callback, delay === 45000 ? 1100 : delay, ...rest);
    })()""")
    page.goto(f"{origin}{WORKSPACE}?saved={saved}", wait_until="domcontentloaded")
    page.evaluate("detail => document.dispatchEvent(new CustomEvent('hdvia:workspace-result', {detail}))", JOURNEY)
    if width <= 430:
        show_mobile_map(page)
    root = page.locator("#workspace-map-content")
    canvas = root.locator("canvas.maplibregl-canvas")
    root.scroll_into_view_if_needed()
    expect(canvas).to_be_visible(timeout=20000)
    expect(root).to_have_attribute("data-basemap-state", "ready", timeout=20000)
    expect(root.locator(".hdvia-map-pin")).to_have_count(3)
    expect(root.locator(".maplibregl-ctrl-attrib-inner")).to_contain_text("OpenStreetMap contributors")
    credit = root.locator('.maplibregl-ctrl-attrib a[href="https://www.openstreetmap.org/copyright"]')
    expect(credit).to_have_css("color", "rgb(8, 106, 120)")
    expect(root.get_by_role("button", name="4. Điểm chưa có tọa độ")).to_have_count(1)
    assert resources and all(KEY not in url and url.startswith(origin) for url in resources)
    paths = [urlsplit(url).path for url in resources]
    assert any(path.endswith("/sprite.json") for path in paths)
    assert any(path.endswith("/sprite.png") for path in paths)
    surface = root.locator(".hdvia-map-surface")
    surface.evaluate("node => node.scrollIntoView({block:'center',behavior:'instant'})")
    surface.screenshot(path=output / f"map-{width}-{theme}.png", animations="disabled")

    day = root.get_by_role("combobox", name="Chọn tuyến theo ngày")
    day.select_option("2")
    expect(root.locator(".hdvia-map-pin:not([hidden])")).to_have_count(1)
    root.get_by_role("button", name="3. Huế").click()
    expect(root.locator(".hdvia-map-detail")).to_contain_text("Cảnh báo Cao")
    expect(root.locator(".hdvia-map-detail")).to_contain_text("Mưa 80%")
    day.select_option("")
    root.get_by_role("button", name="Phóng to").click()
    root.get_by_role("button", name="Về khung hành trình").click()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 2")

    if extended:
        context.set_offline(True)
        page.evaluate("window.dispatchEvent(new Event('offline'))")
        expect(root).to_have_attribute("data-basemap-state", "unavailable")
        expect(root.locator(".hdvia-map-pin")).to_have_count(3)
        context.set_offline(False)
        page.evaluate("window.dispatchEvent(new Event('online'))")
        expect(root).to_have_attribute("data-basemap-state", "ready", timeout=15000)

        # A provider refusal clears the vector surface and retains the itinerary.
        transport["status"] = 429
        try:
            with page.expect_response(lambda response: "/resources/" in response.url and response.status == 429):
                root.get_by_role("button", name="Tải lại bản đồ").click()
            expect(root).to_have_attribute("data-basemap-state", "unavailable", timeout=15000)
            expect(root.locator(".hdvia-map-pin")).to_have_count(3)
        finally:
            transport["status"] = 200
        root.get_by_role("button", name="Tải lại bản đồ").click()
        expect(root).to_have_attribute("data-basemap-state", "ready", timeout=15000)

        archived = manifest.with_suffix(".withdrawn")
        with page.expect_response(lambda response: "/status" in response.url and response.status == 404):
            manifest.rename(archived)
        try:
            expect(root).to_have_attribute("data-basemap-state", "unavailable")
            expect(root.locator('.maplibregl-ctrl-attrib a[href="https://www.openstreetmap.org/copyright"]')).to_have_count(0)
            expect(root.locator(".hdvia-map-pin")).to_have_count(3)
            surface.evaluate("node => node.scrollIntoView({block:'center',behavior:'instant'})")
            surface.screenshot(path=output / f"map-{width}-{theme}-withdrawn.png", animations="disabled")
        finally:
            archived.rename(manifest)
        page.evaluate("detail => document.dispatchEvent(new CustomEvent('hdvia:workspace-result', {detail}))",
                      {"places": [{"name": "Điểm thiếu tọa độ"}], "days": [{"day": 1}]})
        if width <= 430:
            show_mobile_map(page)
        expect(root).to_have_attribute("data-basemap-state", "missing")
        expect(canvas).to_have_count(0)
    assert not errors, errors
    assert not any(KEY in url for url in resources)
    context.close()
    return {"width": width, "theme": theme, "tile_requests": len(resources), "extended": extended,
            "page_errors": errors, "same_origin_only": True}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--browser", choices=("chromium", "webkit"), default="chromium")
    parser.add_argument("--executable")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    with TemporaryDirectory(prefix="hdvia-vector-map-qa-") as folder:
        root = Path(folder)
        document = review_document()
        for theme, style in document["styles"].items():
            style["sprite"] = f"{ORIGIN}/basemap/sprite/{theme}"
        manifest, pin = write_manifest(root, document)
        tile, transport = vector_tile(), {"status": 200}

        def fetch(_provider, path, key, content_type):
            assert key == KEY
            if path.startswith("/basemap/sprite/"):
                if content_type == "image/png":
                    return SPRITE_PNG, 200
                assert content_type == "application/json"
                return b'{"qa":{"width":1,"height":1,"x":0,"y":0,"pixelRatio":1}}', 200
            assert content_type == "application/vnd.mapbox-vector-tile"
            assert path.startswith("/basemap/tiles/fixture/")
            return (tile, 200) if transport["status"] == 200 else (None, transport["status"])

        with (patch("socket.socket.connect", deny_outbound), patch("socket.socket.connect_ex", deny_outbound),
              local_website(root / "runtime") as (origin, cookies, saved, _, _), sync_playwright() as playwright):
            from app import app

            with (patch("app.BASE", str(root)), patch.object(Protomaps, "fetch", fetch),
                  patch.dict(os.environ, HDVIA_BASEMAP_STOP="0", HDVIA_BASEMAP_HOSTS=urlsplit(origin).netloc,
                             HDVIA_PROTOMAPS_ORIGIN_TOKEN=KEY, HDVIA_PROTOMAPS_ORIGIN=ORIGIN), patch.dict(app.config, HDVIA_BASEMAP_SHA256=pin)):
                browser_type = getattr(playwright, args.browser)
                flags = ["--enable-unsafe-swiftshader"] if args.browser == "chromium" else []
                browser = browser_type.launch(executable_path=args.executable, args=flags)
                version = browser.version
                try:
                    results = [run_view(browser, origin, cookies["GUIDE"], saved, width, theme, manifest,
                                        transport, args.output, theme == "light")
                               for width in (1280, 390) for theme in ("light", "dark")]
                finally:
                    browser.close()
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    report = {"revision": revision, "browser": args.browser, "version": version,
              "evidence": "SYNTHETIC_VECTOR_TILE_NO_EXTERNAL_REQUESTS", "results": results}
    (args.output / "result.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report))


if __name__ == "__main__":
    main()
