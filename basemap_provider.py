"""Serve a reviewed vector basemap through same-origin, read-only resources."""
from copy import deepcopy
from dataclasses import dataclass
from datetime import datetime, timezone
from functools import lru_cache
import gzip
import hashlib
from io import BytesIO
from pathlib import Path
import re
from threading import BoundedSemaphore
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlsplit
from urllib.request import Request, build_opener

from map_release import read_release_json, release_file_identity
from public_apis import NoRedirectPublicAPI

MANIFEST = "data/maps/releases/basemap-v1.json"
API = "/api/v1/basemap"
REVIEW_FIELDS = {"production_terms", "same_origin_delivery", "hard_quota", "sovereignty", "styles"}
MANIFEST_BYTES = 768 * 1024
RESOURCE_BYTES = 768 * 1024
PIN = re.compile(r"[0-9a-f]{64}")
SLOTS = BoundedSemaphore(8)


@dataclass(frozen=True)
class Resource:
    kind: str
    path: str
    maxzoom: int

    def target(self, suffix):
        if self.kind == "tile":
            if not re.fullmatch(r"[0-9]{1,2}/[0-9]{1,6}/[0-9]{1,6}", suffix):
                return None
            z, x, y = map(int, suffix.split("/"))
            if z > self.maxzoom or not (0 <= x < 2**z and 0 <= y < 2**z):
                return None
            return self.path.format(z=z, x=x, y=y), "application/vnd.mapbox-vector-tile"
        if self.kind == "glyph":
            match = re.fullmatch(r"([A-Za-z0-9 _.,-]{1,140})/([0-9]{1,5})-([0-9]{1,5})", suffix)
            if not match:
                return None
            stack, low, high = match.groups()
            if int(low) % 256 or int(high) != int(low) + 255 or int(high) > 65535:
                return None
            return self.path.format(fontstack=quote(stack, safe=","), range=f"{int(low)}-{int(high)}"), "application/x-protobuf"
        if not re.fullmatch(r"sprite(?:@2x)?\.(png|json)", suffix):
            return None
        return self.path + suffix[len("sprite"):], "image/png" if suffix.endswith(".png") else "application/json"


@dataclass(frozen=True)
class Protomaps:
    host: str

    credit = ('<a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener noreferrer">'
              '© OpenStreetMap contributors</a> · '
              '<a href="https://protomaps.com/" target="_blank" rel="noopener noreferrer">Protomaps</a>')

    @classmethod
    def from_reviewed_origin(cls, origin):
        parsed = urlsplit(origin)
        host = parsed.hostname or ""
        labels = host.split(".")
        foreign = ("openstreetmap.org", "openfreemap.org", "protomaps.com", "vietmap.vn")
        if (origin != f"https://{host}" or len(host) > 253 or len(labels) < 2
                or not re.fullmatch(r"[a-z]{2,63}", labels[-1])
                or labels[-1] in {"local", "internal", "localhost"}
                or any(not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label) for label in labels)
                or any(host == domain or host.endswith("." + domain) for domain in foreign)):
            raise ValueError("Expected the reviewed, operator-controlled XYZ origin")
        return cls(host)

    def resource(self, value, kind, maxzoom):
        parsed = urlsplit(value)
        if (parsed.scheme != "https" or parsed.netloc != self.host or parsed.query or parsed.fragment
                or not re.fullmatch(r"/basemap/[A-Za-z0-9_/{}.-]+", parsed.path)
                or any(part in {"", ".", ".."} for part in parsed.path[1:].split("/"))):
            raise ValueError("Unreviewable basemap resource")
        tokens = {"tile": {"z", "x", "y"}, "glyph": {"fontstack", "range"}, "sprite": set()}[kind]
        found = re.findall(r"\{([a-z]+)\}", parsed.path)
        if (set(found) != tokens or len(found) != len(tokens)
                or re.search(r"[{}]", re.sub(r"\{[a-z]+\}", "", parsed.path))):
            raise ValueError("Invalid basemap template")
        return Resource(kind, parsed.path, maxzoom)

    def fetch(self, path, key, content_type):
        # The reviewed operator origin authenticates HDVIA server-to-server.
        request = Request(f"https://{self.host}{path}", headers={
            "Authorization": f"Bearer {key}", "Accept": content_type,
            "Accept-Encoding": "identity", "User-Agent": "HDVIA-Map/1.0"})
        try:
            with build_opener(NoRedirectPublicAPI()).open(request, timeout=4) as response:
                if response.status == 204 and content_type == "application/vnd.mapbox-vector-tile":
                    return b"", 200
                body = response.read(RESOURCE_BYTES + 1)
                actual = response.headers.get_content_type()
                binary = {"application/vnd.mapbox-vector-tile", "application/x-protobuf", "application/protobuf",
                          "application/octet-stream"}
                type_ok = actual == content_type or actual in binary and content_type in binary
                if not type_ok or len(body) > RESOURCE_BYTES:
                    return None, 502
                encoding = response.headers.get("Content-Encoding", "identity").lower()
                if encoding == "gzip":
                    with gzip.GzipFile(fileobj=BytesIO(body)) as decoded:
                        body = decoded.read(RESOURCE_BYTES + 1)
                elif encoding != "identity":
                    return None, 502
                if len(body) > RESOURCE_BYTES or key.encode() in body:
                    return None, 502
                return body, 200
        except HTTPError as exc:
            with exc:
                return None, 429 if exc.code == 429 else 502
        except (URLError, TimeoutError, OSError, EOFError, ValueError):
            return None, 502


@dataclass(frozen=True)
class Basemap:
    provider: Protomaps
    styles: dict
    resources: tuple
    maxzoom: int
    valid_until: datetime
    private_bundle_sha256: str | None = None
    root: str | None = None

    def style(self, theme):
        return deepcopy(self.styles[theme])

    def read(self, resource_id, suffix, key):
        if not 0 <= resource_id < len(self.resources):
            return None, 404, None
        target = self.resources[resource_id].target(suffix)
        if target is None:
            return None, 404, None
        if not SLOTS.acquire(blocking=False):
            return None, 429, None
        try:
            path, content_type = target
            if self.private_bundle_sha256 is not None:
                from basemap_private_bundle import read_resource
                body, status = read_resource(self.root, self.private_bundle_sha256, path, content_type)
            else:
                body, status = self.provider.fetch(path, key, content_type)
            return body, status, content_type
        finally:
            SLOTS.release()


def _style(raw, provider, pin, maxzoom, resources):
    if (set(raw) - {"version", "name", "sources", "layers", "sprite", "glyphs", "metadata", "center", "zoom", "bearing", "pitch"}
            or raw["version"] != 8 or not 1 <= len(raw["sources"]) <= 8
            or not 1 <= len(raw["layers"]) <= 500):
        raise ValueError("Expected a bounded MapLibre v8 vector style")

    def rewrite(value, kind, suffix, resource_zoom=maxzoom):
        if kind == "sprite" and isinstance(value, list):
            raise ValueError("Expected a single reviewed sprite atlas")
        resource = provider.resource(value, kind, resource_zoom)
        if resource not in resources:
            resources.append(resource)
        return f"{API}/{pin}/resources/{resources.index(resource)}/{suffix}"

    # Only reviewed layers and their same-origin dependencies are served. Omit
    # metadata and default camera so they cannot disclose provider internals.
    style = {"version": 8, "sources": {}, "layers": raw["layers"]}
    if any(not isinstance(layer, dict) or not re.fullmatch(r"[\w .:-]{1,150}", layer["id"])
           or layer["id"].startswith("hdvia-") for layer in style["layers"]):
        raise ValueError("Invalid provider layer identity")
    for name, source in raw["sources"].items():
        if (not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", name) or name.startswith("hdvia-")
                or source["type"] != "vector" or not 1 <= len(source["tiles"]) <= 4
                or not isinstance(source["tiles"], list) or "url" in source):
            raise ValueError("Resolve the reviewed vector TileJSON before import")
        minzoom, tile_max = source.get("minzoom", 0), min(source.get("maxzoom", maxzoom), maxzoom)
        if type(minzoom) is not int or type(tile_max) is not int or not 0 <= minzoom <= tile_max:
            raise ValueError("Invalid provider tile zoom")
        style["sources"][name] = {"type": "vector", "minzoom": minzoom, "maxzoom": tile_max,
                                  "tiles": [rewrite(url, "tile", "{z}/{x}/{y}", tile_max) for url in source["tiles"]],
                                  "attribution": provider.credit}
        for field in ("scheme", "bounds"):
            if field in source:
                style["sources"][name][field] = source[field]
    if "glyphs" in raw:
        style["glyphs"] = rewrite(raw["glyphs"], "glyph", "{fontstack}/{range}")
    if "sprite" in raw:
        style["sprite"] = rewrite(raw["sprite"], "sprite", "sprite")
    return style


@lru_cache(maxsize=2)
def _read_manifest(root, pin, identity):
    try:
        with (Path(root) / MANIFEST).open("rb") as stream:
            raw = stream.read(MANIFEST_BYTES + 1)
        if (len(raw) > MANIFEST_BYTES or hashlib.sha256(raw).hexdigest() != pin
                or re.search(rb"(?i)(api[_-]?key|access[_-]?token|bearer)[=:\s]", raw)):
            return None
        data = read_release_json(raw)
        if data["status"] != "APPROVED_FOR_DISPLAY" or data["revision"] != 1:
            return None
        valid_until = datetime.fromisoformat(data["valid_until"])
        if valid_until.tzinfo is None:
            return None
        if any(not isinstance(data["reviews"].get(field), str) or not data["reviews"][field].strip()
               for field in REVIEW_FIELDS):
            return None
        maxzoom = data["maxzoom"]
        if type(maxzoom) is not int or not 5 <= maxzoom <= 16:
            return None
        if data["provider"] != "protomaps":
            return None
        provider = Protomaps.from_reviewed_origin(data["origin"])
        resources = []
        styles = {theme: _style(data["styles"][theme], provider, pin, maxzoom, resources)
                  for theme in ("light", "dark")}
        delivery = data.get("delivery", "reviewed_https_origin")
        bundle_pin = data.get("private_bundle_sha256")
        if delivery == "private_bundle":
            if not isinstance(bundle_pin, str) or not PIN.fullmatch(bundle_pin):
                return None
        elif delivery != "reviewed_https_origin" or bundle_pin is not None:
            return None
        return Basemap(provider, styles, tuple(resources), maxzoom, valid_until, bundle_pin, root)
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RecursionError):
        return None


def read_manifest(root, pin):
    if not PIN.fullmatch(pin or ""):
        return None
    identity = release_file_identity(root, MANIFEST)
    if identity is None:
        return None
    result = _read_manifest(root, pin, identity)
    if result and datetime.now(timezone.utc) < result.valid_until and release_file_identity(root, MANIFEST) == identity:
        if result.private_bundle_sha256 is not None:
            from basemap_private_bundle import verified_bundle
            if not verified_bundle(root, result.private_bundle_sha256):
                return None
        return result
    return None
