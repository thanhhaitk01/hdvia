# HDVIA BETA 2.0 — Vercel 404 Fix

## Root cause

The previous `vercel.json` rewrote every request:

`/(.*) -> /api/index.py`

HDVIA is a Flask application with `app.py` at the project root. Current Vercel Python/Flask support automatically detects the Flask app and routes requests to its Flask routes. The catch-all rewrite was therefore unnecessary and could send the browser request to the Python function path instead of the Flask application route `/`.

## Fix

- Removed the catch-all rewrite from `vercel.json`.
- Kept `app.py` as the canonical Flask entrypoint.
- Kept `api/index.py` for compatibility, but it is no longer used as a catch-all route.
- No HDVIA UI/module/data logic was changed.

## Expected routes

- `/` → HDVIA home
- `/login` → login
- `/register` → registration
- `/journey` → Journey AI (if authenticated as required by the app)
- `/health` → health
- `/api/hdvia/intelligence/health` → HDVIA 2.0 intelligence health

## Deployment

The repository root must contain `app.py`, `requirements.txt`, and the HDVIA source modules. Vercel should detect Flask automatically.
