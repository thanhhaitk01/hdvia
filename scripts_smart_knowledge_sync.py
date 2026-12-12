"""Bounded scheduled self-healing sync for HDVIA destination knowledge references."""
from __future__ import annotations
import argparse
import json
import os
from tempfile import NamedTemporaryFile
from datetime import datetime, timezone
from pathlib import Path
from destination_catalog import DESTINATIONS
from open_data_agent import DEFAULT_TARGETS
from smart_knowledge_acquisition import SmartKnowledgeAcquirer
from provider_budget import provider_budget, remaining

# Cooperative provider limits; no new source calls or increased retry budget.
BATCH_BUDGET_SECONDS=120.0
TARGET_BUDGET_SECONDS=30.0
SAVE_RESERVE_SECONDS = 5.0
MAX_ATTEMPTS = 3
RETRY_COOLDOWN_SECONDS = 24 * 60 * 60

def atomic_json(path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                prefix=f".{path.name}.", delete=False) as stream:
            tmp = Path(stream.name)
            json.dump(payload, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        tmp.replace(path)
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)


OUT=Path(__file__).resolve().parent / "data" / "warehouse" / "smart_knowledge_cache.json"
STATE=Path(__file__).resolve().parent / "data" / "acquisition" / "smart_sync_state.json"

def now(): return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00","Z")

def targets():
    out=[]; seen=set()
    for item in list(DESTINATIONS) + [{"name":x} for x in DEFAULT_TARGETS]:
        name=str(item.get("name") or "").strip()
        key=" ".join(name.lower().split())
        if name and key not in seen:
            seen.add(key); out.append(name)
    return out

def valid_checkpoint(state):
    if not isinstance(state, dict) or type(state.get("cursor")) is not int or state["cursor"] < 0:
        return False
    failures = state.get("failures", {})
    cooldown_until = state.get("cooldown_until", {})
    return (
        isinstance(failures, dict)
        and all(isinstance(name, str) and type(count) is int and 1 <= count <= MAX_ATTEMPTS
                for name, count in failures.items())
        and isinstance(cooldown_until, dict)
        and all(name in failures and failures[name] == MAX_ATTEMPTS
                and type(deadline) is int and deadline >= 0
                for name, deadline in cooldown_until.items())
        and type(state.get("retry_next", False)) is bool
        and (state.get("in_flight") is None or (isinstance(state["in_flight"], str)
                                                and state["in_flight"] in failures))
    )


def load_progress():
    cache = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    if OUT.exists() and (not isinstance(cache, dict) or not isinstance(cache.get("profiles"), dict)):
        raise ValueError("SMART_SYNC_INVALID_CACHE")
    if cache.get("publication_policy", "REFERENCE_ONLY") != "REFERENCE_ONLY":
        raise ValueError("SMART_SYNC_INVALID_PUBLICATION_POLICY")
    if "checkpoint" in cache:
        # The atomic cache is authoritative once it contains a checkpoint.
        state = cache["checkpoint"]
        if not valid_checkpoint(state):
            raise ValueError("SMART_SYNC_INVALID_CHECKPOINT")
        try:
            mirror = json.loads(STATE.read_text(encoding="utf-8"))
        except (FileNotFoundError, ValueError):
            mirror = None
        if mirror != state:
            atomic_json(STATE, state)
    elif STATE.exists():
        state = json.loads(STATE.read_text(encoding="utf-8"))
        if not valid_checkpoint(state):
            raise ValueError("SMART_SYNC_INVALID_CHECKPOINT")
        if not OUT.exists():
            raise ValueError("SMART_SYNC_CACHE_MISSING")
    else:
        state = {"cursor": 0}
    return cache.get("profiles", {}), state


def epoch_now():
    return int(datetime.now(timezone.utc).timestamp())


def release_cooled_failures(failures, cooldown_until, timestamp):
    # A bounded failure cycle is not permanent exclusion. Persist the cooldown
    # before making further provider calls; legacy exhausted entries cool first.
    for name, count in list(failures.items()):
        if count != MAX_ATTEMPTS:
            continue
        deadline = cooldown_until.setdefault(name, timestamp + RETRY_COOLDOWN_SECONDS)
        if timestamp >= deadline:
            del failures[name]
            del cooldown_until[name]


def would_lose_reference_data(previous, incoming):
    # Keep the complete previous record rather than combine mismatched
    # provenance from different acquisition runs. These are references, not
    # assertions of current provider availability.
    if not isinstance(previous, dict):
        return False
    for field in ("coordinates", "entity_resolution", "wikipedia", "osm",
                  "representative_image", "knowledge_blocks", "related_entities",
                  "web_sources", "sources", "source_assessments"):
        old, new = previous.get(field), incoming.get(field)
        if not old:
            continue
        if not new:
            return True
        if isinstance(old, list) and (not isinstance(new, list) or len(new) < len(old)):
            return True
        if isinstance(old, dict) and (not isinstance(new, dict) or
                                     any(value and not new.get(key)
                                         for key, value in old.items())):
            return True
    confidence_rank = {"LOW": 0, "MEDIUM": 1, "HIGH": 2}
    return confidence_rank.get(incoming.get("confidence"), -1) < confidence_rank.get(previous.get("confidence"), -1)


def plan_batch(names, cursor, failures, retry_next, limit):
    # Retry each queued target at most once per run, alternating with fresh
    # targets even when the configured batch size is one.
    fresh = [(names[i], (i + 1) % len(names))
             for i in ((cursor + offset) % len(names) for offset in range(len(names)))
             if names[i] not in failures]
    retries = [(name, None) for name, count in failures.items()
               if count < MAX_ATTEMPTS and name in names]
    batch = []
    while len(batch) < limit and (fresh or retries):
        use_retry = bool(retries) and (retry_next or not fresh)
        batch.append((retries if use_retry else fresh).pop(0))
        retry_next = not use_retry
    return batch


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=int(os.getenv("HDVIA_SMART_SYNC_BATCH", "4")))
    ap.add_argument("--reconcile-only", action="store_true")
    args = ap.parse_args()
    if args.reconcile_only:
        load_progress()
        return
    all_targets = targets()
    if not all_targets:
        raise ValueError("SMART_SYNC_EMPTY_TARGETS")
    limit = max(1, min(args.limit, len(all_targets)))
    profiles, state = load_progress()
    cursor = state["cursor"] % len(all_targets)
    failures = state.get("failures", {})
    cooldown_until = state.get("cooldown_until", {})
    release_cooled_failures(failures, cooldown_until, epoch_now())
    retry_next = state.get("retry_next", False)
    batch = plan_batch(all_targets, cursor, failures, retry_next, limit)
    names = [name for name, _ in batch]
    stats = {"requested": len(batch), "ok": 0, "errors": 0, "cursor": cursor,
             "targets": names, "error_details": [], "partial_profiles": 0,
             "budget_seconds": BATCH_BUDGET_SECONDS,
             "budget_mode": "COOPERATIVE_PROVIDER_DEADLINE"}
    attempted = 0
    interrupted = state.get("in_flight")
    if interrupted is not None:
        stats["resumed_interrupted_target"] = interrupted

    def save(in_flight=None):
        timestamp = now()
        checkpoint = {"version": "2.0.0", "cursor": cursor, "updated_at": timestamp,
                      "target_count": len(all_targets), "failures": failures,
                      "retry_next": retry_next, "in_flight": in_flight,
                      "cooldown_until": cooldown_until}
        stats.update(attempted=attempted, deferred=len(batch) - attempted,
                     next_cursor=cursor, deferred_targets=names[attempted:],
                     retry_pending=[name for name, count in failures.items() if count < MAX_ATTEMPTS],
                     retry_exhausted=[name for name, count in failures.items() if count == MAX_ATTEMPTS])
        payload = {"version": "2.0.0", "updated_at": timestamp, "profiles": profiles,
                   "last_run": stats, "publication_policy": "REFERENCE_ONLY",
                   "target_count": len(all_targets), "checkpoint": checkpoint}
        atomic_json(OUT, payload)
        atomic_json(STATE, checkpoint)

    with provider_budget(BATCH_BUDGET_SECONDS - SAVE_RESERVE_SECONDS):
        if batch:
            acq = SmartKnowledgeAcquirer()
            acq.adapter.live_image_vision = False
        for name, next_cursor in batch:
            if remaining() <= 1.0:
                break
            if next_cursor is not None:
                cursor = next_cursor
            retry_next = next_cursor is not None
            # Record the attempt before the provider call so a killed process
            # consumes an attempt and leaves enough state to resume safely.
            failures[name] = failures.pop(name, 0) + 1
            if failures[name] == MAX_ATTEMPTS:
                cooldown_until[name] = epoch_now() + RETRY_COOLDOWN_SECONDS
            save(in_flight=name)
            try:
                with provider_budget(TARGET_BUDGET_SECONDS):
                    result = acq.acquire(name, domains=["history", "culture", "food", "tourism"])
                    if remaining() <= 0.05:
                        raise TimeoutError("SMART_TARGET_BUDGET_EXHAUSTED")
                if not result.get("ok"):
                    raise ValueError("SMART_SYNC_ACQUISITION_FAILED")
                profile = result.get("profile")
                if not isinstance(profile, dict) or not any(profile.get(field) for field in
                        ("knowledge_blocks", "related_entities", "web_sources", "coordinates")):
                    raise ValueError("SMART_SYNC_EMPTY_PROFILE")
                key = " ".join(name.lower().split())
                if would_lose_reference_data(profiles.get(key), profile):
                    raise ValueError("SMART_SYNC_RETAIN_RICHER_PROFILE")
                profiles[key] = profile
                del failures[name]
                cooldown_until.pop(name, None)
                stats["ok"] += 1
                stats["partial_profiles"] += 1
            except Exception as exc:
                stats["errors"] += 1
                stats["error_details"].append({"target": name, "error": type(exc).__name__})
            attempted += 1
            save()
    if not attempted:
        save()
    print(json.dumps(stats, ensure_ascii=False))


if __name__ == "__main__":
    main()
