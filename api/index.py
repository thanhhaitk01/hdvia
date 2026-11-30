"""Vercel entrypoint for HDVIA BETA 2.4.1."""

Keeps the application source in the project root while exposing a stable
serverless Python Function entrypoint for Vercel.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from app import app  # noqa: E402,F401

# Vercel discovers the Flask WSGI application from this module.
