"""Approved, metered external text enrichment for HDVIA."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import json
import os
import re
from typing import Iterable
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import ProxyHandler, Request, build_opener

from ai_spend import BudgetHold, MonthlySpend, Rates
from provider_budget import bounded_timeout, can_wait
from public_apis import NoRedirectPublicAPI

GEMINI = "https://generativelanguage.googleapis.com/v1beta"
MAX_RESPONSE_BYTES = 65_536
MODEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]*(?:/[A-Za-z0-9][A-Za-z0-9._:-]*)*")
PURPOSES = {"interactive", "knowledge_gap"}
APPROVAL_FIELDS = {
    "provider", "model", "response_model", "base_url", "review_until", "purposes",
    "max_input_tokens", "input_micros_per_million", "output_micros_per_million",
    "per_request_micros",
}


def _bounded(value, minimum, maximum):
    return type(value) is int and minimum <= value <= maximum


def _valid_model(model):
    return isinstance(model, str) and len(model) <= 100 and MODEL.fullmatch(model) is not None


def _valid_base(url):
    try:
        p = urlsplit(url)
        return (url == f"https://{p.hostname}{p.path}" and p.netloc == p.hostname
                and p.hostname is not None and re.fullmatch(
                    r"(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,63}", p.hostname
                ) is not None and not p.hostname.endswith((".internal", ".local", ".localhost"))
                and not p.query and not p.fragment
                and re.fullmatch(r"(?:/[A-Za-z0-9_-]+)*", p.path) is not None)
    except ValueError:
        return False


@dataclass(frozen=True)
class Approval:
    model: str
    response_model: str
    purposes: frozenset[str]
    max_input_tokens: int
    rates: Rates


@dataclass
class AIProvider:
    name: str
    base_url: str
    api_key_env: str
    model_env: str
    default_model: str = ""  # Kept for constructor compatibility. Never authorizes outbound use.
    enabled: bool = False
    timeout: int = 8

    def _approval(self):
        if os.getenv("HDVIA_AUTOMATION_STOP") != "0" or os.getenv("HDVIA_AI_OUTBOUND_ENABLED") != "1":
            raise BudgetHold("HOLD_AI_DISABLED")
        if os.getenv("VERCEL_ENV") != "production":
            raise BudgetHold("HOLD_AI_ENVIRONMENT")
        if not self.enabled or not os.getenv(self.api_key_env, "").strip():
            raise BudgetHold("HOLD_AI_CREDENTIAL_UNCONFIGURED")
        model = os.getenv(self.model_env, "").strip()
        try:
            config = json.loads(os.getenv("HDVIA_AI_APPROVAL", ""))
            now = datetime.now(timezone.utc)
            if (not isinstance(config, dict) or set(config) != APPROVAL_FIELDS
                    or config["provider"] != self.name or config["base_url"] != self.base_url
                    or not _valid_base(self.base_url) or not _valid_model(model)
                    or config["model"] != model or not _valid_model(config["response_model"])
                    or (self.name == "gemini" and (self.base_url != GEMINI or "/" in model or ":" in model))
                    or self.name not in {"gemini", "openai_compat"}):
                raise ValueError
            until = datetime.fromisoformat(config["review_until"])
            if until.tzinfo is None or not now < until <= now + timedelta(days=31):
                raise ValueError
            purposes = config["purposes"]
            if (not isinstance(purposes, list) or not purposes
                    or not all(isinstance(purpose, str) and purpose in PURPOSES for purpose in purposes)
                    or not _bounded(config["max_input_tokens"], 512, 8192)
                    or not all(_bounded(config[key], 0, 1_000_000_000) for key in
                               ("input_micros_per_million", "output_micros_per_million", "per_request_micros"))):
                raise ValueError
            rates = Rates(config["input_micros_per_million"], config["output_micros_per_million"],
                          config["per_request_micros"])
            return Approval(model, config["response_model"], frozenset(purposes), config["max_input_tokens"], rates)
        except (TypeError, ValueError):
            raise BudgetHold("HOLD_AI_MODEL_COST_APPROVAL") from None

    def status(self):
        configured = bool(os.getenv(self.api_key_env, "").strip())
        try:
            approval = self._approval()
            MonthlySpend.from_env()  # Configuration only. Active DB status is operator-only.
        except BudgetHold as exc:
            return {"name": self.name, "enabled": False, "configured": configured,
                    "model": "", "capabilities": [], "status": str(exc)}
        return {"name": self.name, "enabled": True, "configured": configured,
                "model": approval.model, "capabilities": sorted(approval.purposes),
                "status": "APPROVED_CONFIG_PRESENT"}

    def _body(self, approval, prompt, system, max_output_tokens, temperature):
        if self.name == "gemini":
            body = {"contents": [{"role": "user", "parts": [{"text": prompt}]}],
                    "generationConfig": {"temperature": temperature, "candidateCount": 1,
                                         "maxOutputTokens": max_output_tokens,
                                         "thinkingConfig": {"thinkingBudget": 0}}}
            if system:
                body["systemInstruction"] = {"parts": [{"text": system}]}
            return body
        messages = ([{"role": "system", "content": system}] if system else [])
        messages.append({"role": "user", "content": prompt})
        return {"model": approval.model, "messages": messages, "temperature": temperature,
                "n": 1, "store": False, "stream": False,
                "max_completion_tokens": max_output_tokens}

    def _send(self, body, model, timeout):
        key = os.environ[self.api_key_env].strip()
        headers = {"Accept": "application/json", "Content-Type": "application/json"}
        if self.name == "gemini":
            headers["X-Goog-Api-Key"] = key
            url = f"{self.base_url}/models/{model}:generateContent"
        else:
            headers["Authorization"] = f"Bearer {key}"
            url = f"{self.base_url}/chat/completions"
        request = Request(url, data=json.dumps(body, ensure_ascii=False).encode(), headers=headers, method="POST")
        with build_opener(ProxyHandler({}), NoRedirectPublicAPI()).open(request, timeout=timeout) as response:
            raw = response.read(MAX_RESPONSE_BYTES + 1)
        if len(raw) > MAX_RESPONSE_BYTES:
            raise ValueError("AI response exceeded the configured size")
        return json.loads(raw)

    def _usage(self, response, response_model):
        if self.name == "gemini":
            if response.get("modelVersion") != response_model:
                raise ValueError("Unapproved response model")
            usage = response["usageMetadata"]
            raw_input = usage["promptTokenCount"]
            raw_output = usage.get("candidatesTokenCount", 0)
            thoughts = usage.get("thoughtsTokenCount", 0)
            tools = usage.get("toolUsePromptTokenCount", 0)
            if not all(_bounded(value, 0, 10_000_000) for value in (raw_input, raw_output, thoughts, tools)):
                raise ValueError("Invalid Gemini usage fields")
            input_tokens, output_tokens = raw_input + tools, raw_output + thoughts
            total = usage["totalTokenCount"]
            review = bool(thoughts or tools)
        else:
            if response.get("model") != response_model:
                raise ValueError("Unapproved response model")
            usage = response["usage"]
            input_tokens, output_tokens = usage["prompt_tokens"], usage["completion_tokens"]
            total = usage["total_tokens"]
            review = False
        if (not _bounded(input_tokens, 1, 10_000_000) or not _bounded(output_tokens, 0, 10_000_000)
                or type(total) is not int or total != input_tokens + output_tokens):
            raise ValueError("Invalid billable usage")
        return (input_tokens, output_tokens), review

    def _text(self, response):
        if self.name == "gemini":
            candidates = response["candidates"]
            if len(candidates) != 1 or candidates[0]["finishReason"] != "STOP":
                return ""
            parts = candidates[0]["content"]["parts"]
            if not all(isinstance(part, dict) and set(part) == {"text"} and isinstance(part["text"], str)
                       for part in parts):
                return ""
            return "\n".join(part["text"] for part in parts)
        choices = response["choices"]
        if len(choices) != 1 or choices[0]["finish_reason"] != "stop":
            return ""
        message = choices[0]["message"]
        return message["content"] if not message.get("tool_calls") and not message.get("function_call") else ""

    def generate(self, prompt, *, system="", temperature=0.2, max_output_tokens=384,
                 request_timeout=None, purpose="interactive", consent=False):
        def hold(code, attempted=False, **details):
            return {"ok": False, "status": code, "provider": self.name, "attempted": attempted, **details}

        try:
            approval = self._approval()
            if purpose not in approval.purposes:
                return hold("HOLD_AI_PURPOSE_NOT_APPROVED")
            if consent is not True:
                return hold("HOLD_AI_DISCLOSURE_REQUIRED")
            if (not isinstance(prompt, str) or not prompt.strip() or not isinstance(system, str)
                    or len(prompt) > 2500 or len(system) > 1500):
                return hold("HOLD_AI_INPUT_LIMIT")
            # The approval also requires a reviewed tokenizer upper bound for this fixed
            # request shape. Reserve the entire approved input envelope.
            size = len(prompt.encode("utf-8")) + len(system.encode("utf-8")) + 512
            if size > approval.max_input_tokens or not _bounded(max_output_tokens, 1, 512):
                return hold("HOLD_AI_INPUT_LIMIT")
            if not can_wait(3):
                return hold("HOLD_AI_TIME_LIMIT")
            ledger = MonthlySpend.from_env()
            reservation = ledger.reserve(self.name, approval.model, approval.max_input_tokens,
                                         max_output_tokens, approval.rates)
        except BudgetHold as exc:
            return hold(str(exc))
        except UnicodeError:
            return hold("HOLD_AI_INPUT_LIMIT")
        try:
            timeout = bounded_timeout(min(self.timeout, request_timeout or self.timeout))
        except TimeoutError:
            # Keep the committed reservation when no provider ACK is available.
            return hold("HOLD_AI_TIME_LIMIT")
        try:
            response = self._send(self._body(approval, prompt, system, max_output_tokens, temperature),
                                  approval.model, timeout)
        except Exception as exc:
            try:
                ledger.settle(reservation)
            except BudgetHold as failure:
                return hold(str(failure), True)
            if isinstance(exc, HTTPError):
                exc.close()
                return hold("HOLD_AI_PROVIDER_HTTP", True, http_status=exc.code)
            return hold("HOLD_AI_PROVIDER_UNAVAILABLE", True)
        try:
            usage, review = self._usage(response, approval.response_model)
        except (AttributeError, KeyError, TypeError, ValueError):
            try:
                ledger.settle(reservation, review=True)
            except BudgetHold as exc:
                return hold(str(exc), True)
            return hold("HOLD_AI_USAGE_REVIEW_REQUIRED", True)
        try:
            accounted = ledger.settle(reservation, usage, review=review)
        except BudgetHold as exc:
            return hold(str(exc), True)
        if not accounted:
            return hold("HOLD_AI_USAGE_REVIEW_REQUIRED", True)
        try:
            text = self._text(response)
        except (AttributeError, IndexError, KeyError, TypeError):
            text = ""
        if not isinstance(text, str) or not 0 < len(text.strip()) <= 4096:
            return hold("HOLD_AI_PROVIDER_INCOMPLETE", True)
        return {"ok": True, "provider": self.name, "model": approval.model,
                "text": text, "attempted": True}

    def analyze_image(self, image_url, *, entity_name, context="", temperature=0.0):
        # Text-only approval cannot establish an upper cost bound for image tokens.
        return {"ok": False, "status": "HOLD_AI_VISION_UNMETERED", "provider": self.name}


class AIGateway:
    VERSION = "1.25-metered-outbound"

    def __init__(self, providers: Iterable[AIProvider]):
        self.providers = {p.name: p for p in providers}

    def status(self):
        return {"version": self.VERSION, "providers": [p.status() for p in self.providers.values()]}

    def verify_image(self, image_url, *, entity_name, context="", providers=None):
        return {"ok": False, "status": "HOLD_AI_VISION_UNMETERED", "attempts": []}

    def ask_cognitive(self, prompt, *, system, provider):
        # Current cognitive control permits this preview-only; local symbolic review remains available.
        p = self.providers.get(provider)
        if p is None:
            return {"ok": False, "status": "HOLD_AI_CREDENTIAL_UNCONFIGURED", "attempted": False}
        result = p.generate(prompt, system=system, temperature=0.0, max_output_tokens=256,
                            request_timeout=3.0, purpose="cognitive")
        return {key: result[key] for key in ("ok", "text", "status", "attempted") if key in result}

    def ask(self, prompt, *, system="", providers=None, purpose="interactive", consent=False):
        if purpose == "knowledge_gap" and consent is not True:
            return {"ok": False, "status": "HOLD_AI_DISCLOSURE_REQUIRED", "attempts": []}
        try:
            configured = json.loads(os.getenv("HDVIA_AI_APPROVAL", ""))
            selected = configured["provider"]
        except (ValueError, TypeError, KeyError):
            selected = None
        p = self.providers.get(selected) if isinstance(selected, str) else None
        # A caller may narrow the configured provider, never substitute another recipient.
        if p is None or (providers is not None and p.name not in providers):
            return {"ok": False, "status": "NO_PROVIDER_AVAILABLE", "attempts": []}
        result = p.generate(prompt, system=system, purpose=purpose, consent=consent)
        attempt = {"provider": p.name, "ok": result["ok"], "status": result.get("status", ""),
                   "sent": result["attempted"]}
        http_status = result.get("http_status")
        if type(http_status) is int and 100 <= http_status <= 599:
            attempt["http_status"] = http_status
        if result["ok"]:
            return {"ok": True, "result": {k: result[k] for k in ("provider", "model", "text")},
                    "attempts": [attempt]}
        return {"ok": False, "status": result["status"], "attempts": [attempt]}


def build_ai_gateway_from_env():
    providers = [AIProvider("gemini", GEMINI, "GEMINI_API_KEY", "HDVIA_GEMINI_MODEL", enabled=True)]
    compatible_base = os.getenv("HDVIA_OPENAI_COMPAT_BASE", "").strip().rstrip("/")
    if compatible_base:
        providers.append(AIProvider("openai_compat", compatible_base, "HDVIA_OPENAI_COMPAT_API_KEY",
                                    "HDVIA_OPENAI_COMPAT_MODEL", enabled=True))
    return AIGateway(providers)
