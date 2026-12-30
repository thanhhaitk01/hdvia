"""Aggregate fixed phase durations for a measured request."""
from contextlib import contextmanager
from contextvars import ContextVar
from functools import wraps
from time import perf_counter

_trace = ContextVar("hdvia_request_phase_timings", default=None)


@contextmanager
def trace_phases(timings):
    token = _trace.set(timings)
    try:
        yield
    finally:
        _trace.reset(token)


def timed_phase(label):
    def decorate(func):
        @wraps(func)
        def wrapped(*args, **kwargs):
            trace = _trace.get()
            if trace is None:
                return func(*args, **kwargs)
            started = perf_counter()
            try:
                return func(*args, **kwargs)
            finally:
                trace[label] = trace.get(label, 0.0) + (perf_counter() - started) * 1000
        return wrapped
    return decorate
