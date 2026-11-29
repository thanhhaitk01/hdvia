# HDVIA BETA 2.0 – Dashboard Warehouse Counters Patch

Purpose: make `/admin/kho-du-lieu` count the real committed HDVIA 2.0 warehouse state instead of only the small runtime SQLite seed.

Changed:
- `app.py`: dashboard counters merge SQLite runtime records with committed `data/warehouse/seed.json`, `seed_v2.json`, `auto_seed.json`, `khamphadisan_seed_2026.json`, and `media_index.json`.
- Stable IDs/fallback fingerprints are used to prevent double counting.
- Rejected/deleted/expired records are excluded.

No UI/template changes. No module changes.
