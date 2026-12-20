"""All providers and database records in this suite are synthetic."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import json
import logging
from pathlib import Path
from unittest.mock import Mock
from urllib.error import HTTPError

import pytest

import ai_gateway
from ai_gateway import build_ai_gateway_from_env
from ai_spend import BudgetHold, LIMIT, MonthlySpend, Rates
from test_knowledge_ledger_postgres import postgres_dsn  # noqa: F401


@pytest.fixture
def approved(monkeypatch):
    profile = {
        "provider": "gemini", "base_url": ai_gateway.GEMINI, "model": "fixture-model",
        "response_model": "fixture-model-version", "review_until":
        (datetime.now(timezone.utc) + timedelta(days=1)).isoformat(),
        "purposes": ["interactive", "knowledge_gap"], "max_input_tokens": 4096,
        "input_micros_per_million": 900, "output_micros_per_million": 1100,
        "per_request_micros": 0,
    }
    for env, value in {
        "VERCEL_ENV": "production", "HDVIA_AUTOMATION_STOP": "0", "HDVIA_AI_OUTBOUND_ENABLED": "1",
        "GEMINI_API_KEY": "synthetic-fixture-key", "HDVIA_GEMINI_MODEL": profile["model"],
        "HDVIA_OPENAI_COMPAT_BASE": "https://provider.invalid/v1",
        "HDVIA_OPENAI_COMPAT_API_KEY": "synthetic-other-key",
        "HDVIA_OPENAI_COMPAT_MODEL": "fixture-other-model",
        "HDVIA_AI_APPROVAL": json.dumps(profile),
    }.items():
        monkeypatch.setenv(env, value)
    ledger = Mock()
    ledger.settle.return_value = True
    monkeypatch.setattr(MonthlySpend, "from_env", lambda: ledger)
    return build_ai_gateway_from_env(), ledger, profile


def test_requires_consent_and_excludes_unapproved_provider(approved, monkeypatch):
    gateway, ledger, _ = approved
    network = Mock()
    monkeypatch.setattr(ai_gateway, "build_opener", network)
    assert gateway.ask("Fixture question")["status"] == "HOLD_AI_DISCLOSURE_REQUIRED"
    assert gateway.ask("Fixture question", consent=True, providers=["openai_compat"])["attempts"] == []
    monkeypatch.setenv("VERCEL_ENV", "preview")
    assert gateway.ask("Fixture question", consent=True)["status"] == "HOLD_AI_ENVIRONMENT"
    monkeypatch.setenv("VERCEL_ENV", "production")
    monkeypatch.setenv("HDVIA_GEMINI_MODEL", "fixture-unapproved")
    assert gateway.ask("Fixture question", consent=True)["status"] == "HOLD_AI_MODEL_COST_APPROVAL"
    ledger.reserve.assert_not_called()
    network.assert_not_called()


def test_only_one_request_and_no_raw_response(approved, monkeypatch):
    gateway, ledger, _ = approved
    result = {
        "modelVersion": "fixture-model-version",
        "candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": "Fixture answer"}]}}],
        "usageMetadata": {"promptTokenCount": 40, "candidatesTokenCount": 30, "totalTokenCount": 70},
    }
    opener = Mock()
    response = opener.open.return_value
    response.__enter__ = Mock(return_value=response)
    response.__exit__ = Mock(return_value=False)
    response.read.return_value = json.dumps(result).encode()
    monkeypatch.setattr(ai_gateway, "build_opener", lambda *_: opener)

    out = gateway.ask("Fixture question", consent=True)
    assert out["result"] == {"model": "fixture-model", "provider": "gemini", "text": "Fixture answer"}
    request = opener.open.call_args.args[0]
    assert request.full_url.endswith("/models/fixture-model:generateContent")
    assert "synthetic-fixture-key" not in request.full_url
    assert request.get_header("X-goog-api-key") == "synthetic-fixture-key"
    config = json.loads(request.data)["generationConfig"]
    assert config["maxOutputTokens"] == 384 and config["thinkingConfig"] == {"thinkingBudget": 0}
    ledger.reserve.assert_called_once()
    ledger.settle.assert_called_once_with(ledger.reserve.return_value, (40, 30), review=False)

    opener.reset_mock()
    error = HTTPError(request.full_url, 429, "fixture-secret-must-not-be-returned", {}, None)
    opener.open.side_effect = error
    out = gateway.ask("Another fixture", consent=True)
    assert out["status"] == "HOLD_AI_PROVIDER_HTTP"
    assert [a["provider"] for a in out["attempts"]] == ["gemini"]
    assert "fixture-secret" not in str(out)
    opener.open.assert_called_once()


def test_unavailable_shared_budget_denies_before_network(approved, monkeypatch):
    gateway, ledger, _ = approved
    ledger.reserve.side_effect = BudgetHold("HOLD_AI_BUDGET_UNAVAILABLE")
    network = Mock()
    monkeypatch.setattr(ai_gateway, "build_opener", network)
    assert gateway.ask("Fixture question", consent=True)["status"] == "HOLD_AI_BUDGET_UNAVAILABLE"
    network.assert_not_called()


def test_ai_requires_explicit_stop_clearance_even_with_approval(approved, monkeypatch):
    gateway, ledger, _ = approved
    network = Mock()
    monkeypatch.setattr(ai_gateway, "build_opener", network)
    monkeypatch.delenv("HDVIA_AUTOMATION_STOP")
    assert gateway.ask("Fixture question", consent=True)["status"] == "HOLD_AI_DISABLED"
    ledger.reserve.assert_not_called()
    network.assert_not_called()


def test_ai_budget_requires_verified_tls_and_dedicated_role(monkeypatch):
    import psycopg

    connect = Mock()
    monkeypatch.setattr(psycopg, "connect", connect)
    monkeypatch.setenv("VERCEL_ENV", "production")
    dedicated = "host=qa.invalid dbname=hdvia user=hdvia_ai_budget_runtime"
    for dsn in (dedicated, f"{dedicated} sslmode=require", f"{dedicated} hostaddr=192.0.2.2 sslmode=verify-full",
                "host=qa.invalid dbname=hdvia user=hdvia_runtime sslmode=verify-full"):
        monkeypatch.setenv("HDVIA_AI_BUDGET_DATABASE_URL", dsn)
        with pytest.raises(BudgetHold, match="HOLD_AI_BUDGET_CONFIGURATION"):
            MonthlySpend.from_env()
    dsn = f"{dedicated} sslmode=verify-full"
    monkeypatch.setenv("HDVIA_AI_BUDGET_DATABASE_URL", dsn)
    MonthlySpend.from_env().connect()
    connect.assert_called_once_with(dsn, connect_timeout=2)


def test_unsupported_usage_holds_without_refund(approved, monkeypatch):
    gateway, ledger, _ = approved
    provider = gateway.providers["gemini"]
    monkeypatch.setattr(provider, "_send", lambda *_: {"modelVersion": "fixture-other-model"})
    out = gateway.ask("Fixture question", consent=True)
    assert out["status"] == "HOLD_AI_USAGE_REVIEW_REQUIRED"
    ledger.settle.assert_called_once_with(ledger.reserve.return_value, review=True)


def test_queued_input_has_no_disclosure_and_relays_are_held(approved, monkeypatch):
    from external_gateway import ExternalDataGateway, ExternalGatewayError
    from external_world import build_external_world_from_env, ExternalAIOrchestrator
    from self_update_engine import SelfUpdateEngine

    gateway, ledger, _ = approved
    engine = SelfUpdateEngine(gateway)
    assert engine.enrich(question="Synthetic private queue row")["status"] == "HOLD_AI_DISCLOSURE_REQUIRED"
    monkeypatch.setenv("HDVIA_EXTERNAL_AI_BASE", "https://relay.invalid")
    legacy = build_external_world_from_env().get("external_ai")
    relay = ExternalAIOrchestrator({"external_ai": legacy})
    assert not legacy.status()["enabled"] and not legacy.connect()["ok"]
    assert relay.run("generate", {"fixture": "secret"})["status"] == "HOLD_AI_UNMETERED_RELAY"
    with pytest.raises(ExternalGatewayError, match="HOLD_AI_UNMETERED_ADAPTER"):
        ExternalDataGateway().gemini("Synthetic queued prompt")
    ledger.reserve.assert_not_called()


def test_ai_routes_require_consent_and_forward_only_the_submitted_fields(monkeypatch):
    import app as app_module

    gateway = Mock()
    gateway.ask.return_value = {"ok": True}
    discovery = Mock()
    discovery.discover.return_value = {"ok": True}
    monkeypatch.setenv("HDVIA_AUTOMATION_STOP", "0")
    monkeypatch.setattr(app_module, "current_user", lambda: {"id": "qa-fixture", "role": "USER"})
    monkeypatch.setattr(app_module, "effective_role", lambda user: user["role"])
    monkeypatch.setattr(app_module, "require_csrf", lambda: True)
    monkeypatch.setattr(app_module, "AI_CONNECT_RATE", {})
    monkeypatch.setattr(app_module, "ai_gateway", gateway)
    monkeypatch.setattr(app_module, "self_update_engine", discovery)
    payload = {"question": "Synthetic question", "place": "Synthetic place", "domain": "qa",
               "profile": {"token": "never forward"}, "journey": {"identity": "never forward"}}

    def submit(view, request_payload):
        with app_module.app.test_request_context(method="POST", json=request_payload):
            return app_module.app.make_response(view())

    denied = submit(app_module.ai_connect_ask, payload)
    assert denied.status_code == 400 and denied.json["status"] == "HOLD_AI_DISCLOSURE_REQUIRED"
    assert submit(app_module.ai_connect_knowledge_gap, payload).status_code == 400
    gateway.ask.assert_not_called()
    discovery.discover.assert_not_called()

    payload["external_ai_consent"] = True
    assert submit(app_module.ai_connect_ask, {**payload, "question": {"nested": "secret"}}).status_code == 400
    assert submit(app_module.ai_connect_ask, payload).status_code == 200
    assert gateway.ask.call_args.args == ("Synthetic question",)
    assert set(gateway.ask.call_args.kwargs) == {"consent", "system"}
    assert submit(app_module.ai_connect_knowledge_gap, payload).status_code == 200
    discovery.discover.assert_called_once_with("Synthetic question", place="Synthetic place",
                                               domain="qa", consent=True)


@pytest.fixture
def local_postgres(postgres_dsn):
    import psycopg
    from psycopg import sql
    from psycopg.conninfo import conninfo_to_dict, make_conninfo

    dsn = postgres_dsn
    parts = conninfo_to_dict(dsn)
    assert parts["dbname"].startswith("hdvia_qa_")
    migration = Path(__file__).resolve().parents[1] / "migrations" / "008_ai_spend_budget.sql"
    with psycopg.connect(dsn, autocommit=True) as connection:
        if not connection.execute("SELECT 1 FROM pg_roles WHERE rolname = 'hdvia_ai_budget_runtime'").fetchone():
            connection.execute("CREATE ROLE hdvia_ai_budget_runtime LOGIN NOINHERIT")
        if parts.get("password"):
            connection.execute(sql.SQL("ALTER ROLE hdvia_ai_budget_runtime PASSWORD {}").format(
                sql.Literal(parts["password"])))
        connection.execute("CREATE TABLE public.fixture_private (value text)")
        connection.execute(migration.read_text())
        connection.execute(migration.read_text())
    runtime = make_conninfo(dsn, user="hdvia_ai_budget_runtime")
    return MonthlySpend(lambda: psycopg.connect(runtime)), dsn


def test_postgres_reserves_a_shared_limit_and_keeps_uncertain_charges(local_postgres, caplog):
    import psycopg

    ledger, owner = local_postgres
    with ledger.connect() as c:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute("SELECT * FROM public.fixture_private")
    with ledger.connect() as c:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute("DELETE FROM hdvia_ai_budget.monthly")

    def reserve(i):
        try:
            # Reserve $3 per synthetic call, independent of model and process.
            return ledger.reserve("gemini" if i % 2 else "openai_compat", "fixture-model",
                                  4096, 384, Rates(0, 0, 3_000_000))
        except BudgetHold as exc:
            return str(exc)

    with caplog.at_level(logging.WARNING):
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(reserve, range(24)))
    assert results.count("HOLD_AI_MONTHLY_LIMIT") == 16
    assert {int(message.split("threshold_percent=")[1].split()[0])
            for message in caplog.messages if "threshold_percent=" in message} == {50, 75, 90}
    charged, confirmed, attempts, level, stopped = ledger.snapshot()[0]
    assert (charged, confirmed, attempts, level, stopped) == (24_000_000, 0, 8, 90, False)
    largest = next(reservation for reservation in results if not isinstance(reservation, str))
    assert ledger.settle(largest)
    with pytest.raises(BudgetHold, match="HOLD_AI_ACCOUNTING_UNCONFIRMED"):
        ledger.settle(largest, (20, 5))
    assert ledger.snapshot()[0][0] == 24_000_000 < LIMIT

    with psycopg.connect(owner) as c:
        c.execute("TRUNCATE hdvia_ai_budget.attempt, hdvia_ai_budget.monthly")
    rates = Rates(100_000_000, 100_000_000, 5)
    settled = ledger.reserve("gemini", "fixture", 4096, 384, rates)
    assert ledger.settle(settled, (20, 10))
    assert ledger.snapshot()[0][:2] == (3005, 3005)
    over = ledger.reserve("gemini", "fixture", 4096, 384, rates)
    assert not ledger.settle(over, (5000, 10))
    assert ledger.snapshot()[0][:2] == (504010, 504010)
    with pytest.raises(BudgetHold, match="HOLD_AI_USAGE_REVIEW_REQUIRED"):
        ledger.reserve("openai_compat", "fixture", 4096, 384, rates)
