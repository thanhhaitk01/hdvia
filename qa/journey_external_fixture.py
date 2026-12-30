"""Loopback-only Flask fixture for the Journey external-data HTTP contract."""
import os
import secrets
import subprocess
from tempfile import TemporaryDirectory
from unittest.mock import patch

from werkzeug.serving import make_server


FIXTURE_ATTRIBUTION = "HDVIA QA fixture"


def weather_fixture(_lat, _lon, days):
    dates = [f"2035-06-{day:02}" for day in range(1, days + 1)]
    return {"ok": True, "attribution": FIXTURE_ATTRIBUTION,
            "data": {"daily": {"time": dates, "temperature_2m_max": [25] * days}}}


def geocode_fixture(name):
    return {"ok": True, "attribution": FIXTURE_ATTRIBUTION,
            "data": {"results": [{"name": name, "latitude": 16.0544, "longitude": 108.2022}]}}


def deny_outbound(*_args, **_kwargs):
    raise OSError("Journey QA fixture disallows outbound connections")


def main():
    port = int(os.environ.get("PORT", "8000"))
    with TemporaryDirectory(prefix="hdvia-journey-http-qa-") as runtime:
        env = {key: os.environ[key] for key in ("PATH", "LANG", "LC_ALL") if key in os.environ}
        env.update(
            HDVIA_RUNTIME_ROOT=runtime, HDVIA_SECRET_KEY=secrets.token_urlsafe(32),
            HDVIA_AUTOMATION_STOP="1", HDVIA_PRODUCTION_LEDGER_READ="0",
            HDVIA_FREE_ADVISORY_ENABLED="0", HDVIA_AI_AUTO_ENRICH="0",
            HDVIA_SMART_KNOWLEDGE="0", HDVIA_JOURNEY_DEEP_RESEARCH="0",
            HDVIA_ENABLE_LIVE_ROUTING="false", HDVIA_LIVE_WEATHER="false",
            HDVIA_LIVE_GEOCODING="false", HDVIA_JOURNEY_LIVE_FUSION="false",
        )
        if os.environ.get("HDVIA_QA_BIND_CHECKOUT") == "1":
            # Only the disposable loopback process carries this checkout ID.
            # Do not inherit a deployment identity or the runner environment.
            env["VERCEL_GIT_COMMIT_SHA"] = subprocess.check_output(
                ["git", "rev-parse", "--verify", "HEAD"], text=True, timeout=10
            ).strip()
        with (patch.dict(os.environ, env, clear=True),
              patch("socket.socket.connect", deny_outbound),
              patch("socket.socket.connect_ex", deny_outbound)):
            import app

            with (patch.object(app.OPEN_API_ADAPTER, "weather", weather_fixture),
                  patch.object(app.OPEN_API_ADAPTER, "geocode", geocode_fixture),
                  make_server("127.0.0.1", port, app.app, threaded=True) as server):
                server.serve_forever()


if __name__ == "__main__":
    main()
