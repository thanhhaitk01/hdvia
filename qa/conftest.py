"""Standalone CI entry points run on import and have no pytest test functions.

Run them in their dedicated jobs with a disposable PostgreSQL service or a
pinned controller path. Their checks must never be counted as pytest passes.
"""
collect_ignore = [
    "map_quota_preview_candidate_test.py",
    "private_map_controller_plan_test.py",
]
