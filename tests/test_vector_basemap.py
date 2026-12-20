import gzip
from email.message import Message
from io import BytesIO
from unittest.mock import Mock

import pytest

from basemap_provider import RESOURCE_BYTES, Vietmap, read_manifest
from qa.basemap_fixture import KEY, review_document, vector_tile, write_manifest


def test_reviewed_style_rewrites_resources_and_rejects_unapproved_inputs(tmp_path):
    doc = review_document()
    doc["styles"]["dark"]["glyphs"] = "https://maps.vietmap.vn/maps/fonts/{fontstack}/{range}.pbf"
    doc["styles"]["dark"]["sprite"] = "https://maps.vietmap.vn/maps/sprite/dark"
    path, pin = write_manifest(tmp_path, doc)
    map_data = read_manifest(tmp_path, pin)
    style = map_data.style("dark")
    assert "maps.vietmap.vn/maps/" not in str(style)
    assert style["sources"]["fixture"]["attribution"].endswith("© VIETMAP</a>")
    assert style["sources"]["fixture"]["tiles"] == [f"/api/v1/basemap/{pin}/resources/0/{{z}}/{{x}}/{{y}}"]
    assert style["glyphs"].endswith("/1/{fontstack}/{range}")
    assert style["sprite"].endswith("/2/sprite")
    assert map_data.resources[0].target("12/1/1") is None  # Tile cap is lower than display cap.
    assert map_data.resources[0].target("5/32/0") is None
    assert map_data.resources[0].target("4/3/7")[0] == "/maps/tiles/fixture/4/3/7.pbf"
    assert map_data.resources[1].target("Open Sans Regular/0-255")[0].endswith("Open%20Sans%20Regular/0-255.pbf")
    assert map_data.resources[1].target("Open Sans Regular/1-256") is None
    assert map_data.resources[2].target("sprite@2x.png")[0].endswith("dark@2x.png")

    path.unlink()
    assert read_manifest(tmp_path, pin) is None  # Warmed reads cannot survive withdrawal.
    doc["styles"]["dark"]["glyphs"] = "https://unreviewed.invalid/maps/fonts/{fontstack}/{range}.pbf"
    _, other = write_manifest(tmp_path, doc)
    assert read_manifest(tmp_path, other) is None
    doc["styles"]["dark"].pop("glyphs")
    expired = {**doc, "valid_until": "2000-01-01T00:00:00Z"}
    _, other = write_manifest(tmp_path, expired)
    assert read_manifest(tmp_path, other) is None
    doc["reviews"].pop("hard_quota")
    _, other = write_manifest(tmp_path, doc)
    assert read_manifest(tmp_path, other) is None


def test_basemap_http_is_same_origin_authenticated_no_store_and_revocable(tmp_path, monkeypatch):
    import app as web

    path, pin = write_manifest(tmp_path)
    monkeypatch.setattr(web, "BASE", str(tmp_path))
    monkeypatch.setitem(web.app.config, "HDVIA_BASEMAP_SHA256", pin)
    monkeypatch.setenv("HDVIA_BASEMAP_HOSTS", "localhost")
    monkeypatch.setenv("HDVIA_BASEMAP_STOP", "0")
    monkeypatch.setenv("HDVIA_VIETMAP_BASEMAP_API_KEY", KEY)
    auth = Mock(return_value=None)
    transport = Mock(return_value=(vector_tile(), 200))
    monkeypatch.setattr(web, "current_user", auth)
    monkeypatch.setattr(Vietmap, "fetch", transport)
    client = web.app.test_client()
    base = "/api/v1/basemap/" + pin
    tile = base + "/resources/0/5/25/15"
    assert client.get(tile).status_code == 404
    auth.return_value = {"id": 1}
    assert client.get(tile, base_url="http://unapproved.invalid").status_code == 404
    assert client.head(tile).status_code == 405
    assert client.get(base + "/resources/0/17/0/0").status_code == 404
    transport.assert_not_called()
    assert client.get(base + "/status").status_code == 204
    response = client.get(base + "/style/light")
    assert response.status_code == 200 and response.cache_control.no_store
    assert KEY.encode() not in response.data
    assert response.json["maxzoom"] == 14
    response = client.get(tile)
    assert response.cache_control.no_store and response.data == vector_tile()
    transport.assert_called_once_with("/maps/tiles/fixture/5/25/15.pbf", KEY, "application/vnd.mapbox-vector-tile")
    path.unlink()
    assert client.get(base + "/status").status_code == 404
    assert client.get(tile).status_code == 404
    transport.assert_called_once()
    write_manifest(tmp_path)
    monkeypatch.delenv("HDVIA_BASEMAP_STOP")
    assert client.get(base + "/style/light").status_code == 404


@pytest.mark.parametrize("payload, expected", [(b"tile-fixture", 200), (KEY.encode(), 502), (b"x" * (RESOURCE_BYTES + 1), 502)])
def test_upstream_resource_is_bounded_and_does_not_echo_key(monkeypatch, payload, expected):
    import basemap_provider as module

    class Response(BytesIO):
        status = 200
        headers = Message()
    Response.headers["Content-Type"] = "application/x-protobuf"
    Response.headers["Content-Encoding"] = "gzip"
    opener = Mock()
    opener.open.return_value = Response(gzip.compress(payload))
    monkeypatch.setattr(module, "build_opener", lambda _handler: opener)
    body, status = Vietmap().fetch("/maps/tiles/fixture/5/25/15.pbf", KEY, "application/x-protobuf")
    assert status == expected
    assert body == (payload if expected == 200 else None)
    assert opener.open.call_args.args[0].full_url.startswith("https://maps.vietmap.vn/maps/tiles/")
