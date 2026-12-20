"""HDVIA Organic Presence Engine 1.90.2.

Builds public, crawlable information surfaces without paid advertising:
- canonical URLs and social metadata
- robots.txt and XML sitemap
- stable public destination/province knowledge pages
- JSON-LD for Organization/WebSite/Place
- content freshness and source-governance signals

This layer is additive: it does not change authenticated modules or the existing UI flow.
External evidence remains reference/candidate until the existing HDVIA governance pipeline validates it.
"""
from __future__ import annotations

import html
import os
import re
from datetime import datetime, timezone
from urllib.parse import urljoin

VERSION = "1.90.2"


def public_base_url() -> str:
    return (os.environ.get("HDVIA_PUBLIC_BASE_URL") or "https://hdvia.vn").rstrip("/")


def canonical_url(path: str = "/") -> str:
    return urljoin(public_base_url() + "/", path.lstrip("/"))


def _clean(text: str, limit: int = 155) -> str:
    text = re.sub(r"\s+", " ", str(text or "")).strip()
    if len(text) <= limit:
        return text
    cut = text[:limit - 1].rsplit(" ", 1)[0]
    return (cut or text[:limit - 1]) + "…"


def seo_title(name: str, kind: str = "điểm đến") -> str:
    if kind == "tỉnh/thành":
        return f"{name} – Du lịch, văn hóa, điểm đến | HDVIA"
    return f"{name} – Thông tin du lịch, văn hóa, điểm đến | HDVIA"


def destination_meta(d: dict) -> dict:
    description = _clean(
        f"{d.get('overview','')} HDVIA cung cấp thông tin du lịch, văn hóa, lịch sử, ẩm thực và gợi ý hành trình cho HDV."
    )
    return {
        "title": seo_title(d.get("name", "")),
        "description": description,
        "canonical": canonical_url(f"/thong-tin/{d.get('slug','')}"),
        "og_type": "article",
        "og_image": d.get("image_url") or canonical_url("/static/assets/hdvia-logo.png"),
    }


def province_meta(p: dict) -> dict:
    hubs = ", ".join(p.get("tourism_hubs", [])[:4])
    description = _clean(
        f"{p.get('name','')} – thông tin du lịch, các trung tâm/điểm nổi bật {hubs}. HDVIA tổng hợp dữ liệu địa phương cho hành trình và hướng dẫn viên."
    )
    return {
        "title": seo_title(p.get("name", ""), "tỉnh/thành"),
        "description": description,
        "canonical": canonical_url(f"/thong-tin/tinh/{p.get('slug','')}"),
        "og_type": "article",
        "og_image": canonical_url("/static/assets/hdvia-logo.png"),
    }


def organization_schema() -> dict:
    return {
        "@context": "https://schema.org",
        "@type": "Organization",
        "name": "HDVIA",
        "url": public_base_url(),
        "description": "Bạn Đồng Hành Du Lịch Việt Nam – trợ lý AI cho hướng dẫn viên và thông tin du lịch Việt Nam.",
        "logo": canonical_url("/static/assets/hdvia-logo.png"),
    }


def website_schema() -> dict:
    return {
        "@context": "https://schema.org",
        "@type": "WebSite",
        "name": "HDVIA",
        "url": public_base_url(),
        "description": "Bạn Đồng Hành Du Lịch Việt Nam.",
        "potentialAction": {
            "@type": "SearchAction",
            "target": canonical_url("/thong-tin?q={search_term_string}"),
            "query-input": "required name=search_term_string",
        },
    }


def place_schema(d: dict) -> dict:
    out = {
        "@context": "https://schema.org",
        "@type": "TouristDestination",
        "name": d.get("name"),
        "description": d.get("overview"),
        "url": canonical_url(f"/thong-tin/{d.get('slug','')}"),
        "containedInPlace": {"@type": "Country", "name": "Việt Nam"},
    }
    if d.get("lat") is not None and d.get("lon") is not None:
        out["geo"] = {"@type": "GeoCoordinates", "latitude": d["lat"], "longitude": d["lon"]}
    return out


def breadcrumb_schema(items: list[tuple[str, str]]) -> dict:
    return {
        "@context": "https://schema.org",
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": i + 1, "name": name, "item": canonical_url(path)}
            for i, (name, path) in enumerate(items)
        ],
    }


def xml_url(path: str, lastmod: str | None = None, changefreq: str = "weekly", priority: str = "0.7") -> str:
    last = f"<lastmod>{html.escape(lastmod)}</lastmod>" if lastmod else ""
    return (
        "<url>"
        f"<loc>{html.escape(canonical_url(path))}</loc>"
        f"{last}<changefreq>{changefreq}</changefreq><priority>{priority}</priority>"
        "</url>"
    )


def build_sitemap(destinations: list[dict], provinces: list[dict]) -> str:
    now = datetime.now(timezone.utc).date().isoformat()
    urls = [
        xml_url("/", now, "daily", "1.0"),
        xml_url("/thong-tin", now, "daily", "0.9"),
        xml_url("/thong-tin/tinh", now, "weekly", "0.7"),
        xml_url("/dieu-khoan", now, "monthly", "0.2"),
        xml_url("/chinh-sach-rieng-tu", now, "monthly", "0.2"),
        xml_url("/chinh-sach-du-lieu", now, "monthly", "0.2"),
        xml_url("/xoa-du-lieu", now, "monthly", "0.2"),
        xml_url("/quy-chuan", now, "monthly", "0.2"),
    ]
    urls.extend(xml_url(f"/thong-tin/{d['slug']}", now, "weekly", "0.7") for d in destinations if d.get("slug"))
    urls.extend(xml_url(f"/thong-tin/tinh/{p['slug']}", now, "weekly", "0.7") for p in provinces if p.get("slug"))
    return "<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n" + "<urlset xmlns=\"http://www.sitemaps.org/schemas/sitemap/0.9\">" + "".join(urls) + "</urlset>\n"


def robots_txt() -> str:
    private = (
        "/quan-tri", "/tai-khoan", "/dang-nhap", "/dang-ky", "/dang-xuat", "/quen-mat-khau",
        "/thong-bao", "/hanh-trinh", "/hoi-hdvia", "/kham-pha", "/thuyet-minh", "/kho-nghe",
        "/admin", "/profile", "/login", "/register", "/logout", "/account/", "/guide/apply",
        "/partner/apply", "/journey", "/kinh-nghiem", "/championship/admin", "/api/", "/auth/",
    )
    rules = "\n".join(f"Disallow: {path}" for path in private)
    return f"User-agent: *\nAllow: /\n{rules}\n\nSitemap: {canonical_url('/sitemap.xml')}\n"
