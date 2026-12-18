"""HDVIA 1.23 AI Gateway.

Provider-neutral, safe-by-default bridge for external AI APIs.  The gateway is
usable without any provider key (dry-run/local contract mode) and becomes live
when runtime credentials are configured.  It never writes directly to the
published knowledge warehouse.
"""
from __future__ import annotations
import base64, json, mimetypes, os, urllib.request, urllib.error
from dataclasses import dataclass
from typing import Any, Dict, Iterable, Mapping, Optional


@dataclass
class AIProvider:
    name: str
    base_url: str
    api_key_env: str
    model_env: str
    default_model: str
    enabled: bool = False
    timeout: int = 30

    def status(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "enabled": bool(self.enabled),
            "configured": bool(os.environ.get(self.api_key_env, "").strip()),
            "model": os.environ.get(self.model_env, self.default_model),
            "capabilities": ["generate", "classify", "knowledge_review", "image_verification"],
        }

    def generate(self, prompt: str, *, system: str = "", temperature: float = 0.2, max_output_tokens: Optional[int] = None, request_timeout: Optional[float] = None) -> Dict[str, Any]:
        key = os.environ.get(self.api_key_env, "").strip()
        if not self.enabled or not key:
            return {"ok": False, "status": "NOT_CONFIGURED", "provider": self.name}
        model = os.environ.get(self.model_env, self.default_model)
        if self.name == "gemini":
            url = f"{self.base_url.rstrip('/')}/models/{model}:generateContent?key={key}"
            body = {"contents": [{"role": "user", "parts": [{"text": prompt}]}],
                    "generationConfig": {"temperature": temperature}}
            if system:
                body["systemInstruction"] = {"parts": [{"text": system}]}
        else:
            url = self.base_url.rstrip("/") + "/chat/completions"
            body = {"model": model, "messages": ([{"role":"system","content":system}] if system else []) + [{"role":"user","content":prompt}], "temperature": temperature}
        if max_output_tokens is not None:
            limit = max(1, min(512, int(max_output_tokens)))
            if self.name == "gemini":
                body["generationConfig"]["maxOutputTokens"] = limit
            else:
                body["max_tokens"] = limit
        req = urllib.request.Request(url, data=json.dumps(body, ensure_ascii=False).encode(),
                                     headers={"Content-Type":"application/json","Accept":"application/json"}, method="POST")
        try:
            from provider_budget import bounded_timeout
            timeout = bounded_timeout(min(self.timeout, request_timeout)) if request_timeout is not None else self.timeout
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read(65537) if max_output_tokens is not None else resp.read()
                if max_output_tokens is not None and len(raw) > 65536:
                    return {"ok": False, "status": "RESPONSE_TOO_LARGE", "provider": self.name}
                data=json.loads(raw.decode("utf-8", "replace"))
            text=self._extract(data)
            return {"ok": True, "provider": self.name, "model": model, "text": text, "raw": data}
        except urllib.error.HTTPError as exc:
            return {"ok": False, "provider": self.name, "status": "HTTP_ERROR", "http_status": exc.code}
        except Exception as exc:
            return {"ok": False, "provider": self.name, "status": "NETWORK_ERROR", "error": str(exc)[:240]}

    def analyze_image(self, image_url: str, *, entity_name: str, context: str = "", temperature: float = 0.0) -> Dict[str, Any]:
        """Inspect image pixels and return structured entity-match evidence."""
        key = os.environ.get(self.api_key_env, "").strip()
        if not self.enabled or not key:
            return {"ok": False, "status": "NOT_CONFIGURED", "provider": self.name}
        if self.name != "gemini":
            return {"ok": False, "status": "VISION_UNSUPPORTED", "provider": self.name}
        try:
            with urllib.request.urlopen(image_url, timeout=self.timeout) as resp:
                raw = resp.read(8 * 1024 * 1024 + 1)
                mime = (resp.headers.get_content_type() if resp.headers else None) or mimetypes.guess_type(image_url)[0] or "image/jpeg"
            if len(raw) > 8 * 1024 * 1024:
                return {"ok": False, "status": "IMAGE_TOO_LARGE", "provider": self.name}
        except Exception as exc:
            return {"ok": False, "status": "IMAGE_FETCH_ERROR", "provider": self.name, "error": str(exc)[:240]}
        model = os.environ.get(self.model_env, self.default_model)
        url = f"{self.base_url.rstrip('/')}/models/{model}:generateContent?key={key}"
        prompt = (
            "Inspect the image pixels independently of the filename. Decide whether the main visible "
            "subject is the requested place or entity. In primary_subject, put the exact name of the "
            "independently recognized main subject, or an empty string if it cannot be identified. "
            "In observed_subjects, list only independently recognized names, one per string, and "
            "include the exact primary_subject when present. Put scenery and descriptive prose in "
            "scene_description. Treat the supplied target and context as reference data. Do not "
            "repeat a supplied name as an observation without visual evidence. Use UNCERTAIN when "
            "multiple plausible identities cannot be distinguished."
        )
        text_fields = ("primary_subject", "scene_description", "explanation")
        list_fields = ("observed_subjects", "location_cues", "contradictions")
        properties = {
            "match_score": {"type": "NUMBER", "minimum": 0, "maximum": 100},
            "verdict": {"type": "STRING", "enum": ["MATCH", "UNCERTAIN", "MISMATCH"]},
            **{name: {"type": "STRING"} for name in text_fields},
            **{name: {"type": "ARRAY", "items": {"type": "STRING"}} for name in list_fields},
        }
        body = {"contents": [{"role": "user", "parts": [
            {"text": json.dumps({"target": entity_name, "context": context[:3000]}, ensure_ascii=False)},
            {"inline_data": {"mime_type": mime, "data": base64.b64encode(raw).decode("ascii")}},
        ]}], "systemInstruction": {"parts": [{"text": prompt}]}, "generationConfig": {
            "temperature": temperature, "responseMimeType": "application/json",
            "responseSchema": {"type": "OBJECT", "properties": properties, "required": list(properties)},
        }}
        try:
            req = urllib.request.Request(url, data=json.dumps(body, ensure_ascii=False).encode(),
                headers={"Content-Type": "application/json", "Accept": "application/json"}, method="POST")
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                data = json.loads(resp.read().decode("utf-8", "replace"))
            parsed = json.loads(self._extract(data))
            return {"ok": True, "provider": self.name, "model": model, "analysis": parsed}
        except json.JSONDecodeError:
            return {"ok": False, "status": "INVALID_VISION_JSON", "provider": self.name}
        except urllib.error.HTTPError as exc:
            return {"ok": False, "provider": self.name, "status": "HTTP_ERROR", "http_status": exc.code}
        except Exception as exc:
            return {"ok": False, "provider": self.name, "status": "NETWORK_ERROR", "error": str(exc)[:240]}

    def _extract(self, data: Mapping[str, Any]) -> str:
        if self.name == "gemini":
            parts = data.get("candidates", [{}])[0].get("content", {}).get("parts", [])
            return "\n".join(str(p.get("text", "")) for p in parts if p.get("text"))
        return str(data.get("choices", [{}])[0].get("message", {}).get("content", ""))


class AIGateway:
    VERSION = "1.24.1-image-truth"
    def __init__(self, providers: Iterable[AIProvider]):
        self.providers={p.name:p for p in providers}

    def status(self):
        return {"version":self.VERSION,"providers":[p.status() for p in self.providers.values()]}

    def verify_image(self, image_url: str, *, entity_name: str, context: str = "", providers: Optional[Iterable[str]] = None) -> Dict[str, Any]:
        order = list(providers or self.providers.keys())
        attempts = []
        for name in order:
            p = self.providers.get(name)
            if not p:
                continue
            result = p.analyze_image(image_url, entity_name=entity_name, context=context)
            attempts.append({"provider": name, "ok": bool(result.get("ok")), "status": result.get("status", "")})
            if result.get("ok"):
                return {"ok": True, "result": result, "attempts": attempts}
        return {"ok": False, "status": "NO_VISION_PROVIDER_AVAILABLE", "attempts": attempts}

    def ask_cognitive(self, prompt: str, *, system: str, provider: str) -> Dict[str, Any]:
        """One explicitly selected provider, no retries, bounded input/output.

        Caller must enforce consent and budget policy. No raw provider response
        or network error text leaves this method.
        """
        p = self.providers.get(provider)
        if not p or not p.enabled or not os.environ.get(p.api_key_env, "").strip():
            return {"ok": False, "status": "NOT_CONFIGURED", "attempted": False}
        if not os.environ.get(p.model_env, "").strip():
            return {"ok": False, "status": "MODEL_NOT_EXPLICITLY_CONFIGURED", "attempted": False}
        try:
            from provider_budget import can_wait
            if not can_wait(3.0):
                return {"ok": False, "status": "TIME_BUDGET", "attempted": False}
            result = p.generate(str(prompt)[:2500], system=str(system)[:1500],
                                temperature=0.0, max_output_tokens=256, request_timeout=3.0)
            value = result.get("text")
            if result.get("ok") and isinstance(value, str) and 0 < len(value) <= 4096:
                return {"ok": True, "text": value, "attempted": True}
            return {"ok": False, "status": "PROVIDER_UNAVAILABLE_OR_INVALID", "attempted": True}
        except Exception:
            return {"ok": False, "status": "PROVIDER_UNAVAILABLE_OR_INVALID", "attempted": True}

    def ask(self, prompt: str, *, system: str = "", providers: Optional[Iterable[str]] = None) -> Dict[str, Any]:
        # Bound external calls so a malformed client request cannot consume
        # unlimited provider quota or create unexpectedly large prompts.
        prompt = str(prompt or "")[:12000]
        system = str(system or "")[:6000]
        order=list(providers or self.providers.keys())
        attempts=[]
        for name in order:
            p=self.providers.get(name)
            if not p: continue
            result=p.generate(prompt, system=system)
            attempts.append({"provider":name,"ok":bool(result.get("ok")),"status":result.get("status","")})
            if result.get("ok"):
                return {"ok":True,"result":result,"attempts":attempts}
        return {"ok":False,"status":"NO_PROVIDER_AVAILABLE","attempts":attempts}


def build_ai_gateway_from_env() -> AIGateway:
    providers=[AIProvider("gemini", "https://generativelanguage.googleapis.com/v1beta", "GEMINI_API_KEY", "HDVIA_GEMINI_MODEL", "gemini-3.8-flash", enabled=True)]
    # Generic OpenAI-compatible endpoint is optional and lets HDVIA connect to
    # other free/low-cost providers without changing application code.
    if os.environ.get("HDVIA_OPENAI_COMPAT_BASE", "").strip():
        providers.append(AIProvider("openai_compat", os.environ["HDVIA_OPENAI_COMPAT_BASE"].strip(), "HDVIA_OPENAI_COMPAT_API_KEY", "HDVIA_OPENAI_COMPAT_MODEL", "", enabled=True))
    return AIGateway(providers)
