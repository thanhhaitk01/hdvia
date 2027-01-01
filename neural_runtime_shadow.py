"""Fail-open, opt-in, sampled review of the existing screened chat response.

Private checkpoint paths/pins come from operator configuration, never requests.
The module records only technical counts; it does not retain questions, answers,
user identifiers, source URLs, predictions or modify the user response.
"""
import copy
import json
import os
import secrets
import threading
import time

_TEXT = ("semantics", "context", "relations", "routing", "language")
_LOCK = threading.Lock()
_CACHE = None
_CACHE_KEY = None
_FAILED_UNTIL = 0.0

def _load(env):
    global _CACHE, _CACHE_KEY, _FAILED_UNTIL
    pack = env.get("HDVIA_NEURAL_PACK_SHA256", "")
    key = ("neon",pack) if pack else ("files", *tuple(env.get(n, "") for n in (
        "HDVIA_NEURAL_R8_PATH", "HDVIA_NEURAL_R9_PATH",
        "HDVIA_NEURAL_R8_SHA256", "HDVIA_NEURAL_R9_SHA256")))
    if not all(key):
        raise ValueError("Private checkpoint configuration missing")
    with _LOCK:
        if _CACHE_KEY != key:
            _CACHE = None
            _CACHE_KEY = key
            _FAILED_UNTIL = 0.0
        if _CACHE is not None:
            return _CACHE
        if time.monotonic() < _FAILED_UNTIL:
            raise RuntimeError("Private checkpoint load cooling down")
        try:
            if pack:
                from neural_runtime_pack import read_neon
                _CACHE = read_neon(pack)
            else:
                from hdvia_neural.iai_connection import open_session
                _CACHE = open_session(key[1], key[2], meta_sha256=key[3], four_sha256=key[4])
            return _CACHE
        except Exception:
            _FAILED_UNTIL = time.monotonic() + 60.0
            raise

def _emit(emit, receipt):
    try:
        emit("HDVIA_NEURAL_SHADOW " + json.dumps(receipt, separators=(",", ":")))
    except Exception:
        pass

def observe_screened(question, result, *, emit, env=None, draw=None, load=None):
    """Review an eligible screened text turn without affecting the response.

    Only a real modality input may exercise its corresponding head: a text
    turn cannot manufacture audio, image pixels, numeric forecast history,
    reviewed source candidates or browser measurements. Those remain untested
    here. All metacognition permissions default to False; it cannot publish.
    """
    env = os.environ if env is None else env
    if env.get("HDVIA_NEURAL_RUNTIME") != "shadow":
        return None
    try:
        percent = int(env.get("HDVIA_NEURAL_SAMPLE_PERCENT", "0"))
    except (ValueError, TypeError):
        return None
    if not 1 <= percent <= 5:
        return None
    try:
        if (draw or secrets.randbelow)(100) >= percent:
            return None
    except Exception:
        return None
    if not isinstance(question, str) or not question.strip() or len(question)>4096 or not isinstance(result, dict):
        return None
    started = time.monotonic()
    receipt = {"mode":"SHADOW_ONLY", "loaded":False, "completed":[], "failed":[],
               "not_applicable":["vision","audio","forecast","source","interface"],
               "response_changed":False,"acceptance_credit":False}
    try:
        session = (load or _load)(env)
        receipt["loaded"] = True
        for group in (*_TEXT, "metacognition"):
            try:
                inputs = {"text": question} if group in _TEXT else {
                    "question":question, "result":copy.deepcopy(result), "review":{}}
                out = session.review(group, **inputs)
                if any(out.get(k) is not False for k in (
                        "dispatch_authorized","publication_authorized",
                        "deployment_authorized","acceptance_credit","release_authorized")):
                    raise ValueError("Unexpected advisory authorization")
                receipt["completed"].append(group)
            except Exception:
                receipt["failed"].append(group)
    except Exception:
        receipt["failed"].append("checkpoint_load")
    receipt["elapsed_ms"] = round((time.monotonic()-started)*1000)
    _emit(emit, receipt)
    return receipt
