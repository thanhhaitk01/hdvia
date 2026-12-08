"""Publish lighter versions of the locked artwork without replacing the originals."""
from pathlib import Path
import hashlib
from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "static"
SPECS = (
    ("assets/hdvia-logo.png", "hdvia-logo-header-v1.webp", (444, 156), 88),
    ("backgrounds/hdvia-home-desktop-approved.jpg", "hdvia-home-desktop-approved-v1.webp", None, 85),
    ("backgrounds/hdvia-home-mobile-approved.jpg", "hdvia-home-mobile-approved-v1.webp", None, 85),
)
def main():
    target = STATIC / "optimized"
    target.mkdir(exist_ok=True)
    for source, filename, limit, quality in SPECS:
        src = STATIC / source
        digest = hashlib.sha256(src.read_bytes()).hexdigest()
        with Image.open(src) as raw:
            original = ImageOps.exif_transpose(raw)
            mode = "RGBA" if "A" in original.getbands() or "transparency" in original.info else "RGB"
            image = original.convert(mode)
            if limit:
                image.thumbnail(limit, Image.Resampling.LANCZOS)
            path = target / filename
            image.save(path, format="WEBP", quality=quality, method=6, exact=True)
            with Image.open(path) as check:
                assert check.size == image.size and check.format == "WEBP"
            assert path.stat().st_size < src.stat().st_size, f"Not smaller: {source}"
            assert hashlib.sha256(src.read_bytes()).hexdigest() == digest
            print(f"{source}: {src.stat().st_size} -> {path.stat().st_size} bytes; {image.size}; source SHA256={digest}")
    base_path = ROOT / "templates/base.html"
    base = base_path.read_text(encoding="utf8")
    old = '<img src="{{url_for(\'static\',filename=\'assets/hdvia-logo.png\')}}" alt="HDVIA">'
    new = '<img src="{{url_for(\'static\',filename=\'optimized/hdvia-logo-header-v1.webp\')}}" alt="HDVIA" decoding="async" fetchpriority="high">'
    marker = '{# Approved artwork preload #}'
    if marker not in base:
        assert base.count(old) == 1, "Unexpected logo markup"
        base = base.replace(old, new)
        anchor = '{# Consolidated CSS: legacy files are already embedded in the two bundles below. #}'
        assert base.count(anchor) == 1
        base = base.replace(anchor, marker + '\n<link rel="preload" as="image" href="{{url_for(\'static\',filename=\'optimized/hdvia-home-desktop-approved-v1.webp\')}}" media="(min-width: 801px)" fetchpriority="high">\n<link rel="preload" as="image" href="{{url_for(\'static\',filename=\'optimized/hdvia-home-mobile-approved-v1.webp\')}}" media="(max-width: 800px)" fetchpriority="high">\n' + anchor)
        assert base.count("?v=20261208a") == 1
        base = base.replace("?v=20261208a", "?v=20261208-artwork1")
        base_path.write_text(base, encoding="utf8")
    css_path = STATIC / "hdvia-1-0-approved-shell.css"
    css = css_path.read_text(encoding="utf8")
    if "/* Optimized approved artwork */" not in css:
        css += '\n/* Optimized approved artwork */\nbody:not(.home-body),body.home-body .hdvia-home-final{background-image:url("/static/optimized/hdvia-home-desktop-approved-v1.webp")!important}\n@media(max-width:800px){body:not(.home-body),body.home-body .hdvia-home-final{background-image:url("/static/optimized/hdvia-home-mobile-approved-v1.webp")!important}}\n'
        css_path.write_text(css, encoding="utf8")

if __name__ == "__main__":
    main()
