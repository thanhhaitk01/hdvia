"""HDVIA Language Interaction Engine.
Builds a governed, multilingual communication layer from conversation signals.

This is capability/knowledge learning, not base-model retraining. It detects
language, intent, audience, register and response strategy, then records only
normalized interaction signals so future cycles can improve routing and
communication policy without storing raw conversation text.
"""
from __future__ import annotations
import hashlib, json, re
import fcntl
import unicodedata
from answer_focus import normalized, request_phrase, prepared_phrase_matcher
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List

VERSION = "2.4.3"

LANGUAGE_PATTERNS = {
    "vi": ("đi", "của", "và", "cho", "tôi", "anh", "em", "xin", "cảm", "hỏi", "ở"),
    "en": ("the", "and", "for", "with", "please", "where", "what", "how", "thank"),
    "zh": ("的", "是", "我", "你", "请", "谢谢", "哪里"),
    "ja": ("です", "ます", "の", "は", "を", "ありがとう", "ください"),
    "ko": ("은", "는", "이", "가", "요", "감사", "어디"),
    "fr": ("le", "la", "les", "et", "pour", "merci", "où", "avec"),
    "de": ("der", "die", "das", "und", "für", "danke", "wo", "mit"),
}

INTENT_PATTERNS = {
    "GREETING": ("xin chào", "chào", "hello", "hi", "good morning", "good evening"),
    "THANKS": ("cảm ơn", "thanks", "thank you", "merci", "谢谢", "ありがとう"),
    "TRANSLATION": ("dịch", "translate", "translation", "nghĩa là gì"),
    "GUIDE_SCRIPT": ("thuyết minh", "guide script", "tour commentary"),
    "ITINERARY": ("lịch trình", "hành trình", "itinerary", "route", "đi đâu", "tham quan"),
    "FACT": ("là gì", "ở đâu", "khi nào", "why", "what", "where", "when", "history"),
    "WEATHER": ("thời tiết", "mưa", "gió", "weather", "rain", "storm"),
    "SAFETY": ("an toàn", "cảnh báo", "nguy hiểm", "safety", "warning"),
    "COMPLAINT": ("sai", "không đúng", "lỗi", "wrong", "incorrect", "problem"),
    "CLARIFICATION": ("ý anh là", "ý bạn là", "giải thích", "clarify", "what do you mean"),
}

AUDIENCE_HINTS = {
    "HDV": ("hdv", "hướng dẫn viên", "guide", "tour guide"),
    "TOURIST": ("du khách", "khách du lịch", "tourist", "traveler", "traveller", "guest"),
    "PARTNER": ("đối tác", "partner", "hotel", "restaurant", "travel agency"),
}

def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", str(text or "")).strip().casefold())

def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")

def _score(text: str, patterns: Iterable[str], *, accent_fallback: bool = False, prepared=None) -> int:
    """Count distinct complete lexical cues; CJK scripts are not whitespace delimited."""
    actual = prepared[0] if prepared else " " + normalized(text) + " "
    def matches(pattern):
        cue = normalized(pattern)
        if not cue:
            return False
        if re.search(r"[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]", cue):
            return cue in actual
        if accent_fallback:
            return prepared[1](pattern) if prepared else request_phrase(text, pattern)
        return " " + cue + " " in actual
    return sum(1 for pattern in dict.fromkeys(patterns) if matches(pattern))

class LanguageInteractionEngine:
    VERSION = VERSION

    def analyze(self, text: str, *, audience: str = "", preferred_language: str = "") -> Dict[str, Any]:
        raw = str(text or "")
        q = _norm(raw)
        prepared = (" " + normalized(q) + " ", prepared_phrase_matcher(q))
        def score(patterns, **options):
            return _score(q, patterns, prepared=prepared, **options)
        scores = {lang: score(pats) for lang, pats in LANGUAGE_PATTERNS.items()}
        # Kana and Hangul distinguish Japanese and Korean from shared Han.
        kana = bool(re.search(r"[\u3040-\u30ff]", raw))
        hangul = bool(re.search(r"[\uac00-\ud7af]", raw))
        han = bool(re.search(r"[\u3400-\u9fff]", raw))
        script_language = "ja" if kana and not hangul else "ko" if hangul and not kana else "zh" if han and not (kana or hangul) else None
        if script_language:
            scores[script_language] += 4
        preferred = _norm(preferred_language)
        if not script_language and not scores["vi"]:
            # Multiword tourism cues only: folding individual Vietnamese
            # words would collide with unrelated foreign-language tokens.
            cues = ("thuyết minh", "hướng dẫn viên", "lịch trình", "hành trình",
                    "thời tiết", "ở đâu", "là gì", "khách du lịch", "an toàn")
            scores["vi"] += score(cues, accent_fallback=True)
        language = preferred if preferred in LANGUAGE_PATTERNS else script_language or max(scores, key=scores.get)
        if not raw.strip() or max(scores.values(), default=0) == 0:
            language = preferred if preferred in LANGUAGE_PATTERNS else "vi"
        # Use shared Vietnamese request cues only for Vietnamese input.
        if language == "vi":
            intent_scores = {k: score(v, accent_fallback=True) for k, v in INTENT_PATTERNS.items()}
        else:
            intent_scores = {k: score(v) for k, v in INTENT_PATTERNS.items()}
        # A greeting is often only an opener; route by the substantive request when present.
        substantive = {k: v for k, v in intent_scores.items() if k not in {"GREETING", "THANKS"}}
        if max(substantive.values(), default=0):
            intent = max(substantive, key=substantive.get)
        else:
            intent = max(intent_scores, key=intent_scores.get) if max(intent_scores.values(), default=0) else "GENERAL"
        audience_scores = {k: score(v, accent_fallback=language == "vi") for k, v in AUDIENCE_HINTS.items()}
        inferred_audience = max(audience_scores, key=audience_scores.get) if max(audience_scores.values(), default=0) else (audience or "GENERAL")
        register = "FORMAL" if score(("kính", "thưa", "please", "could you", "xin vui lòng"), accent_fallback=language == "vi") else "FRIENDLY" if score(("anh", "em", "bạn", "hi", "hello", "chào"), accent_fallback=language == "vi") else "NEUTRAL"
        strategy = self.response_strategy(language, intent, inferred_audience, register)
        strategy["guide_script_requested"] = bool(intent_scores["GUIDE_SCRIPT"])
        if strategy["guide_script_requested"]:
            from guide_structure import guide_request_profile
            strategy["guide_delivery_request"]=guide_request_profile(raw)
        return {
            "version": VERSION,
            "language": language,
            "language_confidence": round(min(1.0, 0.35 + 0.15 * max(scores.values(), default=0)), 3),
            "intent": intent,
            "intent_candidates": [k for k, count in intent_scores.items() if count and k not in {"GREETING", "THANKS"}],
            "audience": inferred_audience,
            "register": register,
            "response_strategy": strategy,
            "multilingual": language != "vi",
            "scores": scores,
            "privacy_policy": "STORE_NORMALIZED_SIGNALS_ONLY",
        }

    def response_strategy(self, language: str, intent: str, audience: str, register: str) -> Dict[str, Any]:
        direct = intent in {"GREETING", "THANKS", "CLARIFICATION"}
        return {
            "answer_language": language,
            "preserve_user_language": True,
            "lead_with_answer": direct or intent in {"FACT", "WEATHER", "SAFETY"},
            "explain_terms_in_context": audience in {"TOURIST", "GENERAL"},
            "tourism_register": "guide-friendly" if audience == "HDV" else "guest-friendly",
            "avoid_unnecessary_translation": True,
            "guide_script_requested": intent == "GUIDE_SCRIPT",
            "switch_language_only_on_signal": True,
            "register": register,
            # Fixed 1.0 direct-chat convention. Audience hints may affect
            # content, not forms of address. Requested scripts are separate.
            "direct_chat_address": {"user": "Bạn", "assistant": "HDVIA"} if language == "vi" else None,
            "personalized_address": False,
        }

    def learning_signal(self, analysis: Dict[str, Any], *, outcome: str, corrected: bool = False) -> Dict[str, Any]:
        outcome = _norm(outcome)
        label = "SUCCESS"
        if corrected or outcome in {"failed", "incorrect", "unsatisfied", "unresolved"}:
            label = "IMPROVE"
        elif outcome in {"partial", "clarified"}:
            label = "REFINE"
        return {
            "signal_id": "ls:" + hashlib.sha256(
                f"{analysis.get('language')}|{analysis.get('intent')}|{analysis.get('audience')}|{label}".encode()
            ).hexdigest()[:20],
            "language": analysis.get("language", "vi"),
            "intent": analysis.get("intent", "GENERAL"),
            "audience": analysis.get("audience", "GENERAL"),
            "register": analysis.get("register", "NEUTRAL"),
            "outcome": label,
            "created_at": _now(),
            "raw_text_retained": False,
        }

    def record_learning_signal(self, root: Path, signal: Dict[str, Any]) -> Dict[str, Any]:
        path = Path(root) / "data" / "warehouse" / "language_learning_memory.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        existing = set()
        with path.open("a+", encoding="utf-8") as fh:
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
            fh.seek(0)
            for line in fh:
                try:
                    existing.add(json.loads(line).get("signal_id"))
                except (ValueError, AttributeError):
                    pass
            if signal.get("signal_id") not in existing:
                fh.write(json.dumps(signal, ensure_ascii=False) + "\n")
        return {"ok": True, "recorded": signal.get("signal_id") not in existing, "path": str(path), "policy": "NORMALIZED_ONLY"}

    def improvement_plan(self, signals: Iterable[Dict[str, Any]]) -> Dict[str, Any]:
        rows = list(signals)
        improve = [x for x in rows if x.get("outcome") == "IMPROVE"]
        by_lang: Dict[str, int] = {}
        by_intent: Dict[str, int] = {}
        for x in improve:
            by_lang[x.get("language", "vi")] = by_lang.get(x.get("language", "vi"), 0) + 1
            by_intent[x.get("intent", "GENERAL")] = by_intent.get(x.get("intent", "GENERAL"), 0) + 1
        return {
            "version": VERSION,
            "signals": len(rows),
            "improvement_signals": len(improve),
            "priority_languages": sorted(by_lang, key=by_lang.get, reverse=True),
            "priority_intents": sorted(by_intent, key=by_intent.get, reverse=True),
            "next_action": "REFINE_RESPONSE_POLICY" if improve else "CONTINUE_OBSERVATION",
            "model_retraining": False,
        }
