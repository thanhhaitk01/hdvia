"""Synthetic styles and a minimal vector tile for network-isolated browser QA."""
from hashlib import sha256
import json
from pathlib import Path

from basemap_provider import MANIFEST, REVIEW_FIELDS


KEY = "synthetic-map-qa-only"
ORIGIN = "https://maps-fixture.example"
TILES = f"{ORIGIN}/basemap/tiles/fixture/{{z}}/{{x}}/{{y}}.pbf"


def review_document():
    def style(background, water, road):
        return {"version": 8, "sources": {"fixture": {
            "type": "vector", "tiles": [TILES], "maxzoom": 11}}, "layers": [
                {"id": "background", "type": "background", "paint": {"background-color": background}},
                {"id": "qa-water", "type": "fill", "source": "fixture", "source-layer": "water",
                 "paint": {"fill-color": water}},
                {"id": "qa-roads", "type": "line", "source": "fixture", "source-layer": "road",
                 "paint": {"line-color": road, "line-width": 1.6}},
            ]}
    return {"revision": 1, "provider": "protomaps", "origin": ORIGIN, "status": "APPROVED_FOR_DISPLAY", "maxzoom": 14,
            "valid_until": "2099-01-01T00:00:00Z",
            "reviews": dict.fromkeys(REVIEW_FIELDS, "Synthetic QA only"), "styles": {
                "light": style("#f0eee5", "#c8e6ee", "#a7aa99"),
                "dark": style("#233746", "#14304c", "#56717b")}}


def write_manifest(root, doc=None):
    path = Path(root) / MANIFEST
    path.parent.mkdir(parents=True, exist_ok=True)
    content = json.dumps(doc if doc is not None else review_document()).encode()
    path.write_bytes(content)
    return path, sha256(content).hexdigest()


def vector_tile():
    # Mapbox Vector Tile protobuf with a synthetic polygon and line in tile
    # coordinates. It carries no real basemap data or administrative claims.
    def varint(number):
        out = bytearray()
        while number > 127:
            out.append((number & 127) | 128)
            number >>= 7
        out.append(number)
        return bytes(out)

    def field(num, value):
        if isinstance(value, int):
            return varint(num << 3) + varint(value)
        return varint((num << 3) | 2) + varint(len(value)) + value

    def layer(name, geom_type, commands):
        feature = field(3, geom_type) + field(4, b"".join(map(varint, commands)))
        return field(3, field(15, 2) + field(1, name) + field(5, 4096) + field(2, feature))

    # ZigZag delta encoding for the synthetic square and diagonal.
    water = [9, 0, 0, 26, 3500, 0, 0, 3500, 3499, 0, 15]
    road = [9, 300, 3300, 18, 2450, 1200, 3100, 899]
    return layer(b"water", 3, water) + layer(b"road", 2, road)
