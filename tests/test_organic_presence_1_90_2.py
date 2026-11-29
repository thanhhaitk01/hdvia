import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from organic_presence_engine import build_sitemap, robots_txt, canonical_url, destination_meta, province_meta
from destination_catalog import DESTINATIONS
from province_data import PROVINCES_2025


def test_sitemap_contains_public_core_and_catalog_pages():
    xml = build_sitemap(DESTINATIONS, PROVINCES_2025)
    assert '/thong-tin' in xml
    assert '/thong-tin/hoi-an' in xml
    assert '/thong-tin/tinh/da-nang' in xml
    assert '<urlset' in xml


def test_robots_blocks_private_surfaces_and_points_to_sitemap():
    txt = robots_txt()
    assert 'Disallow: /admin' in txt
    assert 'Disallow: /api/' in txt
    assert 'Sitemap: https://hdvia.vn/sitemap.xml' in txt


def test_metadata_is_canonical_and_source_grounded():
    d = next(x for x in DESTINATIONS if x['slug'] == 'hoi-an')
    p = next(x for x in PROVINCES_2025 if x['slug'] == 'da-nang')
    dm, pm = destination_meta(d), province_meta(p)
    assert dm['canonical'] == canonical_url('/thong-tin/hoi-an')
    assert pm['canonical'] == canonical_url('/thong-tin/tinh/da-nang')
    assert 'Hội An' in dm['title']
    assert 'Đà Nẵng' in pm['title']
