"""Cooperative external-provider budget, scoped to an interactive analysis."""
from contextvars import ContextVar
from contextlib import contextmanager
from functools import wraps
import time
import math

_deadline = ContextVar('hdvia_provider_deadline', default=None)


def remaining():
    deadline = _deadline.get()
    return None if deadline is None else max(0.0, deadline - time.monotonic())


@contextmanager
def provider_budget(seconds):
    if type(seconds) not in (int, float) or not math.isfinite(seconds) or seconds <= 0:
        raise ValueError("Invalid provider time budget")
    end = time.monotonic() + seconds
    previous = _deadline.get()
    token = _deadline.set(end if previous is None else min(end, previous))
    try:
        yield
    finally:
        _deadline.reset(token)


def interactive_provider_budget(func):
    @wraps(func)
    def wrapped(*args, **kwargs):
        with provider_budget(20.0):
            return func(*args, **kwargs)
    return wrapped


def bounded_timeout(seconds):
    left = remaining()
    if left is None:
        return seconds
    if left <= 0.05:
        raise TimeoutError('External data budget exhausted')
    return min(seconds, left)


def can_wait(seconds):
    left = remaining()
    return left is None or left > seconds + 0.05


@contextmanager
def budget_lock(lock):
    left = remaining()
    acquired = lock.acquire() if left is None else lock.acquire(timeout=left)
    if not acquired:
        raise TimeoutError('External data lock budget exhausted')
    try:
        yield
    finally:
        lock.release()


def submit_with_budget(pool, func, *args, **kwargs):
    # Copy only the deadline, not mutable application/request context.
    deadline = _deadline.get()
    def run():
        token = _deadline.set(deadline)
        try:
            # A queued task may start after its caller has exhausted the budget.
            bounded_timeout(1.0)
            return func(*args, **kwargs)
        finally:
            _deadline.reset(token)
    return pool.submit(run)
