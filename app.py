import math, os, sqlite3, uuid, json, re, time, urllib.parse, urllib.request, traceback, hmac, hashlib, threading
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo
from pathlib import Path
from functools import wraps
from secrets import token_urlsafe
from provider_budget import interactive_provider_budget, provider_budget
from flask import Flask, request, redirect, url_for, session, render_template, render_template_string, flash, send_from_directory, jsonify, has_request_context, g
from werkzeug.middleware.proxy_fix import ProxyFix
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from oauth import (init_oauth, provider_enabled, PROVIDERS, apple_origin_allowed,
                   clear_apple_flow, start_apple, apple_token, apple_profile)
from connect import init_connect_blueprint
from journey_engine import JourneyIntelligenceEngine
from journey_workspace_view import workspace_view
from journey_engine.engine import haversine_km
from destination_catalog import DESTINATIONS, BY_SLUG, BY_NAME
from media_defaults import media_for_slug
from media_warehouse import (
    _media_https_url, attribution_metadata_present, clean_artist, license_reuse_allowed, pixel_verification_passes,
    retained_image_reference_blocked,
)
from image_entity_resolution import VerifiedImageResolver
from smart_knowledge_acquisition import SmartKnowledgeAcquirer
from province_data import PROVINCES_CURRENT, PROVINCE_CATALOG_CURRENT, BY_PROVINCE_SLUG, resolve_province
from knowledge_layer import answer_from_knowledge, load_reference_warehouse, shared_knowledge_authority
from knowledge_access import community_posts
from conversation_engine import ConversationIntelligenceEngine, reuse_place_resolution
from chat_context import MAX_AGE as CHAT_CONTEXT_MAX_AGE, read_context, issue_context, contextualize, relevant_suggestions, answer_reliability_notice
from warehouse import COLLECTIONS, warehouse_schema, warehouse_seed, normalize_record
from warehouse_bootstrap import insert_missing_warehouse_records
from runtime_db_contract import RuntimeDatabaseHold, RuntimePostgresError, verify_runtime
from data_core import COLLECTIONS as CORE_COLLECTIONS, ID_FIELDS as CORE_ID_FIELDS, schema as core_schema, seed as core_seed, resolve_context, graph_integrity_report
from journey_data_fusion import JOURNEY_DATA_FUSION
from data_core_bridge import DataCoreBridge
from data_core_link_repair import should_skip_legacy_auto_knowledge, reconcile_auto_knowledge_links
from copilot import CopilotEngine
from agent import HDVIAAgent, ToolRegistry
from external_connect import ExternalConnectManager, DEFAULT_EXTERNAL_CONNECTORS
from external_world import build_external_world_from_env, SyncEngine, ExternalAIOrchestrator, AgentExecutor, AgentExecutionPolicy, ExternalWorldError
from public_apis import weather, geocode, air_quality, marine, search_place, route, wikipedia_search, wikidata_search, country
from place_intelligence import build_place_intelligence
from travel_intelligence_brain import build_travel_brain, VERSION as TRAVEL_BRAIN_VERSION
from open_api import OPEN_API_VERSION, OPEN_API_CATALOG, issue_key, hash_key, utcnow
from api_adapters import OPEN_API_ADAPTER, API_LAYER_VERSION
from entity_resolution import EntityResolver, canonical_place_key, deduplicate_places
from unified_destination_search import norm as search_norm, search_catalog
from entity_geography_guard import has_unqualified_person, non_geographic, known_person_name
from image_entity_resolution import VerifiedImageResolver
from knowledge_learning import KnowledgeLearningPipeline
from data_acquisition import candidate_from_web, google_cse_search, source_manifest
from tour_reference_store import persist_name_observations, list_name_observations
from tour_reference_review import suggest_existing_entity_matches
from ai_gateway import build_ai_gateway_from_env
from self_update_engine import SelfUpdateEngine
from tourism_depth_engine import enrich as enrich_tourism_depth
from organic_presence_engine import (canonical_url, destination_meta, province_meta, organization_schema, website_schema, place_schema, breadcrumb_schema, build_sitemap, robots_txt, public_base_url)
from hdvia2_intelligence import build_hdvia2_intelligence
from intelligence_orchestrator import IntelligenceOrchestrator
from entity_capability_engine import EntityCapabilityEngine
from entity_context_engine import EntityContextEngine
from relationship_intelligence_engine import RelationshipIntelligenceEngine
from temporal_entity_engine import TemporalEntityEngine
from journey_intelligence_2_4 import JourneyIntelligence24
from data_applicability_engine import DataApplicabilityEngine
from unified_tourism_intelligence_view import build_unified_view
from source_registry import list_sources as list_registered_sources, status as source_registry_status
from persistent_db import DatabaseConfigurationError, connect as persistent_db_connect, database_url
from github_actions_oidc import verify_weather_watch_oidc, verify_self_update_oidc
import hmac

BASE=os.path.dirname(__file__)
HDVIA_RELEASE_VERSION=Path(BASE,"VERSION").read_text(encoding="utf-8").strip()
# Vercel serverless filesystem is read-only outside /tmp.
RUNTIME_DIR=os.environ.get("HDVIA_RUNTIME_ROOT") or os.path.join('/tmp','hdvia')
DB=os.path.join(RUNTIME_DIR,'data','hdvia.db')
UPLOAD=os.path.join(RUNTIME_DIR,'private_uploads')
os.makedirs(os.path.dirname(DB),exist_ok=True); os.makedirs(UPLOAD,exist_ok=True)
app=Flask(__name__)
# The consent revision is independent of the deploy version. Keep historical receipts intact.
app.config["HDVIA_POLICY_VERSION"] = "HDVIA BETA 2.4.2"
# Only a checksum-pinned, separately reviewed release may be served.
app.config["HDVIA_MAP_RELEASE_SHA256"] = os.environ.get("HDVIA_MAP_RELEASE_SHA256", "")
app.config["HDVIA_MAP_TILE_RELEASE_SHA256"] = os.environ.get("HDVIA_MAP_TILE_RELEASE_SHA256", "")
app.config["HDVIA_ROUTE_REVIEW_SHA256"] = os.environ.get("HDVIA_ROUTE_REVIEW_SHA256", "")
app.config["HDVIA_BASEMAP_SHA256"] = os.environ.get("HDVIA_BASEMAP_SHA256", "")


def _active_basemap(pin):
    from basemap_provider import read_manifest

    hosts = {host.strip().lower() for host in os.environ.get("HDVIA_BASEMAP_HOSTS", "").split(",") if host.strip()}
    key = os.environ.get("HDVIA_PROTOMAPS_ORIGIN_TOKEN", "").strip()
    if (os.environ.get("HDVIA_BASEMAP_STOP") != "0" or not re.fullmatch(r"[A-Za-z0-9._~+/-]{1,256}={0,2}", key)
            or request.host.lower() not in hosts or pin != app.config["HDVIA_BASEMAP_SHA256"]):
        return None, None
    if not current_user():
        return None, None
    basemap = read_manifest(BASE, pin)
    if not basemap or os.environ.get("HDVIA_PROTOMAPS_ORIGIN") != f"https://{basemap.provider.host}":
        return None, None
    return basemap, key


@app.get("/api/v1/basemap/<pin>/status")
def basemap_status(pin):
    basemap, _ = _active_basemap(pin)
    return "", 204 if basemap else 404, {"Cache-Control": "no-store"}


@app.get("/api/v1/basemap/<pin>/style/<theme>")
def basemap_style(pin, theme):
    basemap, _ = _active_basemap(pin)
    if not basemap or theme not in ("light", "dark"):
        return "", 404, {"Cache-Control": "no-store"}
    return jsonify({"style": basemap.style(theme), "maxzoom": basemap.maxzoom}), 200, {"Cache-Control": "no-store"}


@app.get("/api/v1/basemap/<pin>/resources/<int:resource_id>/<path:suffix>", provide_automatic_options=False)
def basemap_resource(pin, resource_id, suffix):
    if request.method != "GET":
        return "", 405, {"Cache-Control": "no-store", "Allow": "GET"}
    basemap, key = _active_basemap(pin)
    if not basemap:
        return "", 404, {"Cache-Control": "no-store"}
    body, status, content_type = basemap.read(resource_id, suffix, key)
    return app.response_class(body or b"", status=status, mimetype=content_type or "text/plain",
                              headers={"Cache-Control": "no-store"})

@app.get("/api/v1/maps/reviewed-bundle")
def reviewed_map_bundle():
    from map_release import read_reviewed_bundle
    blob = read_reviewed_bundle(BASE, app.config["HDVIA_MAP_RELEASE_SHA256"])
    if blob is None:
        return jsonify({"error": "Bản đồ nền chưa được duyệt"}), 404, {"Cache-Control": "no-store"}
    return app.response_class(blob, mimetype="application/geo+json",
                              headers={"Cache-Control": "no-store"})

@app.get("/api/v1/maps/release-status")
def reviewed_map_status():
    from map_release import read_reviewed_bundle
    from map_tile_release import open_reviewed_pack

    tile_sha = app.config["HDVIA_MAP_TILE_RELEASE_SHA256"]
    sha = tile_sha or app.config["HDVIA_MAP_RELEASE_SHA256"]
    approved = False
    if sha and request.args.get("v") == sha:
        reader = open_reviewed_pack if tile_sha else read_reviewed_bundle
        approved = reader(BASE, sha) is not None
    return "", 204 if approved else 404, {"Cache-Control": "no-store"}

@app.get("/api/v1/maps/view/<int:z>/<int:x0>/<int:y0>/<int:x1>/<int:y1>")
def reviewed_map_view(z,x0,y0,x1,y1):
    from map_release import read_reviewed_view
    from map_tile_release import read_tile_view
    tile_sha=app.config["HDVIA_MAP_TILE_RELEASE_SHA256"]
    sha=tile_sha or app.config["HDVIA_MAP_RELEASE_SHA256"]
    headers={"Cache-Control":"no-store"}
    if not sha or request.args.get("v") != sha:
        return jsonify({"error":"Bản đồ nền chưa được duyệt hoặc phiên bản đã đổi"}),404,headers
    try:
        reader=read_tile_view if tile_sha else read_reviewed_view
        blob=reader(BASE,sha,z,x0,y0,x1,y1)
    except ValueError:
        return jsonify({"error":"Vùng bản đồ không hợp lệ"}),400,headers
    except OverflowError:
        return jsonify({"error":"Vùng bản đồ quá lớn; hãy phóng to"}),413,headers
    if blob is None:
        return jsonify({"error":"Bản đồ nền chưa được duyệt"}),404,headers
    return app.response_class(blob,mimetype="application/geo+json",headers=headers)

# Optional Google companion: independently reviewed, default off; no paid API calls.
app.config["HDVIA_GOOGLE_MAPS_REVIEWED"] = os.environ.get("HDVIA_GOOGLE_MAPS_REVIEWED", "") == "1"
app.config["HDVIA_GOOGLE_EMBED_KEY"] = os.environ.get("HDVIA_GOOGLE_EMBED_KEY", "").strip() if app.config["HDVIA_GOOGLE_MAPS_REVIEWED"] and os.environ.get("HDVIA_GOOGLE_EMBED_REVIEWED", "") == "1" else ""
# HDVIA 2.0 intelligence stack is additive and does not alter the approved UI.
hdvia2_intelligence = build_hdvia2_intelligence(BASE)
hdvia21_orchestrator = IntelligenceOrchestrator(BASE, runtime_root=os.environ.get("HDVIA_RUNTIME_ROOT") or RUNTIME_DIR)
research_review_lock = threading.Lock()
# Vercel terminates HTTPS/proxying before forwarding to Flask. Trust the standard
# forwarded host/proto headers so OAuth callback URLs use the public domain.
app.wsgi_app=ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)
app.secret_key=os.environ.get("HDVIA_SECRET_KEY", "change-me-in-production")
# Security invariant: production must never run with the development fallback.
if os.environ.get("VERCEL") and app.secret_key == "change-me-in-production":
    raise RuntimeError("HDVIA_SECRET_KEY must be configured in production")
# Unified HDVIA session: one authenticated browser session is shared by every module.
# The session is persistent across browser restarts for a bounded period; explicit
# logout remains the normal way to end it.
app.config.update(
    MAX_CONTENT_LENGTH=5*1024*1024,
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    PERMANENT_SESSION_LIFETIME=timedelta(days=30),
    SESSION_REFRESH_EACH_REQUEST=True,
    SESSION_COOKIE_PATH="/",
    SESSION_COOKIE_NAME="hdvia_session",
    SESSION_COOKIE_SECURE=bool(os.environ.get("VERCEL")) or os.environ.get("HDVIA_COOKIE_SECURE","0")=="1",
)
oauth=init_oauth(app)
init_connect_blueprint(app, provider_enabled)

JOURNEY_VIEW_TITLES = {"ask": "Hỏi AI HDVIA", "discover": "Khám phá", "narration": "Thuyết minh"}
ASSISTANT_PATH = "/tro-ly-huong-dan-vien"
ASSISTANT_MODES = {"auto", "journey", "ask", "discover", "narration"}
ASSISTANT_ENDPOINTS = {"journey", "guide_operations", "ai_assistant"}
PUBLIC_INDEX_PAGES = {
    "home", "about_hdvia", "public_information", "public_destination", "public_province",
    "design_preferences", "terms", "privacy", "data_policy", "data_deletion",
}

def csp_nonce():
    if "csp_nonce" not in g:
        g.csp_nonce = token_urlsafe(24)
    return g.csp_nonce


@app.after_request
def _response_hardening(response):
    timing = request.environ.get("hdvia.performance")
    if timing is not None:
        metrics = [f"app;dur={(time.perf_counter() - timing['start']) * 1000:.1f}"]
        if timing["db_connect_count"]:
            metrics.append(f"db_connect;dur={timing['db_connect_ms']:.1f}")
        if "db_sql_ms" in timing:
            metrics.append(f"db_sql;dur={timing['db_sql_ms']:.1f}")
        if "ai_ms" in timing:
            metrics.append(f"ai;dur={timing['ai_ms']:.1f}")
        # Fixed labels and numeric durations only; no identity, text or tokens.
        for phase in ("bootstrap", "db_open", "db_verify", "learning_probe",
                      "context", "analysis", "resolve", "recognition", "ledger",
                      "typed_read", "retrieval", "evidence_filter", "synthesis", "reference", "postprocess"):
            if phase + "_ms" in timing:
                metrics.append(f"{phase};dur={timing[phase + '_ms']:.1f}")
        response.headers.add("Server-Timing", ", ".join(metrics))
    # Beta deployments must not serve stale HTML/API from an intermediary cache.
    if response.content_type and (response.content_type.startswith("text/html") or response.content_type.startswith("application/json")):
        response.headers.setdefault("Cache-Control", "no-store, no-cache, must-revalidate, max-age=0")
        response.headers.setdefault("Pragma", "no-cache")
    if response.mimetype == "text/html" and request.endpoint not in PUBLIC_INDEX_PAGES:
        response.headers.setdefault("X-Robots-Tag", "noindex")
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    # Dictation is user-initiated and available only on the Journey page.
    journey_page = request.endpoint in ASSISTANT_ENDPOINTS
    microphone_policy = "microphone=(self)" if journey_page else "microphone=()"
    response.headers.setdefault("Permissions-Policy", "geolocation=(self), camera=(), " + microphone_policy)
    script_src = "script-src 'self'"
    if response.mimetype == "text/html" and request.endpoint != "offline_reader":
        script_src += f" 'nonce-{csp_nonce()}'"
    if journey_page:
        script_src += " 'wasm-unsafe-eval'"
    response.headers.setdefault("Content-Security-Policy", f"default-src 'self'; base-uri 'self'; frame-ancestors 'self'; object-src 'none'; {script_src}; script-src-attr 'none'; style-src 'self' 'unsafe-inline'; img-src 'self' data: https://images.unsplash.com https://commons.wikimedia.org https://*.wikimedia.org https://*.cloudimg.io; form-action 'self' https://accounts.google.com https://www.facebook.com https://appleid.apple.com https://oauth.zaloapp.com")
    if journey_page:
        # OCR workers and WASM stay on the HDVIA origin; no CDN or third-party upload.
        response.headers["Content-Security-Policy"] += "; worker-src 'self'; connect-src 'self'"
    # Worker scripts have their own CSP; the page policy alone is insufficient.
    if request.path in ("/static/ocr/v1/worker.min.js", "/static/ocr/v1/pdf/pdf.worker.mjs",
                        "/static/vendor/maplibre-5.24.2/maplibre-gl-csp-worker.js"):
        response.headers["Content-Security-Policy"] = "default-src 'none'; script-src 'self' 'wasm-unsafe-eval'; connect-src 'self'; worker-src 'self'"
    if journey_page and app.config["HDVIA_GOOGLE_EMBED_KEY"]:
        response.headers["Content-Security-Policy"] += "; frame-src 'self' https://www.google.com"
    return response
if os.environ.get("HDVIA_COOKIE_SECURE","0")=="1": app.config["SESSION_COOKIE_SECURE"]=True

PERMISSIONS={
"USER":{"profile.manage","journey.create","journey.read","journey.analyze","weather.read","destination.read","ai.assistant.use","ai.copilot.use","itinerary.optimize","knowledge.read"},
"GUIDE":{"profile.manage","journey.create","journey.read","journey.analyze","weather.read","destination.read","destination.intelligence","itinerary.optimize","ai.assistant.use","ai.copilot.use","knowledge.read","knowledge.write"},
"PARTNER":{"profile.manage","journey.read","destination.read"},
"ADMIN":{"*"},
"SUPER_ADMIN":{"*"}}

def now(): return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00","Z")
def db():
    timing = request.environ.get("hdvia.performance") if has_request_context() else None
    if has_request_context():
        checked = g.pop("runtime_db", None)
        if checked is not None:
            return checked
    started = time.perf_counter()
    opened = None
    try:
        connection = persistent_db_connect(DB)
        if getattr(connection, "backend", "sqlite") == "postgres":
            if timing is not None:
                opened = time.perf_counter()
            try:
                with connection.raw.transaction():
                    connection.raw.execute("""SET TRANSACTION READ ONLY;
                        SET LOCAL lock_timeout = '3s'; SET LOCAL statement_timeout = '5s'""")
                    verify_runtime(connection)
            except Exception:
                connection.close()
                raise
    except RuntimePostgresError:
        raise RuntimeDatabaseHold("HDVIA_DB_UNAVAILABLE") from None
    finally:
        if timing is not None:
            # Preserve the aggregate. The two sub-durations must not be added to it.
            finished = time.perf_counter()
            timing["db_connect_ms"] += (finished - started) * 1000
            until_open = finished if opened is None else opened
            timing["db_open_ms"] = timing.get("db_open_ms", 0.0) + (until_open - started) * 1000
            if opened is not None:
                timing["db_verify_ms"] = timing.get("db_verify_ms", 0.0) + (finished - opened) * 1000
            timing["db_connect_count"] += 1
    if timing is not None and hasattr(connection, "observe_sql"):
        def observe(milliseconds):
            timing["db_sql_ms"] = timing.get("db_sql_ms", 0.0) + milliseconds
        connection.observe_sql = observe
    return connection

def nearest_destination(lat, lon):
    """Return the nearest catalog destination using a lightweight haversine distance."""
    from math import radians, sin, cos, sqrt, atan2
    best=None; best_d=None
    for d in DESTINATIONS:
        try:
            dlat_value=float(d.get("lat"))
            dlon_value=float(d.get("lon"))
        except (TypeError, ValueError):
            continue
        dlat=radians(dlat_value-float(lat)); dlon=radians(dlon_value-float(lon))
        a=sin(dlat/2)**2+cos(radians(float(lat)))*cos(radians(float(d["lat"])))*sin(dlon/2)**2
        km=6371.0*2*atan2(sqrt(a),sqrt(max(0,1-a)))
        if best_d is None or km<best_d: best,best_d=d,km
    return best, best_d

@app.get("/api/v1/location-context")
def location_context():
    """Resolve browser-provided coordinates to the closest HDVIA destination.

    The browser decides whether location access is allowed. No coordinates are
    persisted by this endpoint. The response is intentionally small so the UI
    can use it to select a destination-themed background in a later release.
    """
    try:
        lat=float(request.args.get("lat")); lon=float(request.args.get("lon"))
        if not (-90<=lat<=90 and -180<=lon<=180): raise ValueError
    except Exception:
        return jsonify({"ok":False,"error":"Tọa độ không hợp lệ."}),400
    d,km=nearest_destination(lat,lon)
    if not d: return jsonify({"ok":False}),404
    return jsonify({"ok":True,"destination":d["name"],"slug":d["slug"],"region":d["region"],"distance_km":round(km,1)})

def init_db():
    """Local SQLite initialization. PostgreSQL is prepared by the owner CLI."""
    c = db()
    try:
        _init_db_on_connection(c)
    finally:
        c.close()


def _init_db_on_connection(c):
    if getattr(c, "backend", "sqlite") != "sqlite":
        raise RuntimeError("Use the PostgreSQL owner migration tool")
    from web_schema import backfill_identity_profiles, create_web_schema, seed_role_permissions

    create_web_schema(c, now=now)
    admin_email = os.environ.get("HDVIA_ADMIN_EMAIL", "").strip().lower()
    admin_password = os.environ.get("HDVIA_DEMO_ADMIN_PASSWORD", "").strip()
    if admin_email and admin_password:
        row = c.execute("SELECT id FROM users WHERE email=?", (admin_email,)).fetchone()
        if not row:
            c.execute("INSERT INTO users(name,phone,email,password_hash,role,trust_level,status,created_at) VALUES(?,?,?,?,?,?,?,?)",
                      ("HDVIA Super Admin", "0000000000", admin_email, generate_password_hash(admin_password),
                       "SUPER_ADMIN", "L4", "ACTIVE", now()))
    backfill_identity_profiles(c)
    seed_role_permissions(c)
    c.commit()


def _legacy_warehouse_bootstrap_reference(c, admin_id):
    """Retained historic import algorithm for source-level regression only.

    Clean 1.0 never invokes this path. The original historical release
    obligations remain intact; do not use this as an operational importer.
    """
    raise RuntimeError("Legacy warehouse import retired in clean 1.0")

    # Core identities take priority: an old legacy row must not suppress a
    # stable linked record. Do not overwrite user-entered data.
    if admin_id:
        core_seed_data = core_seed()
        for kind in CORE_COLLECTIONS:
            id_field = CORE_ID_FIELDS[kind]
            insert_missing_warehouse_records(
                c, kind=kind, id_field=id_field, records=core_seed_data.get(kind, []),
                admin_id=admin_id, now=now
            )
    # Bootstrap curated legacy records by contextual identity after the core.
    if admin_id:
        seed = warehouse_seed()
        legacy_identity_groups = {
            "destinations": (("slug",), ("destination_id",)),
            "knowledge": (("knowledge_id",), ("title", "place")),
            "guide_scripts": (("title", "place"),),
            "experiences": (("experience_id",), ("title", "place")),
            "media": (("media_id",),),
        }
        for kind in COLLECTIONS:
            groups = legacy_identity_groups.get(kind, (("id",),))
            insert_missing_warehouse_records(
                c, kind=kind, id_field=groups[0][0], identity_groups=groups,
                records=seed.get(kind, []), admin_id=admin_id, now=now,
                default_status="DRAFT"
            )
    # Additive autonomous knowledge/media bootstrap. Existing curated rows are never overwritten.
    # GitHub's continuous learning worker updates data/warehouse/auto_seed.json; Vercel
    # imports only missing stable IDs so new external evidence can reach the runtime warehouse.
    auto_seed_path = os.path.join(os.path.dirname(__file__), "data", "warehouse", "auto_seed.json")
    try:
        with open(auto_seed_path, "r", encoding="utf-8") as _af:
            auto_seed_data = json.load(_af)
    except (FileNotFoundError, json.JSONDecodeError):
        auto_seed_data = {}
    if admin_id and isinstance(auto_seed_data, dict):
        auto_legacy = auto_seed_data.get("legacy", {})
        auto_core = auto_seed_data.get("core", {})
        _core_knowledge_rows = auto_core.get("knowledge", []) if isinstance(auto_core.get("knowledge", []), list) else []
        _core_knowledge_ids = {str(x.get("knowledge_id")) for x in _core_knowledge_rows if x.get("knowledge_id")}
        for _kind in COLLECTIONS:
            groups = {
                "destinations": (("slug",), ("destination_id",)),
                "knowledge": (("knowledge_id",),),
                "guide_scripts": (("title", "place"),),
                "experiences": (("experience_id",),),
                "media": (("media_id",),),
            }.get(_kind, (("id",),))
            rows = auto_legacy.get(_kind, [])
            rows = [p for p in rows if isinstance(p, dict) and not
                    should_skip_legacy_auto_knowledge(_kind, str(p.get("knowledge_id") or ""), _core_knowledge_ids)] if isinstance(rows, list) else []
            insert_missing_warehouse_records(
                c, kind=_kind, id_field=groups[0][0], identity_groups=groups,
                records=rows, admin_id=admin_id, now=now
            )

        _core_destination_ids = {
            str(json.loads(r[0]).get("destination_id"))
            for r in c.execute("SELECT payload_json FROM warehouse_records WHERE kind='destinations'").fetchall()
            if json.loads(r[0]).get("destination_id")
        }
        _core_admin_ids = {
            str(json.loads(r[0]).get("admin_id"))
            for r in c.execute("SELECT payload_json FROM warehouse_records WHERE kind='administrative'").fetchall()
            if json.loads(r[0]).get("admin_id")
        }
        _core_destination_ids.update(
            str(x.get("destination_id")) for x in auto_core.get("destinations", [])
            if isinstance(x, dict) and x.get("destination_id")
        )
        _core_admin_ids.update(
            str(x.get("admin_id")) for x in auto_core.get("administrative", [])
            if isinstance(x, dict) and x.get("admin_id")
        )
        for _kind in CORE_COLLECTIONS:
            _id_field = {"administrative":"admin_id","destinations":"destination_id","knowledge":"knowledge_id","experiences":"experience_id","weather_risk":"risk_id","journeys":"journey_id","market":"market_id","lineage":"lineage_id"}[_kind]
            _existing_rows = c.execute("SELECT id,payload_json FROM warehouse_records WHERE kind=?", (_kind,)).fetchall()
            _existing_payloads = {}
            for _row in _existing_rows:
                _current = json.loads(_row["payload_json"])
                _current_id = str(_current.get(_id_field) or "")
                if _current_id:
                    _existing_payloads[_current_id] = (_row["id"], _current)
            _existing = set(_existing_payloads)
            _pending = []
            for _payload in auto_core.get(_kind, []) if isinstance(auto_core.get(_kind, []), list) else []:
                _rid = str(_payload.get(_id_field) or "")
                if not _rid:
                    continue
                if _rid in _existing:
                    # Repair only stale/missing foreign keys on generated knowledge.
                    # Existing content and valid canonical links remain untouched.
                    if _kind == "knowledge" and _rid.startswith("kn:auto:"):
                        _db_id, _current = _existing_payloads[_rid]
                        _reconciled = reconcile_auto_knowledge_links(
                            _current, _payload, _core_destination_ids, _core_admin_ids
                        )
                        if _reconciled != _current:
                            c.execute(
                                "UPDATE warehouse_records SET payload_json=?,updated_at=? WHERE id=?",
                                (json.dumps(_reconciled, ensure_ascii=False), now(), _db_id)
                            )
                            _existing_payloads[_rid] = (_db_id, _reconciled)
                    continue
                _pending.append((_kind, json.dumps(_payload, ensure_ascii=False), _payload.get("status", "ACTIVE"), admin_id, now(), now()))
                _existing.add(_rid)
                _existing_payloads[_rid] = (-1, _payload)
                if len(_pending) >= 100:
                    c.executemany("INSERT INTO warehouse_records(kind,payload_json,status,created_by,created_at,updated_at) VALUES(?,?,?,?,?,?)", _pending)
                    _pending = []
            if _pending:
                c.executemany("INSERT INTO warehouse_records(kind,payload_json,status,created_by,created_at,updated_at) VALUES(?,?,?,?,?,?)", _pending)


def notify(user_id, category, title, message, link="/tai-khoan"):
    """Create a durable in-app notification for a user."""
    c=db(); c.execute("INSERT INTO notifications(user_id,category,title,message,link,created_at) VALUES(?,?,?,?,?,?)",(int(user_id),category,title,message,link,now())); c.commit(); c.close()

def notification_unread_count(user_id):
    c=db(); n=c.execute("SELECT COUNT(*) FROM notifications WHERE user_id=? AND is_read=0",(int(user_id),)).fetchone()[0]; c.close(); return int(n)

def log(actor,action,target_type=None,target_id=None,detail=""):
    # A journey title, feedback or IP can contain personal information.
    minimal = target_type == "JOURNEY" or (target_type == "CONVERSATION" and action == "CHAT_MESSAGE")
    if minimal:
        target_id, detail = None, ""
    c=db(); c.execute("INSERT INTO audit_logs(actor_id,action,target_type,target_id,detail,ip,created_at) VALUES(?,?,?,?,?,?,?)",
                      (actor,action,target_type,target_id,detail,request.remote_addr if not minimal and request else "",now())); c.commit(); c.close()

def _user_snapshot(u):
    keys=("id", "name", "phone", "email", "role", "trust_level", "status", "session_version")
    return {k: u[k] for k in keys if k in u.keys()}

def effective_role(u):
    """Return the role actually usable by this account.

    Pending/rejected/suspended HDV or partner applications never inherit
    privileged permissions. The database is authoritative for verification;
    if the identity profile cannot be read, a non-admin privileged role is
    downgraded rather than trusted.
    """
    if not u: return None
    role=u["role"]
    if role in ("ADMIN","SUPER_ADMIN"): return role
    if role not in ("GUIDE","PARTNER"): return role
    try:
        c=db(); p=c.execute("SELECT account_type,verification_status FROM user_identity_profiles WHERE user_id=?",(u["id"],)).fetchone(); c.close()
        if not p or p["verification_status"] != "VERIFIED":
            return "USER"
        # The verified business identity must match the privileged system role.
        # A VERIFIED partner profile must never inherit GUIDE permissions, or vice versa.
        account_type=str(p["account_type"] or "").upper()
        if role == "GUIDE" and account_type != "GUIDE":
            return "USER"
        if role == "PARTNER" and account_type not in {"TOUR_OPERATOR","TRANSPORT","HOTEL","RESTAURANT","SHOPPING"}:
            return "USER"
        return role
    except Exception:
        # Never trust a privileged non-admin role when its verification state
        # cannot be confirmed from the authoritative store.
        return "USER"

def establish_session(u):
    """Establish the single HDVIA identity used by every module."""
    session.permanent = True
    session["journey_session_id"] = uuid.uuid4().hex
    session["uid"] = int(u["id"])
    session["session_version"] = int(u["session_version"] if "session_version" in u.keys() else 1)
    # Keep a small identity snapshot so a fresh serverless instance can still
    # recognize the authenticated browser before the backing DB is restored.
    session["user_snapshot"] = _user_snapshot(u)
    session.modified = True

def current_user(*, fresh=False):
    uid=session.get("uid")
    if not uid:return None
    # Reuse a DB-validated identity only within this exact request and only
    # for ordinary page reads or the conversation route. Never trust a cookie
    # snapshot or a process-wide identity cache. Mutation/admin routes keep
    # their existing fresh database checks.
    cache_allowed = (request.method in ("GET", "HEAD") and request.endpoint in {"home", "journey", "public_information", "public_destination", "public_province", "destinations", "profile"}) or request.endpoint == "conversation_api"
    cache_key = (uid, session.get("session_version", 1))
    cache_slot = "hdvia.request_identity"
    if cache_allowed and not fresh:
        cached = request.environ.get(cache_slot)
        if cached and cached[0] == cache_key:
            return cached[1]
    request.environ.pop(cache_slot, None)
    # Vercel may route consecutive requests to different serverless instances.
    # Re-open the persistent connection on every retry instead of treating a
    # transient PostgreSQL connection failure as an unauthenticated session.
    last_error=None
    for attempt in range(2):
        c=None
        try:
            c=db()
            u=c.execute("SELECT * FROM users WHERE id=?",(uid,)).fetchone()
            c.close()
            expected_version=int(session.get("session_version", 1))
            actual_version=int(u["session_version"] if "session_version" in u.keys() else 1) if u else 0
            if u and u["status"] == "ACTIVE" and actual_version == expected_version:
                snapshot = _user_snapshot(u)
                if session.get("user_snapshot") != snapshot:
                    session["user_snapshot"] = snapshot
                if cache_allowed:
                    request.environ[cache_slot] = (cache_key, u)
                return u
            print(
                f"HDVIA auth identity mismatch uid={uid} "
                f"found={bool(u)} status={u["status"] if u else "MISSING"} "
                f"session_version={expected_version} db_version={actual_version}",
                flush=True,
            )
            break
        except Exception as exc:
            last_error=exc
            try:
                if c: c.close()
            except Exception:
                pass
            if attempt == 0:
                time.sleep(0.05)
                continue
    # The persistent store is authoritative. A signed browser snapshot
    # must never become an authentication fallback on a serverless host.
    if last_error:
        app.logger.warning("HDVIA auth persistence lookup unavailable")
    session.pop("uid",None)
    session.pop("user_snapshot",None)
    session.modified=True
    return None

def login_required(f):
    @wraps(f)
    def w(*a,**kw):
        if not current_user():
            if request.endpoint in {"conversation_api", "journey_document_api", "save_narration"}:
                return jsonify({"ok": False, "error": "Phiên đăng nhập đã hết hiệu lực. Vui lòng đăng nhập lại."}), 401
            path, query = page_location()
            nxt = path + ("?" + urllib.parse.urlencode(query) if request.method == "GET" and query else "")
            return redirect(url_for("login", next=nxt))
        return f(*a,**kw)
    return w

def role_required(*roles):
    def deco(f):
        @wraps(f)
        def w(*a,**kw):
            u=current_user()
            if not u or effective_role(u) not in roles:
                if request.method == "GET" and wants_access_error_page():
                    return render_template("access_error.html", index_page=False, heading="Bạn không có quyền truy cập trang này."), 403
                return "403 Forbidden",403
            return f(*a,**kw)
        return w
    return deco

def wants_access_error_page():
    return (not request.path.startswith(("/api/", "/static/"))
            and request.accept_mimetypes.best_match(("text/html", "application/json")) == "text/html")

AI_CONNECT_RATE={}

def ai_connect_guard(f):
    """Authenticated, permissioned, bounded AI-provider access."""
    @wraps(f)
    def w(*a,**kw):
        u=current_user()
        if not u: return jsonify({"ok":False,"error":"Cần đăng nhập để dùng AI Connect."}),401
        # Match every other protected route: verification state in the identity
        # profile is authoritative, not the raw role snapshot on the user row.
        role=effective_role(u)
        p=PERMISSIONS.get(role,set())
        if "*" not in p and "ai.assistant.use" not in p: return jsonify({"ok":False,"error":"Bạn chưa có quyền dùng AI Connect."}),403
        if not require_csrf():
            return jsonify({"ok": False, "error": "Phiên bảo mật đã hết hạn."}), 400
        if os.environ.get("HDVIA_AUTOMATION_STOP", "0") != "0":
            return jsonify({"ok": False, "error": "Kết nối AI đang tạm dừng."}), 503
        key=f"{u['id']}:{request.remote_addr or 'unknown'}"
        now_ts=time.time(); bucket=AI_CONNECT_RATE.get(key,[]); bucket=[x for x in bucket if now_ts-x<60]
        if len(bucket)>=20: return jsonify({"ok":False,"error":"AI Connect đang giới hạn 20 yêu cầu/phút."}),429
        bucket.append(now_ts); AI_CONNECT_RATE[key]=bucket
        return f(*a,**kw)
    return w

def permission_required(permission):
    def deco(f):
        @wraps(f)
        def w(*a,**kw):
            u=current_user(); p=PERMISSIONS.get(effective_role(u),set()) if u else set()
            if not u:return redirect(url_for("login"))
            if "*" not in p and permission not in p:return "403 Forbidden",403
            return f(*a,**kw)
        return w
    return deco

def safe_next(n):
    """Return only a safe same-origin relative destination after auth."""
    if not n or not isinstance(n, str):
        return url_for("profile")
    n=n.strip()
    # Reject scheme-relative URLs, backslash-based browser normalization and
    # any absolute URL. Authentication redirects must remain same-origin.
    if not n.startswith("/") or n.startswith("//") or "\\" in n:
        return url_for("profile")
    parsed=urllib.parse.urlsplit(n)
    if parsed.scheme or parsed.netloc:
        return url_for("profile")
    segment = urllib.parse.unquote(parsed.path).split("/", 2)[1]
    if segment in {"login", "register", "logout", "dang-nhap", "dang-ky", "dang-xuat"}:
        return url_for("profile")
    return n

def auth_rate_limited(identity, ip, window_seconds=900, max_failures=8):
    c=db(); cutoff=(datetime.now(timezone.utc)-timedelta(seconds=window_seconds)).isoformat(timespec="seconds").replace("+00:00","Z")
    row=c.execute("SELECT COUNT(*) AS n FROM auth_attempts WHERE identity=? AND ip=? AND success=0 AND created_at>=?",(identity,ip,cutoff)).fetchone(); c.close()
    return int(row["n"]) >= max_failures

def record_auth_attempt(identity, ip, success):
    c=db(); c.execute("INSERT INTO auth_attempts(identity,ip,success,created_at) VALUES(?,?,?,?)",(identity,ip,1 if success else 0,now()))
    if success:
        c.execute("DELETE FROM auth_attempts WHERE identity=? AND ip=?",(identity,ip))
    c.commit(); c.close()

def public_base_url():
    """Return the public OAuth origin for the current HDVIA hostname.

    Both apex and www are first-class production hosts. The callback must use
    the same host that started OAuth so the browser session/state cookie remains
    on the same origin. A fixed HDVIA_PUBLIC_BASE_URL can still be used for
    non-production/local deployments.
    """
    host=request.host.split(":",1)[0].lower()
    allowed={h.strip().lower() for h in os.environ.get(
        "HDVIA_ALLOWED_HOSTS", "hdvia.vn,www.hdvia.vn"
    ).split(",") if h.strip()}
    if host in allowed:
        proto=request.headers.get("X-Forwarded-Proto", request.scheme).split(",",1)[0].strip()
        return f"{proto}://{host}"
    return os.environ.get("HDVIA_PUBLIC_BASE_URL", request.url_root.rstrip("/"))

def oauth_callback_url(provider):
    return f"{public_base_url()}/auth/{provider}/callback"

def enabled_sign_ins():
    return [provider for provider in PROVIDERS if provider_enabled(provider)
            and (provider != "apple" or apple_origin_allowed())]


def provider_profile(provider, token):
    client=oauth.create_client(provider)
    if provider == "apple":
        return apple_profile(token, client.client_id)
    if provider == "google":
        return {"id": token.get("userinfo",{}).get("sub"), "name": token.get("userinfo",{}).get("name"), "email": token.get("userinfo",{}).get("email"), "email_verified": token.get("userinfo",{}).get("email_verified",False)}
    if provider == "facebook":
        r=client.get("me", params={"fields":"id,name,email"}, token=token); r.raise_for_status(); return r.json()
    if provider == "zalo":
        r=client.get("me", params={"fields":"id,name,picture"}, token=token); r.raise_for_status(); return r.json()
    raise ValueError("Unsupported provider")

def _social_identity_exists(c, provider, pid):
    return c.execute("SELECT * FROM social_accounts WHERE provider=? AND provider_user_id=?", (provider, pid)).fetchone()

def link_social_account(user_id, provider, profile):
    """Attach an OAuth identity to an already authenticated HDVIA account."""
    pid=str(profile.get("id") or "").strip()
    if not pid:
        raise ValueError("Provider did not return a user id")
    email=(profile.get("email") or "").strip().lower()
    c=db(); existing=_social_identity_exists(c, provider, pid)
    if existing and int(existing["user_id"]) != int(user_id):
        c.close(); raise ValueError("Identity này đã được liên kết với tài khoản HDVIA khác.")
    if existing:
        c.execute("UPDATE social_accounts SET provider_email=?,last_login_at=? WHERE id=?", (email, now(), existing["id"]))
    else:
        c.execute("INSERT INTO social_accounts(user_id,provider,provider_user_id,provider_email,created_at,last_login_at) VALUES(?,?,?,?,?,?)", (user_id,provider,pid,email,now(),now()))
    c.commit(); c.close()
    log(user_id, "CONNECT_IDENTITY_LINKED", "SOCIAL_ACCOUNT", None, provider)
    return True

def unlink_social_account(user_id, provider):
    c=db(); row=c.execute("SELECT id FROM social_accounts WHERE user_id=? AND provider=?", (user_id, provider)).fetchone()
    if not row:
        c.close(); raise ValueError("Nhà cung cấp chưa được liên kết.")
    count=int(c.execute("SELECT COUNT(*) AS n FROM social_accounts WHERE user_id=?", (user_id,)).fetchone()["n"])
    pw=c.execute("SELECT password_hash FROM users WHERE id=?", (user_id,)).fetchone()["password_hash"]
    if count <= 1 and not pw:
        c.close(); raise ValueError("Không thể ngắt liên kết tài khoản đăng nhập cuối cùng.")
    c.execute("DELETE FROM social_accounts WHERE id=?", (row["id"],)); c.commit(); c.close()
    log(user_id, "CONNECT_IDENTITY_UNLINKED", "SOCIAL_ACCOUNT", None, provider)
    return True

def social_login(provider, profile):
    pid=str(profile.get("id") or "").strip();
    if not pid: raise ValueError("Provider did not return a user id")
    email=(profile.get("email") or "").strip().lower()
    name=(profile.get("name") or f"HDVIA {provider.title()} User").strip()
    c=db();
    if _permanent_ban_exists(c,email,"",provider,pid):
        c.close(); raise ValueError("Tài khoản này đã bị cấm vĩnh viễn khỏi HDVIA.")
    row=c.execute("SELECT user_id FROM social_accounts WHERE provider=? AND provider_user_id=?",(provider,pid)).fetchone()
    if row:
        uid=row["user_id"]
        existing=c.execute("SELECT status FROM users WHERE id=?",(uid,)).fetchone()
        if not existing or existing["status"] != "ACTIVE":
            c.close(); raise ValueError("Tài khoản liên kết không còn hoạt động.")
    else:
        # Never grant access to an existing account (especially a privileged
        # one) by matching an email claim. Link only from an authenticated account.
        if email and c.execute("SELECT id FROM users WHERE lower(email)=?",(email,)).fetchone():
            c.close(); raise ValueError("Email đã có tài khoản HDVIA. Hãy đăng nhập bằng phương thức hiện tại rồi kết nối tài khoản.")
        uid=None
        if uid is None:
            verified_email = provider == "google" and profile.get("email_verified") is True
            local_email=email if email and verified_email else f"{provider}_{pid}@social.hdvia.local"
            cur=c.execute("INSERT INTO users(name,phone,email,password_hash,role,trust_level,status,created_at) VALUES(?,?,?,?,?,?,?,?)",(name,"",local_email,"","USER","L1","ACTIVE",now())); uid=cur.lastrowid
            c.execute("INSERT INTO audit_logs(actor_id,action,target_type,target_id,detail,ip,created_at) VALUES(?,?,?,?,?,?,?)",(uid,"USER_REGISTERED_SOCIAL","USER",uid,provider,request.remote_addr if request else "",now()))
        c.execute("INSERT OR IGNORE INTO social_accounts(user_id,provider,provider_user_id,provider_email,created_at,last_login_at) VALUES(?,?,?,?,?,?)",(uid,provider,pid,email,now(),now()))
    c.execute("UPDATE social_accounts SET provider_email=?,last_login_at=? WHERE provider=? AND provider_user_id=?",(email,now(),provider,pid))
    if session.get("policies_accepted"):
        c.execute("UPDATE users SET terms_accepted_at=?, terms_version=? WHERE id=?",
                  (session.get("policies_accepted_at", now()), session.get("policies_version", "HDVIA BETA 2.0"), uid))
        # Use the same transaction: a second connection may not see the
        # uncommitted new user and can block on its foreign key.
        c.execute("INSERT INTO audit_logs(actor_id,action,target_type,target_id,detail,ip,created_at) VALUES(?,?,?,?,?,?,?)",
                  (uid,"POLICIES_ACCEPTED","USER",uid,session.get("policies_version","HDVIA BETA 2.0"),request.remote_addr or "",now()))
        session.pop("policies_accepted", None)
        session.pop("policies_accepted_at", None)
        session.pop("policies_version", None)
    c.commit(); c.close(); return uid

def _normalize_identity(value):
    return str(value or '').strip().lower()

def _permanent_ban_exists(c, email='', phone='', provider=None, provider_user_id=None):
    email=_normalize_identity(email); phone=_normalize_identity(phone)
    rows=c.execute("SELECT * FROM account_tombstones WHERE permanent_ban=1 AND (original_email=? OR original_phone=? OR (original_email='' AND original_phone=''))", (email, phone)).fetchall() if (email or phone) else []
    for row in rows:
        if email and _normalize_identity(row['original_email']) == email: return True
        if phone and _normalize_identity(row['original_phone']) == phone: return True
    if provider and provider_user_id:
        for row in c.execute("SELECT social_identities_json FROM account_tombstones WHERE permanent_ban=1").fetchall():
            try:
                ids=json.loads(row['social_identities_json'] or '[]')
                if any(x.get('provider')==provider and str(x.get('provider_user_id'))==str(provider_user_id) for x in ids): return True
            except Exception: pass
    return False

def _record_account_event(user_id, action, detail=''):
    try:
        c=db(); c.execute("INSERT INTO account_events(user_id,action,detail,created_at) VALUES(?,?,?,?)",(user_id,action,detail,now())); c.commit(); c.close()
    except Exception: pass

def _account_write_lock(connection):
    if getattr(connection, "backend", "sqlite") == "postgres":
        return " FOR UPDATE"
    connection.execute("BEGIN IMMEDIATE")
    return ""


class JourneyCleanupUnavailable(RuntimeError):
    pass


def _lock_journey_owner(c, user_id, version):
    # Serialize the final write with deletion, even if analysis started before logout.
    lock = _account_write_lock(c)
    return bool(c.execute("SELECT id FROM users WHERE id=? AND status='ACTIVE' AND session_version=?" + lock,
                          (user_id, version)).fetchone())


def _require_journey_cleanup(c):
    if getattr(c, "backend", "sqlite") == "postgres":
        # No DELETE grant to the web role. The separately installed trigger
        # owns the purge and must be enabled for ordinary transactions.
        ready = c.execute("""SELECT 1 FROM pg_catalog.pg_trigger t
            JOIN pg_catalog.pg_proc p ON t.tgfoid=p.oid
            WHERE t.tgrelid='public.users'::regclass AND t.tgenabled IN ('O','A')
              AND NOT t.tgisinternal AND t.tgname='hdvia_purge_self_deleted_journeys'
              AND t.tgtype=17 AND p.prosecdef AND p.pronamespace='public'::regnamespace
              AND p.proname='hdvia_purge_self_deleted_journeys'""").fetchone()
        if not ready:
            raise JourneyCleanupUnavailable()
        # Only a version whose confirmation screen describes history removal
        # can opt in. Transaction scope keeps old builds and rollback safe.
        c.execute("SELECT pg_catalog.set_config('hdvia.purge_self_journeys', 'v1', true)")


def _purge_personal_journeys(c, user_id):
    if getattr(c, "backend", "sqlite") == "sqlite":
        c.execute("DELETE FROM journey_feedback WHERE user_id=?", (user_id,))
        c.execute("DELETE FROM journeys WHERE user_id=?", (user_id,))
        c.execute("""UPDATE audit_logs SET detail='', ip='', target_id=NULL
                     WHERE actor_id=? AND (target_type='JOURNEY'
                     OR (target_type='CONVERSATION' AND action='CHAT_MESSAGE'))""", (user_id,))
    if c.execute("SELECT 1 FROM journeys WHERE user_id=? LIMIT 1", (user_id,)).fetchone():
        raise JourneyCleanupUnavailable()


def _prepare_account_ip_cleanup(c):
    # A previous release may coexist during rollout. A separate, explicit
    # opt-in on a new self-deletion transaction enables this narrow policy.
    if getattr(c, "backend", "sqlite") == "postgres":
        ready = c.execute("""SELECT count(*)=2 FROM pg_catalog.pg_trigger t
            JOIN pg_catalog.pg_proc p ON p.oid=t.tgfoid
            WHERE NOT t.tgisinternal AND t.tgenabled IN ('O','A')
              AND p.pronamespace='public'::regnamespace AND p.proname=t.tgname
              AND ((t.tgrelid='public.users'::regclass AND t.tgtype=17
                    AND t.tgname='hdvia_remove_self_account_ip' AND p.prosecdef)
               OR (t.tgrelid='public.audit_logs'::regclass AND t.tgtype=7
                    AND t.tgname='hdvia_omit_late_account_ip' AND NOT p.prosecdef))""").fetchone()
        if not ready or not ready[0]:
            raise JourneyCleanupUnavailable()
        c.execute("SELECT pg_catalog.set_config('hdvia.remove_self_account_ip', 'v1', true)")
    else:
        # SQLite already holds BEGIN IMMEDIATE. Persist the narrow guard for
        # late LOGOUT writes from other sessions even after a version rollback.
        c.execute("""CREATE TRIGGER IF NOT EXISTS hdvia_omit_late_account_ip
            AFTER INSERT ON audit_logs
            WHEN NEW.ip IS NOT NULL AND NEW.ip<>''
              AND NEW.action IN ('USER_REGISTERED_LOCAL','USER_REGISTERED_SOCIAL',
                                 'POLICIES_ACCEPTED','LOGIN','LOGIN_SOCIAL','LOGOUT')
              AND EXISTS (SELECT 1 FROM users u JOIN account_tombstones t ON u.id=t.user_id
                  WHERE u.id=NEW.actor_id AND u.status='DELETED' AND u.role NOT IN ('ADMIN','SUPER_ADMIN')
                    AND t.deleted_by=t.user_id AND t.deletion_type='SELF_DELETED' AND t.permanent_ban=0
                    AND CASE WHEN json_valid(t.original_profile_json)
                        THEN json_extract(t.original_profile_json,'$.account_audit_ip') END='omit-v1')
            BEGIN UPDATE audit_logs SET ip='' WHERE id=NEW.id; END""")


def _verify_account_ip_cleanup(c, user_id):
    match = """actor_id=? AND ip IS NOT NULL AND ip<>'' AND action IN
        ('USER_REGISTERED_LOCAL','USER_REGISTERED_SOCIAL','POLICIES_ACCEPTED',
         'LOGIN','LOGIN_SOCIAL','LOGOUT')"""
    if getattr(c, "backend", "sqlite") == "sqlite":
        c.execute("UPDATE audit_logs SET ip='' WHERE " + match, (user_id,))
    if c.execute("SELECT 1 FROM audit_logs WHERE " + match + " LIMIT 1", (user_id,)).fetchone():
        raise JourneyCleanupUnavailable()


def delete_account(user_id, deleted_by=None, permanent_ban=False, deletion_type='SELF_DELETED', *, admin_role=None):
    c = db()
    try:
        lock = _account_write_lock(c)
        u = c.execute("SELECT * FROM users WHERE id=?" + lock, (user_id,)).fetchone()
        if not u or u["status"] == "DELETED":
            return False
        if deletion_type == "ADMIN_DELETED" and (admin_role not in ("ADMIN", "SUPER_ADMIN")
                or (admin_role == "ADMIN" and u["role"] in ("ADMIN", "SUPER_ADMIN"))):
            raise PermissionError("Chỉ SUPER_ADMIN mới được xóa tài khoản quản trị.")
        if deletion_type == "SELF_DELETED":
            if deleted_by not in (None, user_id) or permanent_ban:
                raise PermissionError("Invalid self-deletion")
            deleted_by = user_id
            _require_journey_cleanup(c)
        remove_ip = (deletion_type == "SELF_DELETED" and u["role"] not in ("ADMIN", "SUPER_ADMIN")
                     and os.environ.get("HDVIA_SELF_DELETE_ACCOUNT_IP") == "1")
        if remove_ip:
            _prepare_account_ip_cleanup(c)
        _write_account_tombstone(c, u, deleted_by, permanent_ban, deletion_type, remove_ip=remove_ip)
        if deletion_type == "SELF_DELETED":
            _purge_personal_journeys(c, user_id)
            if remove_ip:
                _verify_account_ip_cleanup(c, user_id)
        c.execute("INSERT INTO account_events(user_id,action,detail,created_at) VALUES(?,?,?,?)",
                  (user_id, "ACCOUNT_DELETED", "PERMANENT_BAN" if permanent_ban else "REUSABLE", now()))
        c.commit()
    finally:
        c.close()
    return True


def _write_account_tombstone(c, u, deleted_by, permanent_ban, deletion_type, *, remove_ip=False):
    user_id = u["id"]
    personal = deletion_type == "SELF_DELETED"
    profiles, socials = {}, []
    if personal:
        # Self-removal has no permanent-ban matching requirement.
        name, phone, email = "", "", ""
        user_snapshot = {"id": user_id, "role": u["role"], "status": u["status"]}
        identity = c.execute("SELECT verification_status FROM user_identity_profiles WHERE user_id=?",
                             (user_id,)).fetchone()
        if identity:
            profiles["user_identity_profiles"] = {"verification_status": identity["verification_status"]}
    else:
        name, phone, email = u["name"], u["phone"], u["email"]
        for table in ("user_identity_profiles", "user_profile_metadata"):
            r = c.execute(f"SELECT * FROM {table} WHERE user_id=?", (user_id,)).fetchone()
            if r:
                profiles[table] = dict(r)
        socials = [dict(r) for r in c.execute(
            "SELECT provider,provider_user_id,provider_email,created_at,last_login_at FROM social_accounts WHERE user_id=?",
            (user_id,)).fetchall()]
        user_snapshot = dict(u)
        user_snapshot.pop("password_hash", None)
    tomb={"profile":profiles,"user":user_snapshot,"deleted_at":now()}
    if personal and remove_ip:
        tomb["account_audit_ip"] = "omit-v1"
    c.execute("INSERT INTO account_tombstones(user_id,original_name,original_phone,original_email,original_role,original_status,original_profile_json,social_identities_json,deletion_type,permanent_ban,deleted_at,deleted_by) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",(u['id'],name,phone,email,u['role'],u['status'],json.dumps(tomb,ensure_ascii=False),json.dumps(socials,ensure_ascii=False),deletion_type,1 if permanent_ban else 0,now(),deleted_by))
    # Keep the historical user row, but anonymize the live identity so the same
    # email/phone can register again unless this tombstone is permanently banned.
    suffix=uuid.uuid4().hex[:16]
    c.execute("DELETE FROM social_accounts WHERE user_id=?",(user_id,))
    c.execute("UPDATE users SET name=?,phone='',email=?,password_hash='',status='DELETED' WHERE id=?",("Đã xoá" if personal else f"Đã xoá – {u['name']}",f"deleted-{user_id}-{suffix}@deleted.hdvia.local",user_id))
    # The preceding account update serializes this deletion with report writes.
    c.execute("DELETE FROM private_system_reports WHERE user_id=?",(user_id,))
    c.execute("DELETE FROM narration_drafts WHERE user_id=?",(user_id,))
    from guide_card import CARD_PREFIX
    c.execute("UPDATE guide_applications SET card_image='' WHERE user_id=? AND card_image LIKE ?",
              (user_id, CARD_PREFIX + "%"))

def _check_registration_allowed(email='', phone='', provider=None, provider_user_id=None):
    c=db(); banned=_permanent_ban_exists(c,email,phone,provider,provider_user_id); c.close()
    return not banned

def csrf_token():
    # Authenticated forms use a deterministic per-user token derived from the
    # stable application secret. This prevents a normal session mutation (for
    # example immediately after registration) from invalidating the token that
    # was rendered on the verification form. Public registration still uses a
    # session token because there is no authenticated user yet.
    uid=session.get("uid")
    if uid:
        msg=f"hdvia-csrf:{int(uid)}".encode("utf-8")
        return hmac.new(app.secret_key.encode("utf-8"), msg, hashlib.sha256).hexdigest()
    token=session.get("csrf_token")
    if not token:
        token=uuid.uuid4().hex
        session["csrf_token"]=token
        session.modified=True
    return token

def require_csrf():
    supplied=request.form.get("csrf_token") or request.headers.get("X-CSRF-Token")
    if not supplied:
        return False
    uid=session.get("uid")
    if uid:
        msg=f"hdvia-csrf:{int(uid)}".encode("utf-8")
        expected=hmac.new(app.secret_key.encode("utf-8"), msg, hashlib.sha256).hexdigest()
    else:
        expected=session.get("csrf_token")
    return bool(expected and hmac.compare_digest(str(supplied), str(expected)))

def page_location():
    """Canonical UI path and unconsumed query pairs, including repeated values."""
    values = dict(request.view_args or {})
    query = list(request.args.items(multi=True))
    if request.endpoint == "journey" and values.get("unified"):
        return ASSISTANT_PATH, query
    if request.endpoint == "journey":
        view = values.get("view") or request.args.get("view")
        if view in JOURNEY_VIEW_TITLES:
            values["view"] = view
            query = [(key, value) for key, value in query if key != "view"]
    path = url_for(request.endpoint, **values) if request.endpoint else request.path
    return path, query

@app.context_processor
def inject():
    path, _ = page_location()
    user = current_user()
    return {"user":user,"version":f"HDVIA {HDVIA_RELEASE_VERSION}","csrf_token":csrf_token(),
            "page_path": path, "index_page": request.endpoint in PUBLIC_INDEX_PAGES, "csp_nonce": csp_nonce(),
            "assistant_path": ASSISTANT_PATH, "assistant_active": request.endpoint in ASSISTANT_ENDPOINTS,
            "offline_owner": offline_owner(user),
            "private_reports_enabled":os.environ.get("HDVIA_PRIVATE_REPORTS_ENABLED") == "1"}

def offline_owner(user):
    if not user:
        return ""
    scope = f"offline-library:{user['id']}:{session.get('session_version', 1)}"
    return hmac.new(app.secret_key.encode(), scope.encode(), hashlib.sha256).hexdigest()

@app.get("/api/v1/offline/owner")
def offline_owner_status():
    owner = offline_owner(current_user())
    return jsonify({"owner": owner}), 200 if owner else 401

@app.errorhandler(404)
def not_found(error):
    if wants_access_error_page():
        return render_template("access_error.html", index_page=False, heading="Không tìm thấy trang."), 404
    return error


@app.get("/doc-ngoai-tuyen")
def offline_reader():
    return send_from_directory(app.static_folder, "hdvia-offline-reader.html")

@app.get("/hdvia-offline-worker.js")
def offline_worker():
    response = send_from_directory(app.static_folder, "hdvia-offline-worker.js")
    response.headers["Cache-Control"] = "no-cache"
    return response

@app.get("/")
def home():
    user = current_user()
    permissions = PERMISSIONS.get(effective_role(user), set())
    allowed = bool(user and ("journey.analyze" in permissions or "*" in permissions))
    recent = None
    if allowed:
        # Preserve bookmarks containing an existing task. The root itself is
        # the same four entry points for guests and signed-in guides.
        if any(key in request.args for key in ("saved", "q", "mode", "view")):
            return redirect(ASSISTANT_PATH + "?" +
                            urllib.parse.urlencode(list(request.args.items(multi=True))))
        connection = db()
        try:
            recent = connection.execute(
                "SELECT id,title FROM journeys WHERE user_id=? ORDER BY id DESC LIMIT 1",
                (user["id"],),
            ).fetchone()
        finally:
            connection.close()
    response = app.make_response(render_template(
        "home.html", can_enter=allowed, recent_journey=recent,
        hdvia_trial=os.environ.get("VERCEL_ENV") == "preview",
    ))
    if user:
        response.headers["Cache-Control"] = "no-store"
    return response

@app.get("/thu-nghiem/tour")
def tour_trial():
    if os.environ.get("VERCEL_ENV") != "preview":
        return "404 Not Found", 404
    values = request.args.getlist("tre")
    if (set(request.args) - {"tre"} or len(values) > 1
            or (values and values[0] not in ("0", "15", "30"))):
        return "400 Bad Request", 400
    from journey_delay_view import preview_scenario
    card = preview_scenario()
    delay = int(values[0]) if values else 15
    case = next(c for c in card["cases"] if c["delay"] == delay)
    return render_template("tour_trial.html", cards=[card], delay=delay,
                           arrival=case["legs"][-1]["arrival"], index_page=False)


@app.get("/gioi-thieu")
def about_hdvia():
    return render_template("about.html")


@app.get("/tac-nghiep")
def guide_operations():
    user = current_user()
    permissions = PERMISSIONS.get(effective_role(user), set())
    if user and ("journey.analyze" in permissions or "*" in permissions):
        return journey()
    query = urllib.parse.urlencode(list(request.args.items(multi=True)))
    return render_template("operations.html", assistant_entry=ASSISTANT_PATH + ("?" + query if query else ""))

@app.get("/quy-chuan")
def design_preferences():
    return render_template("design_preferences.html")

@app.get("/robots.txt")
def robots():
    return robots_txt(), 200, {"Content-Type":"text/plain; charset=utf-8"}

@app.get("/sitemap.xml")
def sitemap():
    return build_sitemap(DESTINATIONS, PROVINCES_CURRENT), 200, {"Content-Type":"application/xml; charset=utf-8"}

@app.get("/thong-tin/tinh", defaults={"province_only": True})
@app.get("/thong-tin", defaults={"province_only": False})
def public_information(province_only=False):
    query = request.args.get("q", "").strip()[:120]
    show_all = request.args.get("all") == "1"
    destinations, provinces = DESTINATIONS[:4], PROVINCES_CURRENT
    if query:
        destination_hits, province_hits = search_catalog(query)
        destinations = [hit["record"] for hit in destination_hits]
        provinces = [hit["record"] for hit in province_hits]
    elif show_all:
        destinations = DESTINATIONS
    page = url_for("public_information", province_only=province_only)
    return render_template(
        "destinations.html", destinations=[] if province_only else destinations, provinces=provinces,
        query=query, show_all=show_all, public_information=True, province_only=province_only, information_path=page,
        seo={"title": "Thông tin du lịch Việt Nam | HDVIA",
             "description": "Thông tin điểm đến, tỉnh thành, văn hóa và du lịch Việt Nam được tổ chức bởi HDVIA.",
             "canonical": canonical_url(page), "og_type": "website",
             "og_image": canonical_url("/static/assets/hdvia-logo.png")},
    )

@app.get("/thong-tin/<slug>")
def public_destination(slug):
    d=BY_SLUG.get(slug)
    if not d: return "404 Not Found",404
    seo=destination_meta(d)
    schemas=[organization_schema(), website_schema(), place_schema(d), breadcrumb_schema([("Trang chủ", "/"),("Thông tin du lịch", "/thong-tin"),(d["name"], f"/thong-tin/{d["slug"]}")])]
    return render_template("organic_destination.html", destination=d, seo=seo, schemas=schemas)

@app.get("/thong-tin/tinh/<slug>")
def public_province(slug):
    p=resolve_province(slug)
    if not p: return "404 Not Found",404
    seo=province_meta(p)
    schemas=[organization_schema(), website_schema(), breadcrumb_schema([("Trang chủ", "/"),("Thông tin du lịch", "/thong-tin"),(p["name"], f"/thong-tin/tinh/{p["slug"]}")])]
    return render_template("organic_province.html", province=p, seo=seo, schemas=schemas)

@app.get("/seo/health")
def seo_health():
    return jsonify({"ok":True,"version":f"HDVIA {HDVIA_RELEASE_VERSION}","base_url":public_base_url(),"destination_pages":len(DESTINATIONS),"province_pages":len(PROVINCES_CURRENT),"sitemap":"/sitemap.xml","robots":"/robots.txt"})


@app.get("/destinations")
def destinations():
    return redirect_with_query(url_for("journey", view="discover"), discard=("view",))

@app.get("/destinations/<slug>")
def destination_detail(slug):
    """Legacy destination route: hand the destination question to Hành Trình AI."""
    d=BY_SLUG.get(slug)
    if not d: return "404 Not Found",404
    return redirect_with_query(url_for("journey", view="discover"), discard=("view",),
                               q=f"Thông tin điểm đến {d['name']}", diem=slug)

def redirect_with_query(path, *, discard=(), **defaults):
    query = [(key, value) for key, value in request.args.items(multi=True) if key not in discard]
    query.extend((key, value) for key, value in defaults.items() if key not in request.args)
    return redirect(path + ("?" + urllib.parse.urlencode(query) if query else ""))

@app.get("/api/v1/destinations")
def destinations_api():
    q=search_norm(request.args.get("q","")[:120])
    region=request.args.get("region","").strip()
    data=[d for d in DESTINATIONS if (not q or any(q in search_norm(value) for value in (d["name"], d["overview"], *(d.get("aliases") or [])))) and (not region or d["region"]==region)]
    return jsonify({"scope":"VIETNAM","count":len(data),"destinations":data})

@app.get("/api/v1/provinces")
def provinces_api():
    """Current 34-unit administrative name reference, with dated history retained."""
    return jsonify({
        "scope":"VIETNAM_ADMIN_2026",
        "effective_date":PROVINCE_CATALOG_CURRENT["effective_date"],
        "source":PROVINCE_CATALOG_CURRENT["source"],
        "source_url":PROVINCE_CATALOG_CURRENT["source_url"],
        "count":len(PROVINCES_CURRENT),
        "provinces":PROVINCES_CURRENT,
    })

@app.get("/api/v1/provinces/<slug>")
def province_detail_api(slug):
    p=resolve_province(slug)
    if not p:
        return jsonify({"ok":False,"error":"Không tìm thấy tỉnh/thành."}),404
    return jsonify(p)

@app.get("/api/v1/destination/<slug>")
def destination_detail_api(slug):
    d=BY_SLUG.get(slug)
    if not d: return jsonify({"error":"Không tìm thấy điểm đến"}),404
    return jsonify(d)

@app.get("/cong-dong")
@login_required
def community():
    q=request.args.get("q","").strip()[:80]
    typ=request.args.get("type","").strip().upper()
    c=db()
    sql="SELECT u.id,u.name,u.role,u.status,u.created_at,p.account_type,p.verification_status FROM users u LEFT JOIN user_identity_profiles p ON p.user_id=u.id WHERE u.status='ACTIVE' AND (COALESCE(p.account_type,'TRAVELER')='TRAVELER' OR p.verification_status='VERIFIED')"
    # Keep the 1.0 member directory focused on travellers and guides.
    # Staff retain the existing business directory and verification tools.
    staff = effective_role(current_user()) in ("ADMIN", "SUPER_ADMIN")
    if not staff:
        sql += " AND u.role <> 'PARTNER' AND COALESCE(p.account_type,'TRAVELER') IN ('TRAVELER','GUIDE')"
    args=[]
    if q:
        sql += " AND u.name LIKE ?"; args += [f"%{q}%"]
    if typ:
        sql += " AND p.account_type=?"; args.append(typ)
    sql += " ORDER BY u.id DESC LIMIT 120"
    rows=c.execute(sql,args).fetchall(); c.close()
    return render_template("community.html",rows=rows,q=q,typ=typ,staff=staff)



@app.get("/cong-dong/<int:user_id>")
@login_required
def community_profile(user_id):
    viewer=current_user()
    c=db()
    row=c.execute("SELECT u.id,u.name,u.role,u.status,p.account_type,p.verification_status,p.verified_at,m.area,m.languages,m.specialties,m.experience_years,m.markets FROM users u LEFT JOIN user_identity_profiles p ON p.user_id=u.id LEFT JOIN user_profile_metadata m ON m.user_id=u.id WHERE u.id=? AND u.status='ACTIVE'",(user_id,)).fetchone()
    c.close()
    if not row: return "Không tìm thấy thành viên",404
    if row["verification_status"] != "VERIFIED" and row["account_type"] not in ("TRAVELER",None) and viewer["id"] != user_id and effective_role(viewer) not in ("ADMIN","SUPER_ADMIN"):
        return "Hồ sơ nghiệp vụ chưa được xác minh",403
    return render_template("community_profile.html", member=row, viewer=viewer)

@app.route("/api/hdvia/intelligence/health", methods=["GET"])
@role_required("ADMIN", "SUPER_ADMIN")
def hdvia_intelligence_health():
    base = hdvia2_intelligence.health()
    c = db()
    try:
        rows = c.execute(
            "SELECT kind,payload_json,status,updated_at FROM warehouse_records "
            "WHERE kind IN ('knowledge','experiences','guide_scripts','destinations') "
            "AND status IN ('PUBLISHED','ACTIVE') ORDER BY id"
        ).fetchall()
    finally:
        c.close()
    health_records = hdvia21_orchestrator.health_engine.normalize_records(rows)
    next_layer = hdvia21_orchestrator.health(health_records)
    from hdvia_automation_coordinator import inventory
    from hdvia_evolution_control import extension_inventory
    next_layer["control_processes"] = inventory(Path(BASE)) + extension_inventory()
    # Report the runtime ownership and actual durable tick receipts, never
    # infer 28 successful executions from the packaged module inventory.
    from vercel_process_routing import runtime_report
    next_layer["automation_runtime"] = runtime_report(db, os.environ)
    base["beta_2_1"] = next_layer
    base["version"] = HDVIA_RELEASE_VERSION
    return jsonify(base)

@app.route("/api/hdvia/intelligence/learning-loop", methods=["POST"])
@role_required("ADMIN", "SUPER_ADMIN")
def hdvia_learning_loop():
    if not require_csrf():
        return jsonify({"ok": False, "error": "Yêu cầu không hợp lệ."}), 400
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({"ok": False, "error": "Dữ liệu không hợp lệ."}), 400
    if os.environ.get("HDVIA_AUTOMATION_STOP", "0") != "0":
        return jsonify({"ok":False,"error":"Điều phối tự động đang tạm dừng."}),503
    if payload.get("mode") == "checkpoint":
        from hdvia_automation_control import Ledger

        configured = os.environ.get("HDVIA_AUTOMATION_CHECKPOINT")
        budget = payload.get("max_starts", 100)
        if type(budget) is not int or not 1 <= budget <= 250:
            return jsonify({"ok":False,"error":"Giới hạn bước không hợp lệ."}),400
        if not configured or not Path(configured).is_file():
            return jsonify({"ok":False,"error":"Chưa cấu hình checkpoint đã kiểm duyệt."}),503
        if not research_review_lock.acquire(blocking=False):
            return jsonify({"ok":False,"error":"Bộ điều phối đang bận."}),409
        try:
            ledger = Ledger(configured)
            try:
                result = ledger.cycle(max_starts=budget,max_seconds=8)
            finally:
                ledger.close()
        finally:
            research_review_lock.release()
        return jsonify(result)
    if payload.get("mode") == "review":
        return hdvia_public_research_review(payload)
    if payload.get("mode") == "advance":
        task_id = payload.get("task_id")
        max_steps = payload.get("max_steps", 2)
        if not isinstance(task_id, str) or not re.fullmatch(r"r:[0-9a-f]{20}", task_id):
            return jsonify({"ok": False, "error": "Mã nhiệm vụ không hợp lệ."}), 400
        if type(max_steps) is not int or not 1 <= max_steps <= 2:
            return jsonify({"ok": False, "error": "Mỗi lượt tiếp tục chỉ được chạy một hoặc hai bước."}), 400
        if not research_review_lock.acquire(blocking=False):
            return jsonify({"ok": False, "error": "Bộ điều phối đang bận."}), 409
        try:
            with provider_budget(12):
                result = hdvia21_orchestrator.advance_catalog_review(task_id, max_steps=max_steps)
        finally:
            research_review_lock.release()
        if result is None:
            return jsonify({"ok":False,"error":"Không có nhiệm vụ kiểm chứng được lưu."}),404
        return jsonify(result)
    entities = payload.get("entities") or payload.get("itinerary") or []
    if isinstance(entities, str): entities=[{"name":entities}]
    per_entity = payload.get("limit_per_entity", 40)
    max_tasks = payload.get("max_tasks", 100)
    if (not isinstance(entities, list) or len(entities) > 20
            or type(per_entity) is not int or not 1 <= per_entity <= 80
            or type(max_tasks) is not int or not 1 <= max_tasks <= 100):
        return jsonify({"ok": False, "error": "Vượt giới hạn lập kế hoạch."}), 400
    normalized=[]
    for item in entities:
        normalized.append(item if isinstance(item,dict) else {"name":str(item)})
    if not research_review_lock.acquire(blocking=False):
        return jsonify({"ok": False, "error": "Bộ điều phối đang bận."}), 409
    try:
        result=hdvia21_orchestrator.build_cycle(normalized, limit_per_entity=per_entity, max_tasks=max_tasks)
    finally:
        research_review_lock.release()
    return jsonify(result)


def hdvia_public_research_review(payload):
    """Research a public catalog subject under the existing administrator role."""
    from source_registry import free_reference_access, source_keys_for

    entity, domain, question = (payload.get(key) for key in ("entity", "domain", "question"))
    if (not isinstance(entity, str) or not isinstance(domain, str) or not isinstance(question, str)
            or not 1 <= len(entity) <= 120 or not 1 <= len(domain) <= 32
            or not 1 <= len(question.strip()) <= 600 or any(ord(c) < 32 for c in question)):
        return jsonify({"ok": False, "error": "Đề bài nghiên cứu không hợp lệ."}), 400
    place = next((row for row in DESTINATIONS if row["name"].casefold() == entity.strip().casefold()), None)
    domain = domain.strip().upper()
    approved_sources = [
        source for source in source_keys_for(domain)
        if source in {"wikipedia", "wikidata", "wikivoyage"}
        and free_reference_access(source) == "FREE_REFERENCE_CANDIDATE"
    ][:2]
    if not place or not approved_sources:
        return jsonify({"ok": False, "error": "Cần chọn địa điểm trong danh mục và chủ đề có nguồn được phép."}), 400
    if not research_review_lock.acquire(blocking=False):
        return jsonify({"ok": False, "error": "Bộ điều phối đang bận."}), 409
    try:
        with provider_budget(12):
            result = hdvia21_orchestrator.review_catalog_question(place, domain, question.strip(), approved_sources)
    finally:
        research_review_lock.release()
    # Read from the application's ordinary knowledge answer path. Search output
    # stays in the research ledger and can never substitute for a cited fact.
    with provider_budget(3):
        answer = conversation_engine.answer(question.strip(), allow_inline_research=False)
    return jsonify({**result, "answer": {key: answer.get(key) for key in ("answer", "data_status", "sources")}})

@app.route("/api/hdvia/intelligence/capability", methods=["POST"])
@role_required("ADMIN", "SUPER_ADMIN")
def hdvia_intelligence_capability():
    payload = request.get_json(silent=True) or {}
    entity = str(payload.get("entity") or payload.get("name") or "").strip()
    question = str(payload.get("question") or "").strip()
    cap = EntityCapabilityEngine().plan(entity, question, payload.get("entity_type"), description=str(payload.get("description") or ""))
    observed = payload.get("observed") if isinstance(payload.get("observed"), dict) else {}
    cap["data_state"] = DataApplicabilityEngine().annotate(cap, observed)
    return jsonify({"ok": True, "version": HDVIA_RELEASE_VERSION, **cap})

@app.route("/api/hdvia/intelligence/entity-context", methods=["POST"])
@role_required("ADMIN", "SUPER_ADMIN")
def hdvia_entity_context():
    payload=request.get_json(silent=True) or {}
    entity=str(payload.get("entity") or payload.get("name") or "").strip()
    question=str(payload.get("question") or "").strip()
    ctx=EntityContextEngine().classify(entity,question,payload.get("entity_type"),description=str(payload.get("description") or ""))
    temporal=TemporalEntityEngine().analyze(entity,question)
    return jsonify({"ok":True,"version":HDVIA_RELEASE_VERSION,"context":ctx,"temporal":temporal})

@app.route("/api/hdvia/intelligence/relationships", methods=["POST"])
@role_required("ADMIN", "SUPER_ADMIN")
def hdvia_relationships():
    payload=request.get_json(silent=True) or {}
    entities=payload.get("entities") if isinstance(payload.get("entities"),list) else []
    return jsonify({"ok":True,"version":HDVIA_RELEASE_VERSION,"relationships":RelationshipIntelligenceEngine().infer(entities,str(payload.get("question") or ""))})

@app.route("/api/hdvia/intelligence/analyze", methods=["POST"])
@role_required("ADMIN", "SUPER_ADMIN")
def hdvia_intelligence_analyze():
    payload = request.get_json(silent=True) or {}
    return jsonify(hdvia2_intelligence.analyze(payload))

@app.route("/api/hdvia/intelligence/unified", methods=["POST"])
@role_required("ADMIN", "SUPER_ADMIN")
def hdvia_intelligence_unified():
    payload=request.get_json(silent=True) or {}
    query=str(payload.get("query") or payload.get("question") or "").strip()
    if not query:
        return jsonify({"ok":False,"version":HDVIA_RELEASE_VERSION,"error":"Thiếu câu hỏi."}),400
    result, error=_ai_query_analyze(query)
    if error or not result:
        return jsonify({"ok":False,"version":HDVIA_RELEASE_VERSION,"error":"Không thể hoàn tất phân tích."}),422
    return jsonify({"ok":True,"version":HDVIA_RELEASE_VERSION,"unified_intelligence":build_unified_view(result,query),"result":result})

def _policies_accepted():
    return all(request.form.get(name) == "1" for name in ("accept_policies", "accept_privacy"))


@app.route("/register",methods=["GET","POST"])
@app.route("/dang-ky",methods=["GET","POST"])
def register():
    # Public registration supports both durable local credentials and OAuth.
    # Consent is recorded before identity creation/linking.
    provider=request.args.get("provider", "").strip().lower()
    if request.method == "POST":
        provider=request.form.get("provider", provider).strip().lower()
    nxt=request.args.get("next", "")
    requested_role=request.args.get("role", "").strip().lower()
    if request.method=="POST":
        # The selector on the registration form is authoritative for local
        # registration; preserve the query-string role only as the initial value.
        requested_role=request.form.get("role", requested_role).strip().lower()
        # Local development uses SQLite. The runtime guard requires PostgreSQL for Vercel.
        if not require_csrf(): return "Yêu cầu không hợp lệ", 400
        if not _policies_accepted():
            flash("Vui lòng đồng ý với Điều khoản sử dụng và Chính sách quyền riêng tư.")
            return redirect(url_for("register", provider=provider, next=nxt))
        accepted_at = now()
        policy_version = app.config["HDVIA_POLICY_VERSION"]
        for key in ("policies_accepted", "policies_accepted_at", "policies_version"):
            session.pop(key, None)
        if provider in PROVIDERS:
            if not provider_enabled(provider) or (provider == "apple" and not apple_origin_allowed()):
                flash("Phương thức đăng ký này chưa được cấu hình. Vui lòng đăng ký bằng email.")
                return redirect(url_for("register", next=nxt, role=requested_role))
            session["policies_accepted"] = True
            session["policies_accepted_at"] = accepted_at
            session["policies_version"] = policy_version
            session["oauth_requested_role"] = requested_role if requested_role in ("guide", "partner") else ""
            return redirect(url_for("oauth_start", provider=provider, next=nxt, mode="register"))
        email=_normalize_identity(request.form.get("email", ""))
        phone=request.form.get("phone", "").strip()
        password=request.form.get("password", "")
        name=request.form.get("name", "").strip()
        if not email or not password or not name:
            flash("Vui lòng nhập họ tên, email và mật khẩu.")
            return redirect(url_for("register", next=nxt))
        if len(password) < 8:
            flash("Mật khẩu phải có ít nhất 8 ký tự.")
            return redirect(url_for("register", next=nxt))
        c=db()
        if _permanent_ban_exists(c,email,phone):
            c.close(); flash("Tài khoản này đã bị cấm vĩnh viễn khỏi HDVIA."); return redirect(url_for("login", next=nxt))
        try:
            existing=c.execute("SELECT id FROM users WHERE lower(email)=?",(email,)).fetchone()
            if not existing:
                # The unique email constraint also rejects a simultaneous signup.
                # Deleted rows have an anonymized address and can be replaced.
                created=c.execute("""INSERT INTO users(name,phone,email,password_hash,role,trust_level,status,created_at,terms_accepted_at,terms_version)
                    VALUES(?,?,?,?,?,?,?,?,?,?) ON CONFLICT(email) DO NOTHING""",
                    (name,phone,email,generate_password_hash(password),"USER","L1","ACTIVE",now(),accepted_at,policy_version))
                if created.rowcount == 1:
                    uid=created.lastrowid
                    account_type = "GUIDE" if requested_role == "guide" else ("PARTNER" if requested_role == "partner" else "TRAVELER")
                    c.execute("INSERT INTO user_identity_profiles(user_id,account_type,verification_status) VALUES(?,?,?)",(uid,account_type,"UNVERIFIED"))
                    c.commit()
                else:
                    existing=True
        finally:
            c.close()
        if existing:
            flash("Email này đã có tài khoản. Vui lòng đăng nhập.")
            return redirect(url_for("login", next=nxt))
        log(uid,"USER_REGISTERED_LOCAL","USER",uid,"EMAIL")
        c=db(); u=c.execute("SELECT * FROM users WHERE id=?",(uid,)).fetchone(); c.close();
        if not u or u["status"] != "ACTIVE":
            flash("Không thể tạo phiên đăng nhập cho tài khoản vừa đăng ký. Vui lòng thử đăng nhập lại.")
            return redirect(url_for("login"))
        establish_session(u)
        # Continue directly into the selected verification flow after the
        # account is created and authenticated. Keep the role in the signed
        # session as a short-lived diagnostic/recovery marker so the next
        # request cannot silently fall back to the generic journey/login flow.
        session["post_register_role"] = requested_role
        session["post_register_uid"] = int(uid)
        session.modified = True
        if requested_role == "guide":
            return redirect(url_for("guide_apply", _external=False))
        if requested_role == "partner":
            return redirect(url_for("partner_apply", _external=False))
        return redirect(safe_next(nxt))
    return render_template("register.html",provider=provider,next=nxt,role=requested_role,
                           providers=enabled_sign_ins())

@app.get("/auth/<provider>")
def oauth_start(provider):
    mode=request.args.get("mode", "register").strip().lower()
    nxt=request.args.get("next","")
    requested_role=request.args.get("role", "").strip().lower()
    linking=request.args.get("link") == "1"
    if linking:
        mode="login"
    elif mode not in ("login", "register"):
        mode="register"
    # Invalidate incomplete application-level flow state before another start.
    clear_apple_flow()
    for key in ("oauth_link_user","oauth_next","oauth_mode","oauth_provider","oauth_requested_role"):
        session.pop(key,None)
    if (provider not in PROVIDERS or not provider_enabled(provider)
            or (provider == "apple" and not apple_origin_allowed())):
        flash("Phương thức đăng nhập này chưa được cấu hình.")
        return redirect(url_for("login"))
    if not session.get("policies_accepted") and mode == "register":
        flash("Vui lòng xác nhận chính sách trước khi đăng ký nhanh.")
        return redirect(url_for("register", provider=provider, next=nxt))
    client=oauth.create_client(provider)
    if linking:
        owner = current_user(fresh=True)
        if not owner:
            return redirect(url_for("login", next=url_for("profile")))
        session["oauth_link_user"] = int(owner["id"])
    if mode == "login":
        for key in ("policies_accepted","policies_accepted_at","policies_version"):
            session.pop(key,None)
    session["oauth_next"]=nxt
    session["oauth_mode"]=mode
    session["oauth_provider"]=provider
    if mode == "register" and requested_role in ("guide", "partner"):
        session["oauth_requested_role"] = requested_role
    log(session.get("uid"), "CONNECT_OAUTH_STARTED", "PROVIDER", None, provider) if session.get("uid") else None
    if provider == "apple":
        return start_apple(client)
    return client.authorize_redirect(oauth_callback_url(provider))

@app.get("/auth/<provider>/callback")
def oauth_callback(provider):
    if provider not in PROVIDERS or not provider_enabled(provider):
        flash("Nhà cung cấp đăng nhập chưa được cấu hình."); return redirect(url_for("login"))
    try:
        # Authlib validates the provider's OAuth state; also bind our own
        # login/link/registration mode to the provider that initiated it.
        if session.get("oauth_provider") != provider:
            raise ValueError("Phiên đăng nhập nhanh không còn hợp lệ. Vui lòng thử lại.")
        client=oauth.create_client(provider)
        token = apple_token(client) if provider == "apple" else client.authorize_access_token()
        profile=provider_profile(provider,token)
        session.pop("oauth_provider", None)
        link_uid=session.pop("oauth_link_user", None)
        if link_uid:
            owner = current_user(fresh=True)
            if not owner or int(owner["id"]) != int(link_uid):
                raise ValueError("Phiên liên kết không còn hợp lệ. Vui lòng đăng nhập lại.")
            link_social_account(link_uid, provider, profile); return redirect(url_for("profile"))
        mode=session.pop("oauth_mode", "register")
        if mode == "login":
            c=db()
            known=c.execute("SELECT u.id FROM users u JOIN social_accounts s ON s.user_id=u.id WHERE s.provider=? AND s.provider_user_id=? AND u.status='ACTIVE' LIMIT 1",(provider,str(profile.get("id") or ""))).fetchone()
            c.close()
            if not known:
                flash("Chưa có tài khoản liên kết đang hoạt động. Hãy đăng nhập bằng phương thức hiện tại để kết nối, hoặc đăng ký tài khoản mới.")
                return redirect(url_for("login", next=session.pop("oauth_next", "")))
        elif not session.get("policies_accepted"):
            flash("Vui lòng xác nhận chính sách trước khi đăng ký.")
            return redirect(url_for("register"))
        # Quick OAuth registration always creates/uses a normal USER identity.
        # HDV/Partner privileges are never granted from the provider button itself;
        # the user can submit the existing verification form later from the profile.
        session.pop("oauth_requested_role", None)
        requested_role=""
        uid=social_login(provider,profile)
        c=db(); u=c.execute("SELECT * FROM users WHERE id=?",(uid,)).fetchone(); c.close()
        if not u or u["status"] != "ACTIVE":
            raise ValueError("Tài khoản không còn hoạt động.")
        establish_session(u)
        log(uid,"LOGIN_SOCIAL", "USER",uid,provider)
        oauth_next = session.pop("oauth_next","")
        # Registration and login have different safe landing pages:
        # - OAuth registration must land on the authenticated profile so the
        #   user can immediately see the newly created USER identity.
        # - OAuth login keeps the existing safe-next/home behavior.
        if mode == "register" and not oauth_next:
            return redirect(url_for("profile"))
        return redirect(safe_next(oauth_next))
    except ValueError as exc:
        flash(str(exc)); return redirect(url_for("login"))
    except Exception:
        flash("Không thể hoàn tất đăng nhập. Vui lòng thử lại."); return redirect(url_for("login"))
    finally:
        if provider == "apple":
            clear_apple_flow()
        for key in ("oauth_provider","oauth_link_user","oauth_next","oauth_mode","oauth_requested_role",
                    "policies_accepted","policies_accepted_at","policies_version"):
            session.pop(key,None)

def _reset_budget(c, email, ip, operation):
    """Bound sends and verification attempts across both identity and source IP."""
    prefix="password-reset:"+operation+":"
    identity=prefix+hashlib.sha256(email.encode()).hexdigest()
    cutoff=(datetime.now(timezone.utc)-timedelta(minutes=15)).isoformat(timespec="seconds").replace("+00:00","Z")
    # Serialize reservation in PostgreSQL to avoid a parallel-request burst.
    if getattr(c,"backend","sqlite")=="postgres":
        c.execute("SELECT pg_advisory_xact_lock(1852001, 9)")
    by_email=c.execute("SELECT COUNT(*) AS n FROM auth_attempts WHERE identity=? AND created_at>=?",(identity,cutoff)).fetchone()["n"]
    by_ip=c.execute("SELECT COUNT(*) AS n FROM auth_attempts WHERE ip=? AND identity LIKE ? AND created_at>=?",(ip,prefix+"%",cutoff)).fetchone()["n"]
    limits=(3,15) if operation=="send" else (8,30)
    if int(by_email)>=limits[0] or int(by_ip)>=limits[1]:
        c.commit()
        return False
    c.execute("INSERT INTO auth_attempts(identity,ip,success,created_at) VALUES(?,?,?,?)",(identity,ip,0,now()))
    c.commit()
    return True

@app.route("/quen-mat-khau",methods=["GET","POST"])
def password_recovery():
    import password_recovery as recovery
    available=recovery.enabled()
    if request.method=="POST":
        if not require_csrf(): return "Yêu cầu không hợp lệ",400
        if not available:
            flash("Dịch vụ khôi phục mật khẩu chưa khả dụng.")
            return redirect(url_for("password_recovery"))
        email=_normalize_identity(request.form.get("email",""))
        if len(email)>254 or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+",email):
            flash("Vui lòng nhập email hợp lệ.")
            return redirect(url_for("password_recovery"))
        ip=request.remote_addr or "unknown"
        operation=request.form.get("operation")
        if operation not in {"send","verify"}:
            return "Yêu cầu không hợp lệ",400
        c=db()
        try:
            allowed=_reset_budget(c,email,ip,operation)
            row=c.execute("SELECT * FROM users WHERE lower(email)=?",(email,)).fetchone() if allowed else None
            if operation=="send":
                token=recovery.issue(app.secret_key,row) if recovery.eligible(row) and not _permanent_ban_exists(c,email) else None
                c.close()
                if token:
                    recovery.deliver(email,token)
                flash("Nếu tài khoản đủ điều kiện và dịch vụ gửi thư hoạt động, mã khôi phục sẽ được gửi tới email. Hãy kiểm tra hộp thư.")
                return redirect(url_for("password_recovery"))
            token=request.form.get("code","").strip()
            password=request.form.get("password","")
            if (allowed and 8<=len(password)<=128 and recovery.valid(app.secret_key,row,token)
                    and not _permanent_ban_exists(c,email)):
                cur=c.execute("UPDATE users SET password_hash=?,session_version=session_version+1 WHERE id=? AND email=? AND session_version=? AND password_hash=? AND status='ACTIVE' AND role IN ('USER','GUIDE','PARTNER')",
                    (generate_password_hash(password),row["id"],row["email"],row["session_version"],row["password_hash"]))
                if cur.rowcount==1:
                    c.execute("INSERT INTO audit_logs(actor_id,action,target_type,target_id,detail,ip,created_at) VALUES(?,?,?,?,?,?,?)",
                              (None,"PASSWORD_RECOVERY","USER",row["id"],"EMAIL_CODE",ip,now()))
                    c.commit()
                    session.clear()
                    flash("Đã đổi mật khẩu. Vui lòng đăng nhập lại.")
                    return redirect(url_for("login"))
            flash("Mã không hợp lệ, đã hết hạn hoặc mật khẩu chưa đáp ứng yêu cầu.")
            return redirect(url_for("password_recovery"))
        finally:
            # The send path releases its database connection before the network call.
            try: c.close()
            except Exception: pass
    return render_template("password_recovery.html",available=available)

@app.route("/login",methods=["GET","POST"])
@app.route("/dang-nhap",methods=["GET","POST"])
def login():
    nxt = request.args.get("next", "")
    # Local email/password login is supported for accounts created through /register.
    if request.method=="POST":
        # SQLite is supported locally. The runtime guard enforces durable storage on Vercel.
        if not require_csrf(): return "Yêu cầu không hợp lệ", 400
        nxt = request.form.get("next", nxt)
        email=_normalize_identity(request.form.get("email", "")); pw=request.form.get("password", ""); ip=request.remote_addr or "unknown"
        if auth_rate_limited(email, ip):
            flash("Đăng nhập tạm thời bị giới hạn do có quá nhiều lần thử không thành công. Vui lòng thử lại sau.")
            return redirect(url_for("login", next=nxt))
        c=db(); u=c.execute("SELECT * FROM users WHERE lower(email)=?",(email,)).fetchone(); banned=_permanent_ban_exists(c,email); c.close()
        if banned:
            record_auth_attempt(email,ip,False); flash("Tài khoản này đã bị cấm vĩnh viễn khỏi HDVIA.")
        elif u and u["status"] == "ACTIVE" and u["password_hash"] and check_password_hash(u["password_hash"],pw):
            record_auth_attempt(email,ip,True)
            establish_session(u)
            session.permanent = request.form.get("remember") in {"on","1","true"}
            # Explicit local-login consent: persist only after authentication.
            # Keep registration's existing legal policy version, not the release label.
            if _policies_accepted():
                accepted_at=now()
                policy_version = app.config["HDVIA_POLICY_VERSION"]
                c=db()
                try:
                    c.execute("UPDATE users SET terms_accepted_at=?, terms_version=? WHERE id=?",
                              (accepted_at, policy_version, u["id"]))
                    c.commit()
                finally:
                    c.close()
                log(u["id"], "POLICIES_ACCEPTED", "USER", u["id"], policy_version)
            log(u["id"],"LOGIN")
            return redirect(safe_next(nxt))
        elif u and u["status"] == "DELETED":
            record_auth_attempt(email,ip,False); flash("Tài khoản này đã được xoá. Nếu không bị cấm vĩnh viễn, bạn có thể đăng ký lại bằng email này.")
        else:
            record_auth_attempt(email,ip,False); flash("Email hoặc mật khẩu không đúng.")
    providers=enabled_sign_ins()
    return render_template("login.html",next=nxt,providers=providers)

@app.get("/logout")
@app.get("/dang-xuat")
def logout():
    uid = session.get("uid")
    session.clear()
    request.environ.pop("hdvia.request_identity", None)
    # A failed audit write must not prevent the browser from receiving its
    # cleared session cookie. Retain the audit attempt, but bound database waits.
    if uid:
        c = None
        try:
            c = db()
            if getattr(c, "backend", "sqlite") == "postgres":
                c.execute("SET LOCAL lock_timeout = '1s'")
                c.execute("SET LOCAL statement_timeout = '2s'")
            c.execute("INSERT INTO audit_logs(actor_id,action,target_type,target_id,detail,ip,created_at) VALUES(?,?,?,?,?,?,?)",
                      (uid, "LOGOUT", None, None, "", request.remote_addr or "", now()))
            c.commit()
        except Exception:
            app.logger.warning("Logout audit write unavailable", exc_info=True)
        finally:
            if c is not None:
                try:
                    c.close()
                except Exception:
                    app.logger.warning("Logout audit connection close failed")
    response = redirect(url_for("home"))
    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    response.headers["Pragma"] = "no-cache"
    return response

@app.get("/profile")
@app.get("/tai-khoan")
@login_required
def profile():
    u = current_user()
    c = db()
    try:
        identity = c.execute("SELECT * FROM user_identity_profiles WHERE user_id=?", (u["id"],)).fetchone()
        permissions = PERMISSIONS.get(effective_role(u), set())
        journeys = []
        if "journey.analyze" in permissions or "*" in permissions:
            journeys = c.execute("SELECT id,title FROM journeys WHERE user_id=? ORDER BY id DESC LIMIT 10", (u["id"],)).fetchall()
    finally:
        c.close()
    return render_template("profile.html", u=u, identity=identity, journeys=journeys,
                           notification_unread=notification_unread_count(u["id"]))

@app.get("/thong-bao")
@login_required
def notifications():
    u=current_user(); c=db(); rows=c.execute("SELECT * FROM notifications WHERE user_id=? ORDER BY id DESC LIMIT 100",(u["id"],)).fetchall(); c.execute("UPDATE notifications SET is_read=1 WHERE user_id=?",(u["id"],)); c.commit(); c.close()
    return render_template("notifications.html",rows=rows)

@app.post("/thong-bao/<int:notification_id>/read")
@app.post("/thong-bao/<int:notification_id>/da-doc")
@login_required
def notification_read(notification_id):
    if not require_csrf(): return "Yêu cầu không hợp lệ",400
    c=db(); c.execute("UPDATE notifications SET is_read=1 WHERE id=? AND user_id=?",(notification_id,current_user()["id"])); c.commit(); c.close(); return redirect(url_for("notifications"))

@app.get("/account/connections")
@app.get("/tai-khoan/lien-ket")
@login_required
def account_connections():
    u=current_user(); c=db(); rows=c.execute("SELECT provider,provider_email,created_at,last_login_at FROM social_accounts WHERE user_id=? ORDER BY provider", (u["id"],)).fetchall(); c.close()
    return render_template("account_connections.html", u=u, connections=rows, providers=enabled_sign_ins())

@app.post("/account/connections/<provider>/disconnect")
@app.post("/tai-khoan/lien-ket/<provider>/ngat-ket-noi")
@login_required
def account_connection_disconnect(provider):
    if not require_csrf(): return "Yêu cầu không hợp lệ", 400
    if provider not in PROVIDERS: return "Nhà cung cấp không hợp lệ",400
    try:
        unlink_social_account(current_user()["id"], provider)
        flash(f"Đã ngắt liên kết {provider.title()}.")
    except ValueError as exc:
        flash(str(exc))
    return redirect(url_for("account_connections"))

@app.route("/guide/apply",methods=["GET","POST"])
@app.route("/tai-khoan/xac-minh-huong-dan-vien",methods=["GET","POST"])
@login_required
def guide_apply():
    u=current_user()
    if not u:
        # Never render a verification form without a durable authenticated
        # identity. If the browser lost the session cookie, restart at the
        # exact verification destination instead of falling through to a
        # generic /login?next=/journey route.
        return redirect(url_for("login", next=url_for("guide_apply")))
    if u["role"] in ("ADMIN", "SUPER_ADMIN"):
        return "Tài khoản quản trị không dùng hồ sơ xác minh nghiệp vụ.", 403
    c=db(); identity=c.execute("SELECT verification_status FROM user_identity_profiles WHERE user_id=? AND account_type='GUIDE'",(u["id"],)).fetchone(); c.close()
    if identity and identity["verification_status"] == "VERIFIED":
        flash("Hồ sơ HDV của bạn đã được xác minh. Không cần gửi lại hồ sơ."); return redirect(url_for("profile"))
    if request.method=="POST":
        if not require_csrf(): return "Yêu cầu không hợp lệ", 400
        card=request.form.get("card_number","").strip(); typ=request.form.get("card_type","").strip(); area=request.form.get("area","").strip(); langs=request.form.get("languages","").strip(); f=request.files.get("card_image")
        if not card or not typ or not f or not f.filename: flash("Cần mã thẻ, loại thẻ và ảnh thẻ HDV."); return redirect(url_for("guide_apply"))
        from guide_card import normalize_card
        try:
            card_image = normalize_card(f.stream, os.path.splitext(secure_filename(f.filename))[1].lower())
        except ValueError as error:
            flash(str(error))
            return redirect(url_for("guide_apply"))
        c = db()
        try:
            lock = _account_write_lock(c)
            active = c.execute("SELECT id FROM users WHERE id=? AND status='ACTIVE' AND role NOT IN ('ADMIN','SUPER_ADMIN')" + lock, (u["id"],)).fetchone()
            if not active:
                return "Tài khoản không còn hoạt động.", 403
            verified = c.execute("""SELECT 1 FROM user_identity_profiles WHERE user_id=?
                                    AND account_type='GUIDE' AND verification_status='VERIFIED'""", (u["id"],)).fetchone()
            if verified or _business_application_pending(c, u["id"]):
                flash("Bạn đã có hồ sơ xác minh. Xem trạng thái trong Tài khoản.")
                return redirect(url_for("profile"))
            cur = c.execute("""INSERT INTO guide_applications(user_id,card_number,card_type,card_image,area,languages,status,created_at)
                               VALUES(?,?,?,?,?,?,?,?)""", (u["id"],card,typ,card_image,area,langs,"PENDING_REVIEW",now()))
            appid = cur.lastrowid
            c.execute("""INSERT INTO user_identity_profiles(user_id,account_type,verification_status,note) VALUES(?,?,?,?)
                         ON CONFLICT(user_id) DO UPDATE SET account_type='GUIDE',verification_status='PENDING',verified_at=NULL,verified_by=NULL,note=''""",
                      (u["id"], "GUIDE", "PENDING", ""))
            c.execute("UPDATE users SET role='USER',trust_level='L1' WHERE id=? AND role NOT IN ('ADMIN','SUPER_ADMIN')",(u["id"],))
            c.commit()
        finally:
            c.close()
        log(u["id"], "GUIDE_APPLICATION_SUBMITTED", "GUIDE_APPLICATION", appid)
        notify(u["id"], "GUIDE", "Hồ sơ HDV đã được tiếp nhận", "Hồ sơ của bạn đã được gửi và đang chờ quản trị viên kiểm tra.")
        flash("Đã gửi hồ sơ. Trong lúc chờ duyệt, tài khoản vẫn sử dụng như Khách du lịch.")
        return redirect(url_for("profile"))
    return render_template("guide_apply.html")


def _business_application_pending(c, uid):
    identity = c.execute("SELECT account_type FROM user_identity_profiles WHERE user_id=? AND verification_status='PENDING'", (uid,)).fetchone()
    if not identity:
        return False
    if identity["account_type"] == "GUIDE":
        latest = c.execute("SELECT status FROM guide_applications WHERE user_id=? ORDER BY id DESC LIMIT 1", (uid,)).fetchone()
    else:
        latest = c.execute("SELECT status FROM partner_applications WHERE user_id=? AND account_type=? ORDER BY id DESC LIMIT 1", (uid, identity["account_type"])).fetchone()
    return bool(latest and latest["status"] == "PENDING_REVIEW")


@app.route("/partner/apply",methods=["GET","POST"])
@app.route("/tai-khoan/xac-minh-doi-tac",methods=["GET","POST"])
@login_required
def partner_apply():
    u=current_user()
    if not u:
        return redirect(url_for("login", next=url_for("partner_apply")))
    if u["role"] in ("ADMIN", "SUPER_ADMIN"):
        return "Tài khoản quản trị không dùng hồ sơ xác minh nghiệp vụ.", 403
    c=db(); identity=c.execute("SELECT verification_status,account_type FROM user_identity_profiles WHERE user_id=? AND account_type IN ('TOUR_OPERATOR','TRANSPORT','HOTEL','RESTAURANT','SHOPPING')",(u["id"],)).fetchone(); c.close()
    if identity and identity["verification_status"] == "VERIFIED":
        flash("Hồ sơ đối tác của bạn đã được xác minh. Không cần gửi lại hồ sơ."); return redirect(url_for("profile"))
    if request.method=="POST":
        if not require_csrf(): return "Yêu cầu không hợp lệ",400
        account_type=request.form.get("account_type","TOUR_OPERATOR").strip().upper()
        allowed={"TOUR_OPERATOR","TRANSPORT","HOTEL","RESTAURANT","SHOPPING"}
        organization_name=request.form.get("organization_name","").strip()[:180]
        contact_name=request.form.get("contact_name","").strip()[:120]
        phone=request.form.get("phone","").strip()[:40]
        area=request.form.get("area","").strip()[:180]
        details=request.form.get("details","").strip()[:2000]
        if account_type not in allowed or len(organization_name)<2 or len(contact_name)<2 or len(area)<2:
            flash("Vui lòng nhập đầy đủ loại đối tác, tên đơn vị, người liên hệ và khu vực hoạt động.")
            return redirect(url_for("partner_apply"))
        c = db()
        try:
            lock = _account_write_lock(c)
            active = c.execute("SELECT id FROM users WHERE id=? AND status='ACTIVE' AND role NOT IN ('ADMIN','SUPER_ADMIN')" + lock, (u["id"],)).fetchone()
            if not active:
                return "Tài khoản không còn đủ điều kiện.", 403
            verified = c.execute("""SELECT 1 FROM user_identity_profiles WHERE user_id=? AND verification_status='VERIFIED'
                AND account_type IN ('TOUR_OPERATOR','TRANSPORT','HOTEL','RESTAURANT','SHOPPING')""", (u["id"],)).fetchone()
            if verified or _business_application_pending(c, u["id"]):
                flash("Bạn đã có hồ sơ xác minh. Xem trạng thái trong Tài khoản.")
                return redirect(url_for("profile"))
            cur = c.execute("INSERT INTO partner_applications(user_id,account_type,organization_name,contact_name,phone,area,details,status,created_at) VALUES(?,?,?,?,?,?,?,?,?)",
                            (u["id"],account_type,organization_name,contact_name,phone,area,details,"PENDING_REVIEW",now()))
            appid = cur.lastrowid
            c.execute("""INSERT INTO user_identity_profiles(user_id,account_type,verification_status,note) VALUES(?,?,?,?)
                ON CONFLICT(user_id) DO UPDATE SET account_type=excluded.account_type,verification_status='PENDING',verified_at=NULL,verified_by=NULL,note=excluded.note""",
                (u["id"],account_type,"PENDING",f"Khu vực: {area}"))
            c.execute("UPDATE users SET role='USER',trust_level='L1' WHERE id=? AND role NOT IN ('ADMIN','SUPER_ADMIN')", (u["id"],))
            c.commit()
        finally:
            c.close()
        log(u["id"],"PARTNER_APPLICATION_SUBMITTED","PARTNER_APPLICATION",appid,account_type+" / "+organization_name)
        notify(u["id"],"PARTNER","Hồ sơ đối tác đã được tiếp nhận","Hồ sơ của bạn đã được gửi và đang chờ quản trị viên kiểm tra.")
        flash("Đã gửi hồ sơ đối tác. Trong lúc chờ duyệt, tài khoản vẫn sử dụng như Khách du lịch.")
        return redirect(url_for("profile"))
    return render_template("partner_apply.html")

@app.get("/kinh-nghiem")
@app.get("/kho-nghe")
@login_required
@permission_required("knowledge.read")
def knowledge():
    q=request.args.get("q","").strip()[:100]
    c=db()
    try:
        role = effective_role(current_user())
        rows=community_posts(c, role, q)
    finally:
        c.close()
    return render_template("knowledge.html", rows=rows, q=q, can_contribute=role in {"GUIDE", "ADMIN", "SUPER_ADMIN"})

@app.route("/kinh-nghiem/viet",methods=["GET","POST"])
@app.route("/kho-nghe/viet-bai",methods=["GET","POST"])
@login_required
@permission_required("knowledge.write")
def knowledge_write():
    if request.method=="POST":
        if not require_csrf(): return "Yêu cầu không hợp lệ", 400
        title=request.form.get("title","").strip()[:180]
        place=request.form.get("place","").strip()[:120]
        content=request.form.get("content","").strip()[:12000]
        if len(title)<5 or len(content)<20:
            flash("Tiêu đề tối thiểu 5 ký tự và nội dung tối thiểu 20 ký tự.")
            return redirect(url_for("knowledge_write"))
        c=db(); cur=c.execute("INSERT INTO knowledge_posts(user_id,title,content,place,status,created_at,updated_at) VALUES(?,?,?,?,?,?,?)",(current_user()["id"],title,content,place,"PENDING_REVIEW",now(),now())); pid=cur.lastrowid; c.commit(); c.close()
        log(current_user()["id"],"KNOWLEDGE_POST_CREATED","KNOWLEDGE",pid,title)
        flash("Đã gửi bài viết chờ kiểm duyệt.")
        return redirect(url_for("knowledge"))
    return render_template("knowledge_write.html")

@app.get("/kinh-nghiem/<int:post_id>")
@app.get("/kho-nghe/<int:post_id>")
@login_required
@permission_required("knowledge.read")
def knowledge_detail(post_id):
    c=db()
    try:
        row=community_posts(c,effective_role(current_user()),post_id=post_id)
    finally:
        c.close()
    if not row:return "Không tìm thấy bài viết",404
    return render_template("knowledge_detail.html",post=row)

@app.get("/kinh-nghiem/thuyet-minh")
@app.get("/kho-nghe/thuyet-minh")
@app.route("/kinh-nghiem/thuyet-minh/<draft_id>", methods=["GET", "POST"])
@app.route("/kho-nghe/thuyet-minh/<draft_id>", methods=["GET", "POST"])
@login_required
@permission_required("knowledge.read")
def saved_narrations(draft_id=None):
    from narration_drafts import list_versions, save_version, valid_id
    if draft_id is not None and not valid_id(draft_id):
        return "Không tìm thấy bản thuyết minh.", 404
    user = current_user()
    if request.method == "POST" and not require_csrf():
        return "Phiên bảo mật đã hết hạn.", 400
    c = db()
    try:
        rows = list_versions(c, user["id"], draft_id)
    finally:
        c.close()
    if draft_id and not rows:
        return "Không tìm thấy bản thuyết minh.", 404
    if request.method == "POST":
        c = db()
        payload = {"draft_id": draft_id, "version_id": request.form.get("version_id"),
                   "title": rows[0]["title"], "body": request.form.get("body")}
        try:
            state = save_version(c, user["id"], session.get("session_version", 1), payload)
        except ValueError:
            state = "INVALID"
        finally:
            c.close()
        if state == "SAVED":
            return redirect(url_for("saved_narrations", draft_id=draft_id), code=303)
        if state == "UNAUTHORIZED":
            return "Phiên đăng nhập đã hết hiệu lực.", 401
        error = {"CONFLICT": "Phiên bản này đã được ghi bằng nội dung khác.",
                 "LIMIT": "Kho cá nhân đã đạt giới hạn lưu phiên bản."}.get(state, "Nội dung bản nháp không hợp lệ.")
        return render_template("saved_narrations.html", rows=rows, draft_id=draft_id,
                               edit_id=uuid.uuid4(), edit_body=payload["body"], edit_error=error), 409, {"Cache-Control": "no-store"}
    return render_template("saved_narrations.html", rows=rows, draft_id=draft_id,
                           edit_id=uuid.uuid4() if draft_id else None), 200, {"Cache-Control": "no-store"}


@app.post("/api/v1/narration/drafts")
@login_required
@permission_required("knowledge.read")
def save_narration():
    from narration_drafts import save_version
    if not require_csrf():
        return jsonify({"ok": False, "error": "Phiên bảo mật đã hết hạn."}), 400
    c = db()
    try:
        outcome = save_version(c, current_user()["id"], session.get("session_version", 1),
                               request.get_json(silent=True))
    except ValueError:
        return jsonify({"ok": False, "error": "Nội dung bản nháp không hợp lệ."}), 400
    finally:
        c.close()
    if outcome == "UNAUTHORIZED":
        return jsonify({"ok": False, "error": "Phiên đăng nhập đã hết hiệu lực."}), 401
    if outcome == "CONFLICT":
        return jsonify({"ok": False, "error": "Mã phiên bản đã được dùng cho nội dung khác."}), 409
    if outcome == "LIMIT":
        return jsonify({"ok": False, "error": "Kho cá nhân đã đạt giới hạn lưu phiên bản."}), 409
    return jsonify({"ok": True}), 200, {"Cache-Control": "no-store"}


@app.route("/tro-ly-ai", methods=["GET", "POST"])
@login_required
@permission_required("ai.assistant.use")
def ai_assistant():
    if request.method == "GET":
        return journey(view="ask")
    answer=None
    question=""
    predicted_questions=[]
    confidence=""
    if request.method=="POST":
        if not require_csrf(): return "Yêu cầu không hợp lệ", 400
        question=request.form.get("question","").strip()[:2000]
        if not question:
            answer="Hãy nhập câu hỏi hoặc tình huống bạn muốn HDVIA hỗ trợ."
        else:
            result=conversation_engine.answer(question)
            answer=result.get("answer")
            predicted_questions=result.get("predicted_questions",[])
            confidence=result.get("confidence","")
    return render_template("ai_assistant.html",answer=answer,question=question,
                           predicted_questions=predicted_questions,confidence=confidence)


def _normalize_journey_input(title, itinerary):
    title = (title or "Hành trình mới").strip()[:200]
    itinerary = (itinerary or "").strip()
    if len(itinerary) > 50000:
        raise ValueError("Lịch trình dài hơn 50.000 ký tự. Hãy chia thành các phần theo ngày.")
    if not title:
        title = "Hành trình mới"
    if not itinerary:
        raise ValueError("Vui lòng nhập lịch trình trước khi phân tích.")
    return title, itinerary


def _refresh_tour_briefing(result):
    from map_release import reviewed_route_context
    from tour_briefing import attach_tour_briefing

    def route_evidence(geometry, origin, destination, *, travel_date):
        return reviewed_route_context(
            BASE, app.config["HDVIA_MAP_RELEASE_SHA256"], app.config["HDVIA_ROUTE_REVIEW_SHA256"],
            geometry, origin, destination,
            tile_review_sha=app.config["HDVIA_MAP_TILE_RELEASE_SHA256"], travel_date=travel_date,
        )

    return attach_tour_briefing(result, BY_NAME, route_evidence=route_evidence)


def _safe_journey_analyze(title, itinerary, start_date=None, *, quick_plan=False):
    """Run the Journey engine without allowing any Journey POST exception to escape."""
    try:
        title, itinerary = _normalize_journey_input(title, itinerary)
        result = engine.analyze(title, itinerary, start_date=start_date)
        if not isinstance(result, dict):
            raise RuntimeError("Journey engine returned an invalid result")
        unresolved = {p.get("name") for p in result.get("places") or []
                      if p.get("resolution_status") in {"UNRESOLVED", "AMBIGUOUS"}}
        # Resolve the live Journey result against the same eight-domain Data Core.
        # This is additive: existing Journey fields remain unchanged.
        result = data_core_bridge.enrich_journey(result)
        # 1.14.8: fuse bounded live API context into the same Journey response.
        # Provider failures are isolated; curated Journey output remains usable.
        if quick_plan or unresolved or (result.get("operations") or {}).get("kind")=="SUPPLIED_TOUR":
            # Optional broad live enrichment must not block a compact itinerary.
            # Keep the core weather, route, risk and local knowledge result.
            result["live_data_fusion"] = {"enabled": False, "availability": "DEFERRED",
                                          "destinations": {}, "providers": {}}
        else:
            result = JOURNEY_DATA_FUSION.enrich_result(result)
        # Keep the response/template contract stable even if a provider returns partial data.
        result.setdefault("title", title)
        result.setdefault("days", [])
        result.setdefault("places", [])
        result.setdefault("weather", {})
        result.setdefault("risk_map", {})
        result.setdefault("risks", [])
        result.setdefault("recommendations", ["Kiểm tra lại lịch trình và thời tiết trước tour."])
        # HDVIA 2.0: collapse duplicate provider/parser records into one Vietnam
        # place entity before any downstream weather, knowledge or UI rendering.
        # This prevents cases such as "Phong Nha" appearing twice as two cards.
        result["places"] = deduplicate_places(result.get("places") or [])
        # Destination intelligence is now part of the Journey result contract.
        # Keep it here so HTML, API and future clients receive the same unified payload.
        identified_places = [p for p in result["places"] if p.get("name") not in unresolved]
        result["destination_context"] = _destination_context_for_places(identified_places, prefer_curated=True, allow_live_research=not quick_plan, defer_media=quick_plan)
        # Deep World Research can resolve a newly typed point even when the local
        # Journey parser had no catalog/geocoder match. Promote those coordinates
        # into the live Journey result so weather and monitoring are still bound.
        existing={str(p.get("name")):p for p in result.get("places") or [] if isinstance(p,dict)}
        for card in result.get("destination_context") or []:
            coords=card.get("coordinates") or {}
            name=str(card.get("name") or "").strip()
            if name and not non_geographic(card) and name not in existing and coords.get("lat") is not None and coords.get("lon") is not None:
                p={"name":name,"lat":float(coords["lat"]),"lon":float(coords["lon"]),"source":"deep-world-research"}
                result.setdefault("places",[]).append(p); existing[name]=p
                if not result.get("days"):
                    result["days"]=[{"day":1,"text":name,"places":[name],"time_windows":[],"activities":[]}]
                try:
                    if (result.get("operations") or {}).get("kind")=="SUPPLIED_TOUR":
                        continue
                    result.setdefault("weather",{})[name]=engine._normalize_weather(engine.weather_provider(p))
                    rr=engine.risk(result["weather"][name]); result.setdefault("risk_map",{})[name]=rr
                    if rr.get("level") in ("HIGH","MEDIUM"):
                        result.setdefault("risks",[]).append({"place":name,**rr})
                except Exception:
                    pass
        if (result.get("operations") or {}).get("kind")=="SUPPLIED_TOUR":
            from journey_operations import scoped_tour_weather
            result["weather"]=scoped_tour_weather(result.get("weather"),result.get("days") or [],result.get("start_date"))
        # 1.90.1 Tourism Depth Engine: additive continuity/coverage/media audit.
        # This runs after existing live fusion so it observes the final Journey payload
        # and never replaces verified fields or changes the UI/module contract.
        result = enrich_tourism_depth(result)
        # 2.4 Unified Tourism Intelligence View: one presentation contract fed by all specialist engines.
        result["unified_intelligence"] = build_unified_view(result, result.get("query", itinerary))
        # 2.4 Journey Intelligence: rank resolved stops only after live enrichment.
        # This is additive and leaves the existing Journey/UI contract unchanged.
        try:
            from weather_tour_analysis import has_forecast_values
            _ji_candidates=[]
            _weather_map={name: [row for row in rows if has_forecast_values(row)]
                          for name, rows in (result.get("weather") or {}).items() if isinstance(rows, list)}
            _weather_map={name: rows for name, rows in _weather_map.items() if rows}
            for _p in identified_places:
                if not isinstance(_p, dict) or not _p.get("name"):
                    continue
                _w=_weather_map.get(_p.get("name")) or []
                _risk=result.get("risk_map", {}).get(_p.get("name"), {}) or {}
                _ji_candidates.append({
                    "name": _p.get("name"),
                    "historical_relevance": 1.0 if _p.get("name") in {c.get("name") for c in result.get("destination_context") or [] if str(c.get("type","")).lower() in {"di tích","di sản","địa danh lịch sử"}} else 0.5,
                    "route_fit": 1.0 if _p.get("lat") is not None and _p.get("lon") is not None else 0.4,
                    "visitability": 0.7 if _risk.get("level") not in ("HIGH",) else 0.2,
                    "weather_score": 0.0 if not _w else (0.9 if _risk.get("level") in ("LOW","INFO") else 0.4),
                    "status_score": 1.0 if _p.get("source") else 0.7,
                    "weather_days": len(_w) if isinstance(_w, list) else 0,
                })
            _ji_origin=str(result.get("origin") or (result.get("places") or [{}])[0].get("name") or "").strip()
            _ji_destination=str(result.get("destination") or (result.get("places") or [{}])[-1].get("name") or "").strip()
            _ji_days=max(1, len(result.get("days") or []))
            result["journey_intelligence_24"]=JourneyIntelligence24().plan(
                _ji_origin, _ji_destination, _ji_days, _ji_candidates,
                weather=_weather_map,
                status={"resolved_places": len(_ji_candidates),
                        "freshness": {"state": result.get("external_data_state")}}
            )
            result["intelligence_orchestration"]=hdvia21_orchestrator.plan_user_query(
                str(result.get("query") or result.get("itinerary") or _ji_destination),
                [{"entity":n,"name":n,"question":n} for n in [_ji_origin,_ji_destination] if n]
            )
        except Exception as _ji_exc:
            # Specialist intelligence is additive; a provider/parser gap must not
            # make an otherwise usable Journey response fail.
            result["journey_intelligence_24"]={"version":JourneyIntelligence24.VERSION,"status":"DEGRADED","error":type(_ji_exc).__name__}
        # Bind every resolved Journey point to its local administrative context and
        # current 7-day weather risk. The weather anchor is the exact point; the
        # commune is retained as the administrative context/fallback label.
        from contextlib import nullcontext
        from provider_budget import provider_budget
        # One shared allowance across optional reverse lookups, after safety checks.
        limit_admin = quick_plan and (result.get("operations") or {}).get("kind") == "SUPPLIED_TOUR"
        with provider_budget(0.7) if limit_admin else nullcontext():
            for card in result.get("destination_context") or []:
                p=next((x for x in result.get("places") or [] if str(x.get("name")) == str(card.get("name"))), None)
                if p:
                    try:
                        card["place_intelligence"] = build_place_intelligence(p, result.get("weather",{}).get(p.get("name"),[]), result.get("itinerary", ""))
                        card["travel_brain"] = build_travel_brain(card.get("name"), query=result.get("query", card.get("name")), profile=card, weather=result.get("weather",{}).get(p.get("name"),[]), admin=card.get("place_intelligence",{}).get("local_admin",{}))
                    except Exception:
                        card["place_intelligence"] = {"version":TRAVEL_BRAIN_VERSION,"local_admin":{"confidence":"UNKNOWN"}}
        _refresh_tour_briefing(result)
        _register_weather_watch(result)
        return result, None
    except Exception as exc:
        # Log the full traceback for Vercel Runtime Logs while keeping the public response safe.
        try:
            traceback.print_exc()
        except Exception:
            pass
        return None, "Hiện chưa thể phân tích hành trình. Bạn vui lòng thử lại sau."


def _trusted_representative_media(destination):
    """Single image gate for curated media before it reaches Journey/UI."""
    media=media_for_slug(destination.get("slug", ""))
    if not media.get("image_url"):
        return {}
    if not license_reuse_allowed(media.get("license")):
        return {**media, "image_url": None, "status": "LICENSE_REJECTED", "verification_required": True}
    # Curated imports bypass the public API. Apply its credit and source checks
    # before invoking any resolver, including in source-only compatibility mode.
    artist=clean_artist(media.get("artist"))
    if not (attribution_metadata_present(media.get("license"), artist)
            and _media_https_url(media.get("image_url")) and _media_https_url(media.get("source_url"))):
        return {"image_url": None, "status": "ATTRIBUTION_REQUIRED", "verification_required": True}
    media={**media, "artist": artist}
    resolver=VerifiedImageResolver(OPEN_API_ADAPTER)
    verified=resolver.verify_known_image(
        media["image_url"], destination.get("name", ""),
        entity={"canonical_name": destination.get("name", ""), "label": destination.get("name", "")},
    )
    # Compatibility mode is controlled by the adapter capability, not by the
    # resolver's failure-status string. This prevents a configured-but-failing
    # vision provider from silently falling back to unverified media, while still
    # allowing legacy curated media when pixel verification is genuinely disabled.
    if verified.get("ok") and pixel_verification_passes(verified):
        return {**media, "status": "PIXEL_VERIFIED", "visual_verification": verified.get("visual_verification"),
                "sovereignty_context": verified.get("sovereignty_context", ""), "verification_required": False}
    vision_enabled=bool(getattr(OPEN_API_ADAPTER, "live_image_vision", False))
    fail_closed=os.getenv("HDVIA_IMAGE_TRUTH_FAIL_CLOSED", "0").strip().lower() in {"1","true","yes","on"}
    if not vision_enabled and not fail_closed:
        return {**media, "status": "SOURCE_VERIFIED", "verification_required": True,
                "visual_verification": verified.get("visual_verification", {"status": "DISABLED"}),
                "sovereignty_context": verified.get("sovereignty_context", "")}
    return {**media, "image_url": None, "status": "IMAGE_TRUTH_REJECTED", "verification_required": True,
            "visual_verification": verified.get("visual_verification", {"status": verified.get("status", "REJECTED")}),
            "sovereignty_context": verified.get("sovereignty_context", "")}

def _destination_context_for_places(places, *, allow_live_research=True, prefer_curated=False, defer_media=False):
    """Resolve every Journey point and run Deep World Research on demand."""
    contexts=[]
    smart_enabled=os.getenv("HDVIA_SMART_KNOWLEDGE", "1").strip().lower() in {"1","true","yes","on"}
    smart_max=max(0, min(int(os.getenv("HDVIA_SMART_KNOWLEDGE_MAX_PLACES", "2")), 8))
    smart=SmartKnowledgeAcquirer() if allow_live_research and smart_enabled and smart_max else None
    smart_used=0
    for place in places or []:
        name=(place.get("name") if isinstance(place, dict) else str(place)).strip()
        if not name: continue
        d=BY_NAME.get(name.lower())
        exact_curated = bool(d and d.get("overview"))
        if not d:
            d=next((x for x in DESTINATIONS if x["name"].lower() in name.lower() or name.lower() in x["name"].lower()), None)
        if d:
            # Do not bypass image verification: the client can request the
            # independently verified image after the first answer is visible.
            same_entity = canonical_place_key(name) == canonical_place_key(d["name"])
            if same_entity and isinstance(place, dict) and all(
                record.get("lat") is not None and record.get("lon") is not None
                for record in (place, d)
            ):
                same_entity = haversine_km(place, d) <= 3
            media = _trusted_representative_media(d) if same_entity and not defer_media else {}
            card={"slug":d["slug"],"name":d["name"],"region":d["region"],"type":d["type"],"overview":d["overview"],
                  "highlights":d.get("highlights",[]),"culture":d.get("culture",""),"history":d.get("history",""),"food":d.get("food",""),
                  "best_for":d.get("best_for",""),"image_query":d["name"]+" Vietnam","image_url":media.get("image_url"),
                  "image_source_url":media.get("source_url"),"image_license":media.get("license"),"image_artist":media.get("artist"),
                  "image_verification":media.get("visual_verification"),"image_status":media.get("status"),
                  "image_verification_required":media.get("verification_required",False),
                  "sovereignty_context":media.get("sovereignty_context",""),"knowledge_status":"CURATED"}
        else:
            card={"slug":"","name":name,"region":"","type":"Điểm được nhập từ Hành Trình AI","overview":"","highlights":[],
                  "culture":"","history":"","food":"","best_for":"","image_query":name+" Vietnam","image_url":None,
                  "image_source_url":"","image_license":"","image_artist":"","knowledge_status":"PENDING_RESEARCH"}
        deep_research=os.getenv("HDVIA_JOURNEY_DEEP_RESEARCH", "1").strip().lower() in {"1","true","yes","on"}
        # A curated exact match already has a usable profile. Deep discovery is
        # reserved for unknown points on the interactive journey path.
        if deep_research and smart and smart_used < smart_max and not (prefer_curated and exact_curated):
            try:
                live=smart.acquire(name, depth="bounded", question=name)
                prof=live.get("profile") if live.get("ok") else None
                if prof:
                    wiki=prof.get("wikipedia") or {}
                    vi_extract=str(wiki.get("vi_extract") or "").strip()
                    if vi_extract and len(vi_extract)>len(str(card.get("overview") or "")): card["overview"]=vi_extract
                    img=prof.get("representative_image") or {}
                    if img.get("image_url"):
                        # Enforce the same public rights and source rules before
                        # asking the verifier to recheck the exact Journey point.
                        public_image = _public_image_payload(img)
                        live_image = {}
                        if public_image["ok"]:
                            live_image=VerifiedImageResolver(OPEN_API_ADAPTER).verify_known_image(
                                public_image["image_url"], name,
                                entity=prof.get("entity_resolution") or {"canonical_name": name, "label": name},
                            )
                        if live_image.get("ok") and pixel_verification_passes(live_image):
                            card["image_url"]=public_image["image_url"]
                            card["image_source_url"]=public_image["source_url"]
                            card["image_license"]=public_image["provenance"]["license"]
                            card["image_artist"]=public_image["artist"]
                            card["image_verification"]=live_image.get("visual_verification")
                            card["image_status"]=live_image.get("status")
                            card["image_verification_required"]=False
                            card["sovereignty_context"]=live_image.get("sovereignty_context","")
                        elif not card.get("image_url"):
                            # If no already-approved image exists, fail closed.
                            card["image_url"]=None
                            card["image_status"]="IMAGE_TRUTH_REJECTED"
                            card["image_verification_required"]=True
                            card["image_verification"]=live_image.get("visual_verification", {"status": live_image.get("status","REJECTED")})
                            card["sovereignty_context"]=live_image.get("sovereignty_context","")
                    card["knowledge_status"]=prof.get("status","REFERENCE")
                    card["knowledge_confidence"]=prof.get("confidence","LOW")
                    card["knowledge_sources"]=prof.get("sources",[])
                    card["knowledge_domains"]=prof.get("domains_researched",[])
                    card["knowledge_blocks"]=prof.get("knowledge_blocks",[])[:40]
                    card["related_entities"]=prof.get("related_entities",[])[:40]
                    card["web_sources"]=prof.get("web_sources",[])[:40]
                    card["knowledge_acquired_at"]=prof.get("acquired_at")
                    card["entity_resolution"]=prof.get("entity_resolution")
                    card["coordinates"]=prof.get("coordinates")
                    card["research_depth"]=prof.get("research_depth")
                    smart_used += 1
            except Exception:
                pass
        if isinstance(place, dict):
            card["lat"], card["lon"] = place.get("lat"), place.get("lon")
        contexts.append(card)
    # Final entity-level collapse protects the UI from duplicate cards produced
    # by different knowledge sources or aliases.
    contexts = deduplicate_places(contexts)
    seen={c.get("name","").lower() for c in contexts}
    for item in load_reference_warehouse():
        place=str(item.get("place","")).strip()
        if not place or place.lower() in seen: continue
        if any(place.lower()==str((p.get("name") if isinstance(p,dict) else p)).strip().lower() for p in places or []):
            contexts.append({"slug":item.get("destination_id",""),"name":place,"region":"","type":item.get("topic","Điểm du lịch"),
                             "overview":item.get("content",""),"highlights":[],"culture":"","history":"","food":"",
                             "best_for":"Tham khảo từ nguồn biên tập","image_query":place+" Vietnam","source":item.get("source",""),
                             "source_status":item.get("status","REFERENCE"),"knowledge_status":"REFERENCE"})
            seen.add(place.lower())
    return contexts


def _journey_ui_labels(result):
    """Attach Vietnamese display labels without changing internal routing contracts."""
    r=result or {}
    intent_labels={
        "WEATHER":"Thời tiết","CURRENT_STATUS":"Tình hình hiện tại","HISTORY":"Lịch sử",
        "CULTURE":"Văn hóa","FOOD":"Ẩm thực","GUIDE_SCRIPT":"Thuyết minh","ROUTE":"Lộ trình",
        "ITINERARY":"Lập & phân tích hành trình","RISK":"Cảnh báo rủi ro","PLAN_B":"Phương án dự phòng",
        "DESTINATION":"Điểm đến","TOURIST_PROFILE":"Hồ sơ khách","ECONOMY":"Kinh tế","PEOPLE":"Con người",
        "ADMIN":"Hành chính","RELIGION":"Tín ngưỡng & tôn giáo","NATURE":"Thiên nhiên",
        "TRANSPORT":"Giao thông","SHOPPING":"Mua sắm","FESTIVAL":"Lễ hội","SUSTAINABILITY":"Du lịch bền vững",
        "ACCOMMODATION":"Lưu trú","PRICE":"Giá & chi phí","OPENING_HOURS":"Giờ mở cửa","ACCESSIBILITY":"Khả năng tiếp cận",
        "ENTRY":"Nhập cảnh","SERVICE":"Dịch vụ","TOURISM_MANAGEMENT":"Quản lý du lịch","CURRENT_EVENTS":"Sự kiện",
        "KNOWLEDGE_GAP":"Khoảng trống tri thức","GENERAL_QA":"Câu hỏi chung",
    }
    confidence_labels={"HIGH":"CAO","MEDIUM":"TRUNG BÌNH","LOW":"THẤP","UNKNOWN":"CHƯA XÁC ĐỊNH"}
    r["intent_label"]=intent_labels.get(r.get("intent"),r.get("intent","Câu hỏi chung"))
    r["confidence_label"]=confidence_labels.get(r.get("confidence"),r.get("confidence","CHƯA XÁC ĐỊNH"))
    return r

def _merge_conversation_result(journey_result, conversation_result, *, include_schedule=True):
    """Overlay conversational fields without destroying Journey Intelligence data.

    ConversationIntelligence returns a lightweight answer contract with empty/default
    journey fields in some paths. Never let those defaults erase live weather, route,
    risk, Plan B or briefing data already produced by Journey Intelligence.
    """
    merged = dict(journey_result or {})
    if not include_schedule:
        for field in ("itinerary", "journey_id", "operations"):
            merged.pop(field, None)
        merged["days"] = []
    conv = dict(conversation_result or {})
    for key in ("ok", "engine", "query", "intent", "intents", "answer",
                "confidence", "data_status", "sources", "knowledge_evidence", "predicted_questions",
                "cognition", "query_contract", "subjects", "answer_scope_gaps",
                "scope_incomplete", "knowledge_input_diagnostics", "cognition_route_diagnostics",
                "response_editorial_contract"):
        if key in conv and conv[key] not in (None, ""):
            merged[key] = conv[key]
    intent_labels={
        "WEATHER":"Thời tiết","CURRENT_STATUS":"Tình hình hiện tại","HISTORY":"Lịch sử",
        "CULTURE":"Văn hóa","FOOD":"Ẩm thực","GUIDE_SCRIPT":"Thuyết minh","ROUTE":"Lộ trình",
        "ITINERARY":"Lập & phân tích hành trình","RISK":"Cảnh báo rủi ro","PLAN_B":"Phương án dự phòng",
        "DESTINATION":"Điểm đến","TOURIST_PROFILE":"Hồ sơ khách","ECONOMY":"Kinh tế","PEOPLE":"Con người",
        "ADMIN":"Hành chính","RELIGION":"Tín ngưỡng & tôn giáo","NATURE":"Thiên nhiên",
        "TRANSPORT":"Giao thông","SHOPPING":"Mua sắm","FESTIVAL":"Lễ hội","SUSTAINABILITY":"Du lịch bền vững",
        "ACCOMMODATION":"Lưu trú","PRICE":"Giá & chi phí","OPENING_HOURS":"Giờ mở cửa","ACCESSIBILITY":"Khả năng tiếp cận",
        "ENTRY":"Nhập cảnh","SERVICE":"Dịch vụ","TOURISM_MANAGEMENT":"Quản lý du lịch","CURRENT_EVENTS":"Sự kiện",
        "KNOWLEDGE_GAP":"Khoảng trống tri thức","GENERAL_QA":"Câu hỏi chung",
    }
    confidence_labels={"HIGH":"CAO","MEDIUM":"TRUNG BÌNH","LOW":"THẤP","UNKNOWN":"CHƯA XÁC ĐỊNH"}
    merged["intent_label"]=intent_labels.get(merged.get("intent"),merged.get("intent","Câu hỏi chung"))
    merged["confidence_label"]=confidence_labels.get(merged.get("confidence"),merged.get("confidence","CHƯA XÁC ĐỊNH"))
    return merged


def _register_weather_watch(result):
    """Persist every resolved Journey point for round-the-clock weather refresh."""
    rows=[]
    for p in (result or {}).get("places") or []:
        if not isinstance(p,dict) or non_geographic(p) or p.get("lat") is None or p.get("lon") is None: continue
        rows.append(p)
    if not rows: return
    c=db()
    for p in rows:
        try:
            admin=(next((x.get("place_intelligence",{}).get("local_admin") for x in (result.get("destination_context") or []) if x.get("name")==p.get("name")), None) or {})
            c.execute("INSERT INTO weather_watch_points(name,lat,lon,admin_json,last_checked_at,created_at,updated_at) VALUES(?,?,?,?,?,?,?) ON CONFLICT(name,lat,lon) DO UPDATE SET active=1,admin_json=excluded.admin_json,updated_at=excluded.updated_at",
                      (str(p.get("name")),float(p.get("lat")),float(p.get("lon")),json.dumps(admin,ensure_ascii=False),now(),now(),now()))
        except Exception: pass
    c.commit(); c.close()

def _queue_knowledge_update(result):
    enr=(result or {}).get("knowledge_enrichment") or {}
    if not enr or not enr.get("ok"): return
    q=str((result or {}).get("query") or "").strip()
    if not q: return
    raw_places=(result or {}).get("places") or []
    place_names=[]
    for p in raw_places:
        if isinstance(p, dict):
            name=str(p.get("name") or "").strip()
        else:
            name=str(p or "").strip()
        if name:
            place_names.append(name)
    c=db(); c.execute("INSERT INTO knowledge_update_jobs(question,place,domain,status,created_at,updated_at) VALUES(?,?,?,?,?,?)",
        (q, " – ".join(place_names), str((result or {}).get("intent") or "GENERAL_QA"), "PENDING", now(), now())); c.commit(); c.close()


def _screen_chat_evidence(result, *, archived=False):
    """Keep restricted facts out of responses, persisted results and follow-up tokens."""
    from knowledge_claims import public_source_url, requires_curator_review
    from source_freshness import temporal_status

    instant = datetime.now(timezone.utc)
    verified_sources = []
    withheld_urls = set()
    withheld = False
    for evidence in result.get("knowledge_evidence") or []:
        if not isinstance(evidence, dict):
            continue
        if (requires_curator_review(evidence)
                or evidence.get("status") in ("REVOKED", "EXPIRED", "CANDIDATE", "PENDING_REVIEW", "REJECTED")
                or evidence.get("publication_status") not in (None, "APPROVED_FOR_PUBLICATION")
                or (evidence.get("status") == "VERIFIED" and (
                    evidence.get("valid_to") not in (None, "")
                    or temporal_status(evidence, instant) != "CURRENT_OR_UNDATED"
                    or ("revision" in evidence and (
                        type(evidence["revision"]) is not int or evidence["revision"] <= 0))))):
            withheld = True
            if isinstance(evidence.get("source_urls"), list):
                withheld_urls.update(url for url in evidence["source_urls"] if isinstance(url, str))
            continue
        if (not archived and result.get("data_status") in {"VERIFIED", "PARTIAL"}
                and evidence.get("status") == "VERIFIED" and isinstance(evidence.get("source_urls"), list)):
            verified_sources.extend(url for url in evidence["source_urls"] if public_source_url(url))

    if withheld:
        # Render from a new result, including on replay. A mixed answer may
        # repeat a withheld fact in its prose, cards or nested references.
        result = {"answer": "HDVIA cần đối chiếu lại nguồn trước khi trả lời câu này.",
                  "data_status": "UNKNOWN", "confidence": "LOW", "knowledge_evidence": []}
        verified_sources = [url for url in verified_sources if url not in withheld_urls]
    return result, verified_sources, withheld


@interactive_provider_budget
@reuse_place_resolution
def _ai_query_analyze(query, *, chat_context=None):
    # The actual web adapter must recognize an exact reviewed inscription
    # envelope before it allocates an operational context. Keep other turns,
    # follow-ups and all source/STOP checks on the existing path.
    recovered = None
    if not chat_context and shared_knowledge_authority() and os.environ.get("HDVIA_PUBLISHED_COGNITION", "1") == "1":
        from reviewed_question_recovery import route_reviewed_inscription
        from knowledge_layer import load_typed_claims
        try:
            recovered = route_reviewed_inscription(query, load_typed_claims,
                lambda body: _analyze_before_evidence_check(body, chat_context=None))
        except (ValueError, TypeError, KeyError, OSError, RuntimeError, AttributeError):
            pass
    result, error = recovered if recovered is not None else _analyze_before_evidence_check(query, chat_context=chat_context)
    if isinstance(result, dict) and result.get("knowledge_evidence"):
        result, _, _ = _screen_chat_evidence(result)
    return result, error


def _analyze_before_evidence_check(query, *, chat_context=None):
    """Unified Hành Trình AI adapter with conversation understanding.

    The conversation layer first identifies intent/place and predicts useful
    follow-up questions. Journey Intelligence is then used when live weather,
    risk, route or itinerary context is needed. Curated knowledge is used for
    destination/history/culture/food/script questions.
    """
    original_query = (query or "").strip()
    q = " ".join(original_query.split())
    if not q:
        return None, "Hãy nhập địa điểm, câu hỏi hoặc lịch trình."

    from journey_operations import DAY_MARKER, DURATION, ROUTE_SEPARATOR, TOUR_REQUEST, explicit_tour_request, resolve_departure, supplied_tour
    supplied = supplied_tour(original_query)
    explicit_tour = explicit_tour_request(original_query)
    # Route explicit short festival lookups before the overview shortcut.
    if not (explicit_tour or supplied or chat_context) and len(q) <= 160 and "có hội " in q.casefold():
        from guide_language import canonical
        expanded = canonical(q)
        if "có lễ hội " in expanded.casefold():
            q = expanded
    routing_query = ("Lập lịch trình " + q) if explicit_tour and not supplied else q
    intents = conversation_engine.detect_intents(routing_query)
    primary_intent = "ITINERARY" if explicit_tour or supplied else conversation_engine._primary_intent(q, intents)
    from answer_photos import request_subject
    photo_subject = (request_subject(q, conversation_engine.recognition)
                     if not (explicit_tour or supplied or (chat_context or {}).get("journey_id")) else None)
    if photo_subject:
        primary_intent, intents = "MEDIA", ["MEDIA"]
    # Resolve a narrowly scoped, sourced fact before a city or a generic word
    # such as "hướng dẫn viên" can divert the request to operational services.
    from guide_field_references import field_reference_answer
    field = None if (photo_subject or explicit_tour or supplied or (chat_context or {}).get("journey_id")) else field_reference_answer(q)
    if field:
        primary_intent, intents = field["intent"], field["intents"]
    places = [] if field else ([photo_subject] if photo_subject else conversation_engine.resolve_places(q))
    from guide_reference import reference_reply
    from guide_dialogue import spoken_reference
    guide = None if explicit_tour or supplied or field else reference_reply(q) or reference_reply(spoken_reference(q))
    if not field and not guide and not explicit_tour and not supplied and not chat_context:
        from guide_dialogue import destination_fallback
        from guide_vietnam import reference as vietnam_reference
        guide = vietnam_reference(q) or destination_fallback(q)
    if photo_subject:
        guide = None
    if guide and guide.get("guide_help"):
        primary_intent, intents = "HELP", ["HELP"]
    # Centralize the route decision while retaining specialist handlers.
    cns_entities = [{"entity":p.get("name"),"name":p.get("name"),
                     "entity_type":p.get("entity_type") or p.get("type"),
                     "entity_id":p.get("entity_id"),"question":q} for p in places]
    cns = hdvia21_orchestrator.begin_user_request(routing_query,cns_entities,
                                                   primary_intent=primary_intent,intents=intents,
                                                   creates_itinerary=bool(supplied or explicit_tour))
    start_date = resolve_departure(original_query)
    if supplied or explicit_tour:
        chat_context = {}
    weather_intent = primary_intent == "WEATHER"
    service_advice = None
    def _attach_cns(payload):
        if isinstance(payload, dict):
            from answer_requirements import apply_detail_gaps, requested_details

            if (supplied or explicit_tour) and payload.get("days"):
                payload["journey_status"] = "PREPARED"
                if payload.get("data_status") == "ERROR":
                    payload["provider_data_status"] = payload["data_status"]
                    payload["data_status"] = "PARTIAL"
                    payload["answer"] = (payload.get("answer") or "") + (
                        "\nĐã chuẩn bị lịch trình. Dữ liệu nguồn ngoài chưa đủ để xác nhận mọi điều kiện.")
            if (not (supplied or explicit_tour or (chat_context or {}).get("journey_id"))
                    and payload.get("days")):
                for field in ("itinerary", "journey_id", "operations"):
                    payload.pop(field, None)
                payload["days"] = []
            if not (supplied or explicit_tour):
                payload = apply_detail_gaps(payload, requested_details(q))
            if (service_advice and not any(payload.get(k) for k in ("official_alerts","pending_clarification","error"))
                    and (payload.get("intent")=="ADMIN" or (
                        payload.get("data_status") in {"UNKNOWN","REFERENCE"}
                        and not payload.get("knowledge_evidence") and not payload.get("research_references")))):
                payload = {**service_advice, "query":q}
            if (guide and guide.get("additional_reference") and payload.get("intent") == "ADMIN"
                    and payload.get("data_status") == "VERIFIED" and not payload.get("official_alerts")
                    and not payload.get("error") and payload.get("answer")):
                payload = {**payload, "answer":payload["answer"]+"\n\n"+guide["additional_reference"],
                           "guide_sources":guide.get("guide_sources",[]), "supplement_status":"REFERENCE"}
            # A broad city overview may be partial while the named attraction
            # has its own source. Do not supersede reviewed or live evidence.
            city_only = (guide and guide.get("field_task") == "SITE_REFERENCE"
                         and (guide.get("intent") == "DESTINATION" or (
                             guide.get("specific_site") and guide.get("intent")=="GUIDE_SCRIPT"))
                         and payload.get("intent") in {"GENERAL_QA","DESTINATION","GUIDE_SCRIPT"}
                         and payload.get("data_status") == "PARTIAL"
                         and not payload.get("research_references")
                         and not payload.get("official_alerts"))
            from knowledge_claims import public_source_url
            guide_has_authority = guide and (
                payload.get("intent") != "FOOD" or not shared_knowledge_authority()
                or (guide.get("intent") == "FOOD" and guide.get("guide_sources")
                    and all(public_source_url(url) for url in guide["guide_sources"]))
            )
            if (guide_has_authority and (payload.get("data_status") in {"UNKNOWN", "REFERENCE"} or city_only)
                    and not any(payload.get(k) for k in ("pending_clarification", "official_alerts"))
                    and all(isinstance(row, dict) and row.get("status") == "REFERENCE"
                            and row.get("source") == "HDVIA Destination Catalog" and not row.get("source_urls")
                            for row in payload.get("knowledge_evidence") or [])
                    and not payload.get("error")):
                if city_only:
                    # Discard an auto-generated city dossier on this standalone
                    # reference turn. It is not a request to start a new tour.
                    payload = {"days": [], "places": [], "sources": guide["guide_sources"]}
                payload = _journey_ui_labels({
                    **payload, **guide,
                    "query": q, "ok": True, "intents": [guide["intent"]],
                    "knowledge_evidence": [], "data_status": "REFERENCE", "confidence": "MEDIUM",
                    "predicted_questions": guide["guide_choices"],
                })
            try:
                on_demand = None
                if (os.environ.get("VERCEL_ENV") == "production"
                        and has_request_context() and request.endpoint == "conversation_api"
                        and session.get("uid") and shared_knowledge_authority()
                        and not (supplied or explicit_tour or (chat_context or {}).get("journey_id"))
                        and payload.get("data_status") in {"PARTIAL", "UNKNOWN", "REFERENCE"}
                        and (payload.get("cognition") or {}).get("action") == "GUIDE_SCRIPT"):
                    from on_demand_guide_research import run
                    on_demand = lambda questions: run(questions, open_db=db)
                hdvia21_orchestrator.finalize_user_answer(cns,q,primary_intent,intents,places,payload,
                    gateway=ai_gateway,retain_feedback=os.environ.get("HDVIA_QA_ANSWER_FEEDBACK")=="1",
                    on_demand=on_demand)
            except Exception:
                # Observation only: never break an otherwise valid specialist response.
                cns["cognitive_control"] = {"status": "AUDIT_UNAVAILABLE"}
            payload["central_nervous_system"] = cns
        return payload
    if field:
        return _attach_cns(_journey_ui_labels(field)), None
    if (not (supplied or explicit_tour or chat_context or photo_subject) and shared_knowledge_authority()
            and os.getenv("HDVIA_PUBLISHED_COGNITION", "1") == "1"):
        from reviewed_question_recovery import reviewed_greeting
        from knowledge_layer import load_typed_claims
        try:
            response = reviewed_greeting(original_query, load_typed_claims, conversation_engine)
            if response:
                return _attach_cns(_journey_ui_labels(response)), None
        except (ValueError, TypeError, KeyError, OSError, RuntimeError, AttributeError):
            pass  # Normal routing will handle an unavailable or ambiguous FAQ.
    if photo_subject:
        return _attach_cns(conversation_engine.answer(q, allow_inline_research=False)), None
    if guide and guide.get("guide_help"):
        return _attach_cns({"data_status": "REFERENCE"}), None
    if not supplied and not explicit_tour and not (chat_context or {}).get("journey_id"):
        from guide_session import group_turn, time_window_check, transfer_window
        group = time_window_check(original_query) or group_turn(q, chat_context or {}) or transfer_window(q)
        if group:
            return _attach_cns(group), None
        from guide_dialogue import dispatch
        from guide_intent import official_visit_check
        verified_contact = official_visit_check(q)
        if verified_contact:
            return _attach_cns(verified_contact), None
        advice = dispatch(q)
        if (advice and advice.get("field_task") == "TRAVEL_BRIEF" and not chat_context
                and not field and not photo_subject and not advice.get("official_alerts")):
            from curated_question_scope import reviewed_dish
            reviewed = reviewed_dish(original_query, conversation_engine)
            if reviewed:
                return _attach_cns(_journey_ui_labels(reviewed)), None
        if advice and advice.get("field_task") not in {"SAILING_CHECK", "SERVICE_CHECK", "MIXED_CHECK"}:
            return _attach_cns(advice), None
        if not advice:
            from guide_followup import short_visit
            visit = short_visit(q, chat_context or {}, places)
            if visit:
                return _attach_cns(visit), None
        if not advice and not guide:
            from guide_retrieval import topic_reference
            from guide_intent import natural_reference
            guide = topic_reference(q) or natural_reference(q)
        service_advice = advice
    route_policy = cns["request_route"]
    journey_like = route_policy["journey_like"] and not service_advice
    from chat_context import DAY as tour_day
    mutation_like = bool(re.search(r"\b(?:thêm|them|bỏ|bo|xóa|xoa|chuyển|chuyen|đổi|doi|sang|qua)\b", q.lower())) and bool(tour_day.search(q))

    # Journey Memory: when a follow-up omits the place name (e.g.
    # "Ngày 2 mưa thì làm sao?"), reuse the latest saved journey as context.
    remembered_journey = None
    if chat_context is not None:
        # The signed token is specific to this conversation and user. Never
        # reuse the globally latest journey from another browser conversation.
        scoped_id = chat_context.get("journey_id")
        if scoped_id:
            try:
                u = current_user()
                if u:
                    c = db()
                    try:
                        row = c.execute("SELECT result_json,itinerary FROM journeys WHERE id=? AND user_id=?", (scoped_id,u["id"])).fetchone()
                    finally:
                        c.close()
                    if row:
                        remembered_journey = json.loads(row["result_json"])
                        remembered_journey["itinerary"] = row["itinerary"]
            except Exception:
                remembered_journey = None
    elif not places and not has_unqualified_person(q) and (weather_intent or journey_like):
        try:
            u = current_user()
            if u:
                remembered_journey = _load_latest_journey_for_user(u)
        except Exception:
            remembered_journey = None

    if chat_context and chat_context.get("journey_id") and not remembered_journey:
        return _attach_cns({"ok": True, "intent": primary_intent, "answer": "Không tìm thấy hành trình đang mở. Bạn hãy mở lại chương trình hoặc gửi nội dung tour.", "places": [], "days": [], "data_status": "UNKNOWN"}), None

    if remembered_journey and not supplied:
        _refresh_tour_briefing(remembered_journey)
        from chat_context import operational_followup, replan_departure, tour_scope_clarification
        if chat_context and chat_context.get("journey_id"):
            from guide_dialogue import party_update, party_answer
            update = party_update(q)
            if update:
                existing = {k:v for k,v in chat_context.get("party", {}).items() if not k.startswith(("ride_", "room_"))}
                new_party, answer = party_answer({**existing, **update}, remembered_journey)
                return _attach_cns({"ok": True, "intent": "TOURIST_PROFILE", "answer": answer,
                    "places": [], "days": [], "data_status": "REFERENCE", "_party": new_party,
                    "_reuse_context_journey": True}), None
            numbers = [d["day"] for d in remembered_journey.get("days", []) if type(d.get("day")) is int]
            if numbers:
                q = re.sub(r"\bngày cuối(?: cùng)?\b(?!\s+(?:tuần|tháng|năm))", f"ngày {max(numbers)}", q, flags=re.I)
                q = re.sub(r"^(ngày \d+) (?:nên làm gì|làm gì|có gì)[?!.]*$", r"\1 đi đâu", q, flags=re.I)
            from guide_followup import followup, focus_query
            from guide_session import addition
            focused = focus_query(q)
            clarification = tour_scope_clarification(focused, remembered_journey, conversation_engine.recognition(focused))
            if clarification:
                return _attach_cns({"ok": True, "intent": primary_intent, "answer": clarification,
                                    "places": [], "days": [], "data_status": "UNKNOWN",
                                    "_reuse_context_journey": True}), None
            from guide_operations import field_answer
            from guide_field_checks import field_check
            from guide_mixed import mixed_check
            operation = mixed_check(q) or field_answer(q) or field_check(q)
            if operation and operation["field_task"] not in {"SAILING_CHECK", "SERVICE_CHECK", "MIXED_CHECK"}:
                return _attach_cns({**operation, "_reuse_context_journey":True}), None
            service_advice = operation
            view = {**remembered_journey, "_followup_day": chat_context.get("_followup_day"),
                    "_spoken_day": chat_context.get("_spoken_day")}
            answer = addition(q, view) or followup(q, view, chat_context.get("party") or {})
            if answer:
                return _attach_cns(answer), None
        replanned = replan_departure(q, remembered_journey, _safe_journey_analyze)
        if replanned is not None:
            result, error = replanned
            if result and not error and chat_context and chat_context.get("journey_id"):
                result["_proposed_departure"] = (result.get("operations") or {}).get("start_date")
            return _attach_cns(result), error
        scoped_answer = operational_followup(q, remembered_journey, current_route_review=True, party=(chat_context or {}).get("party"))
        if scoped_answer:
            result = _merge_conversation_result(remembered_journey, scoped_answer)
            if scoped_answer.get("_party"):
                result["_party"] = scoped_answer["_party"]
            result["query"] = q
            if chat_context:
                result["_reuse_context_journey"] = True
            return _attach_cns(result), None
        if mutation_like and (remembered_journey.get("operations") or {}).get("kind") == "SUPPLIED_TOUR":
            result = _merge_conversation_result(remembered_journey, {"intent": "ITINERARY",
                "answer": "Chưa sửa chương trình gốc. Hãy xác nhận phương án thay đổi với điều hành trước khi lập lịch trình đề xuất riêng."})
            result["query"] = q
            if chat_context:
                result["_reuse_context_journey"] = True
            return _attach_cns(result), None

    if not supplied and not remembered_journey:
        from journey_engine.micro_site import micro_site_answer
        site_answer = micro_site_answer(original_query)
        if site_answer is not None:
            return _attach_cns(_journey_ui_labels(site_answer)), None

    structured_tour = supplied or explicit_tour and bool(DAY_MARKER.search(original_query) or ROUTE_SEPARATOR.search(original_query))
    if not (structured_tour or remembered_journey):
        scoped_result = conversation_engine._identity_scoped_answer(q, primary_intent, intents, places)
        if scoped_result is not None:
            if not (explicit_tour or chat_context) and scoped_result.get("knowledge_evidence"):
                from curated_question_scope import prefer_active_profile
                scoped_result = prefer_active_profile(original_query, scoped_result) or scoped_result
            if not (explicit_tour or chat_context) and scoped_result.get("data_status") == "UNKNOWN":
                from reviewed_question_recovery import retry_scoped_variant
                try:
                    scoped_result = retry_scoped_variant(original_query, scoped_result, conversation_engine) or scoped_result
                except (ValueError, TypeError, KeyError, OSError, RuntimeError, AttributeError):
                    pass  # Retain the scoped miss if replay cannot verify the original record.
            return _attach_cns(_journey_ui_labels(scoped_result)), None

    if primary_intent == "WEATHER" and places and not remembered_journey:
        # Weather is a multi-destination request when the user names several places.
        # Preserve every resolved place instead of silently collapsing to places[0].
        weather_itinerary = "\n".join(f"Ngày {i+1}: {p['name']}" for i, p in enumerate(places))
        place_title = " – ".join(p["name"] for p in places[:3])
        # Forecast requests need weather and risk data first, not synchronous
        # encyclopedia, image and unrelated external research. Preserve the
        # same point-level forecast, risk and weather-watch contracts.
        result, error = _safe_journey_analyze(f"Thời tiết {place_title}", weather_itinerary, start_date=start_date, quick_plan=True)
        if result is not None:
            if not result.get("places"):
                result["places"] = places
            result = _merge_conversation_result(
                result, conversation_engine.answer(original_query, journey=result, allow_inline_research=False),
                include_schedule=False,
            )
            result["intent"] = "WEATHER"
            if not result.get("destination_context") and places:
                result["destination_context"] = _destination_context_for_places(
                    places, prefer_curated=True, allow_live_research=False, defer_media=True
                )
        return _attach_cns(result), error

    if supplied:
        result, error = _safe_journey_analyze("Hồ sơ tác nghiệp HDV", original_query, start_date=start_date, quick_plan=True)
        if result is not None:
            ops = result.get("operations") or {}
            result["intent"] = "ITINERARY"
            from journey_operations import guide_decision_answer
            result["answer"] = guide_decision_answer(result)
            result["query"] = original_query
        return _attach_cns(result), error

    if mutation_like and remembered_journey:
        try:
            base_itinerary = remembered_journey.get("itinerary") or "\n".join(
                f"Ngày {d.get('day')}: {d.get('text','')}" for d in remembered_journey.get("days",[])
            )
            edit = re.sub(r"\s+(?:(?:giúp|cho) (?:tôi|mình|anh)|nhé|nha|với)[.!?]*$", "", q, flags=re.I)
            mutation = engine.mutate_journey(base_itinerary, edit)
            if not mutation.get("changed") and (mutation.get("clarification") or mutation.get("notes")):
                reason = (mutation.get("clarification") or {}).get("message") or " ".join(mutation["notes"])
                return _attach_cns({"ok":True, "intent":"ITINERARY","answer":reason + " Lịch cũ vẫn được giữ nguyên.",
                                    "days":[], "places":[], "data_status":"REFERENCE", "_reuse_context_journey":True}),None
            if mutation.get("changed"):
                title = remembered_journey.get("title") or "Hành Trình AI"
                result, error = _safe_journey_analyze(title, mutation["itinerary"], quick_plan=True)
                if result is not None:
                    result["mutation"] = {"changed":True,"notes":mutation.get("notes",[]),"itinerary":mutation["itinerary"]}
                    result = _merge_conversation_result(result, conversation_engine.answer(q, journey=result, allow_inline_research=False))
                    # _safe_journey_analyze already resolved destination context.
                return _attach_cns(result), error
        except Exception:
            app.logger.exception("Journey edit could not be prepared")
            return _attach_cns({"ok":True, "intent":"ITINERARY", "answer":"Mình chưa tạo được bản đề xuất. Lịch cũ vẫn được giữ nguyên. Bạn cho biết ngày và điểm muốn đổi nhé.",
                                "days":[], "places":[], "data_status":"UNKNOWN", "_reuse_context_journey":True}), None

    brief = DURATION.sub("", TOUR_REQUEST.sub("", original_query)).strip(" .,:;!?-")
    has_tour_input = explicit_tour and bool(brief) and brief.casefold() != "mới"
    if journey_like and not has_tour_input and not places and not remembered_journey:
        return _attach_cns({"ok": True, "intent": primary_intent, "answer": "Bạn hãy gửi chương trình tour hoặc cho biết điểm xuất phát, điểm đến và ngày khởi hành để HDVIA phân tích.", "places": [], "days": [], "data_status": "UNKNOWN", "confidence": "LOW", "predicted_questions": []}), None
    if journey_like and not (not places and has_unqualified_person(q)) and not remembered_journey:
        title = places[0]["name"] if places else "Phân tích Hành Trình AI"
        result, error = _safe_journey_analyze(title, original_query, start_date=start_date, quick_plan=explicit_tour)
        if result is not None:
            result = _merge_conversation_result(
                result, conversation_engine.answer(routing_query, journey=result, allow_inline_research=not explicit_tour),
                include_schedule=route_policy["creates_itinerary"],
            )
            if explicit_tour:
                result["query"] = q
                result["recommendations"] = list(result.get("recommendations") or []) + [
                    "Đây là khung lịch trình đề xuất; kiểm tra lại giờ mở cửa, thời tiết và thời gian di chuyển trước khi đi."
                ]
                from journey_operations import guest_guidance_text, proposal_schedule_text
                guidance = list(filter(None, (proposal_schedule_text(result), guest_guidance_text(result))))
                if guidance:
                    result["answer"] = "\n\n".join(filter(None, [result.get("answer"), *guidance]))
            # _safe_journey_analyze already resolved destination context.
        return _attach_cns(result), error

    # A place-less follow-up can still be answered against the remembered journey.
    # This keeps the conversation anchored to the active tour instead of falling
    # back to generic knowledge search.
    if remembered_journey:
        result = conversation_engine.answer(q, journey=remembered_journey)
        result = _merge_conversation_result(remembered_journey, result)
        result["query"] = q
        result["title"] = remembered_journey.get("title") or "Hành Trình AI"
        if not result.get("destination_context"):
            result["destination_context"] = _destination_context_for_places(result.get("places") or places)
        result["unified_intelligence"] = build_unified_view(result, q)
        if chat_context:
            result["_reuse_context_journey"] = True
        return _attach_cns(result), None

    # Stable knowledge questions do not need a synthetic itinerary or live weather.
    # Operational/compound requests keep the existing live path. The explicit
    # research controls and scheduled acquisition workflows remain available.
    # A local reference lookup must not load route/weather data or create a tour.
    # Keep the normal knowledge lookup, including verified claims, ahead of local fallback.
    stable_fast_path = route_policy["stable_fast_path"] or bool(
        guide and guide.get("guide_sources") and not weather_intent and not remembered_journey
        and guide.get("intent") not in {"CURRENT_STATUS", "RISK", "PLAN_B", "ROUTE", "ITINERARY"}
    )
    if not stable_fast_path and primary_intent == "GENERAL_QA" and len(places) == 1:
        from knowledge_recognition import normalize

        recognized = conversation_engine.recognition(q)
        mentions = recognized["mention_spans"]
        stable_fast_path = (recognized["purpose"] == "LOOKUP" and len(mentions) == 1
                            and mentions[0]["entity_id"] == places[0].get("entity_id")
                            and (mentions[0]["start"], mentions[0]["end"]) == (0, len(normalize(q).split())))
    journey_context = None
    needs_operational_context = not stable_fast_path and bool(weather_intent or service_advice)
    if places and needs_operational_context:
        context_itinerary = "\n".join(f"Ngày {i+1}: {p['name']}" for i, p in enumerate(places))
        place_title = " – ".join(p["name"] for p in places[:3])
        # A verification question needs alerts, not synchronous enrichment
        # of destination profiles. Use the same fast path as a forecast.
        journey_context, _ = _safe_journey_analyze(place_title, context_itinerary, quick_plan=bool(service_advice))
    result = conversation_engine.answer(q, journey=journey_context, allow_inline_research=needs_operational_context)
    if journey_context:
        # Keep the existing Journey Intelligence contract while replacing only
        # conversational fields. Do not overwrite route/weather/risk/Plan B.
        journey_context = _merge_conversation_result(journey_context, result, include_schedule=False)
        if not journey_context.get("places") and result.get("places"):
            journey_context["places"] = result["places"]
        journey_context["title"] = journey_context.get("title") or places[0]["name"]
        journey_context["query"] = q
        # _safe_journey_analyze already resolved destination context; do not repeat live research.
        journey_context["unified_intelligence"] = build_unified_view(journey_context, q)
        _queue_knowledge_update(journey_context)
        return _attach_cns(journey_context), None
    _queue_knowledge_update(result)
    result = _journey_ui_labels(result)
    result["title"] = "Hành Trình AI"
    result["days"] = []
    result["weather"] = {}
    result["risk_map"] = {}
    result["risks"] = []
    result["recommendations"] = ["Chọn một câu hỏi gợi ý để HDVIA phân tích tiếp."]
    result["destination_context"] = _destination_context_for_places(
        result.get("places") or [], allow_live_research=needs_operational_context,
        defer_media=not needs_operational_context,
    )
    brain_places = result.get("places") or places
    brain_name = (brain_places[0].get("name") if brain_places and isinstance(brain_places[0], dict) else None) or q
    brain_profile = {
        "sources": result.get("sources", []),
        "confidence": result.get("confidence", "UNKNOWN"),
        "status": result.get("data_status", "UNKNOWN"),
        "evidence": result.get("knowledge_evidence", []),
        "knowledge_evidence": result.get("knowledge_evidence", []),
        "requested_dimensions": (result.get("query_contract") or {}).get("requested_dimensions", []),
        "guest_profile": result.get("guest_profile", {}),
        "operational": result.get("operational", {}),
        "related_entities": result.get("related_entities", []),
        "highlights": result.get("highlights", []),
        "verified_facts": result.get("verified_facts", []),
    }
    result["travel_brain"] = build_travel_brain(brain_name, query=q, profile=brain_profile, weather=result.get("weather",{}))
    result["confidence"] = result.get("confidence", "LOW")
    result["unified_intelligence"] = build_unified_view(result, q)
    return _attach_cns(result), None


def _journey_english(data):
    """Language affects presentation only, never the stored result or request identity."""
    return isinstance(data, dict) and data.get("response_language", data.get("lang")) == "en"


def _journey_for_display(result):
    """Project calendar dates without changing the stored schedule or forecast."""
    if not result or not result.get("start_date") or (result.get("operations") or {}).get("kind") == "SUPPLIED_TOUR":
        return result
    from datetime import date
    try:
        first = date.fromisoformat(result["start_date"])
    except (TypeError, ValueError):
        return result
    days = []
    for day in result.get("days") or []:
        n = day.get("day")
        if type(n) is int and 1 <= n <= (date.max - first).days + 1:
            day = {**day, "visit_date": (first + timedelta(days=n - 1)).isoformat()}
        days.append(day)
    return {**result, "days": days}


# Register the default workspace first so url_for("journey") builds /hanh-trinh.
@app.route(ASSISTANT_PATH, methods=["GET", "POST"], defaults={"unified": True})
@app.route("/journey",methods=["GET","POST"])
@app.route("/hoi-hdvia", methods=["GET", "POST"], defaults={"view": "ask"})
@app.route("/kham-pha", methods=["GET", "POST"], defaults={"view": "discover"})
@app.route("/thuyet-minh", methods=["GET", "POST"], defaults={"view": "narration"})
@app.route("/hanh-trinh", methods=["GET", "POST"], defaults={"view": None})
@login_required
@permission_required("journey.analyze")
def journey(view=None, unified=False):
    view = view or request.args.get("view")
    mode = request.args.get("mode") or view or ("journey" if request.path == "/hanh-trinh" else None)
    mode = mode if mode in ASSISTANT_MODES else "auto"
    journey_id=None
    result=None
    error=None
    query = request.args.get("q","").strip()[:50000] if request.method == "GET" else ""
    title="Hành trình mới"
    itinerary=""
    archived = False
    if request.method == "GET" and "saved" in request.args:
        journey_id = request.args.get("saved", type=int)
        if journey_id is None or not 0 < journey_id < 2**63:
            return "Không tìm thấy hành trình.", 404
        c = db()
        try:
            saved = c.execute(
                "SELECT title,itinerary,result_json FROM journeys WHERE id=? AND user_id=?",
                (journey_id, current_user()["id"]),
            ).fetchone()
        finally:
            c.close()
        if not saved:
            return "Không tìm thấy hành trình.", 404
        snapshot = json.loads(saved["result_json"])
        itinerary = saved["itinerary"]
        # Only reopen the saved schedule. Time-sensitive observations require a fresh request.
        result = {"title": saved["title"], "intent": "ITINERARY", "places": snapshot.get("places") or [],
                  "days": [{"day": row.get("day"), "places": row.get("places") or []}
                           for row in snapshot.get("days") or []]}
        stored_operations = snapshot.get("operations")
        if isinstance(stored_operations, dict) and stored_operations.get("kind") == "SUPPLIED_TOUR":
            # Preserve confirmed schedule metadata without restoring provider observations or route geometry.
            result["operations"] = {
                "kind": "SUPPLIED_TOUR",
                "days": [
                    {"day": row.get("day"), "date": row["date"]}
                    for row in stored_operations.get("days") or []
                    if isinstance(row, dict) and isinstance(row.get("date"), str)
                ],
            }
        elif snapshot.get("start_date"):
            result["start_date"] = snapshot["start_date"]
        archived = True
    # GET renders the authenticated workspace before any potentially slow
    # AI/provider work. The existing CSRF-protected conversation POST handles
    # an explicitly submitted homepage search after the browser has painted.
    if request.method == "GET" and "journey_session_id" not in session:
        session["journey_session_id"] = uuid.uuid4().hex
    if request.method=="POST":
        try:
            if not require_csrf():
                # A stale/rotated browser session can invalidate an older form token.
                # Return a fresh form instead of a bare 400 so the user can retry safely.
                return render_template("journey_csrf_error.html", csrf_token=csrf_token()), 400
            query=request.form.get("query","").strip()
            # Backward compatibility for older saved/bookmarked form submissions.
            if not query:
                title=request.form.get("title","Hành trình mới")
                itinerary=request.form.get("itinerary","")
                start_date=request.form.get("start_date", "").strip() or None
                result, error = _safe_journey_analyze(title, itinerary, start_date=start_date)
                # Analysis already enriched the resolved stops. A second lookup would
                # overwrite local context and trigger avoidable online research.
            else:
                from english_request import route_english_request
                result, error = _ai_query_analyze(route_english_request(query), chat_context={})
                title = result.get("title","Hành trình AI") if result else "Hành trình AI"
                itinerary = query
            if _has_journey_program(result, error, explicit=not query):
                try:
                    u=current_user(fresh=True)
                    if not u:
                        return redirect(url_for("login", next=page_location()[0]))
                    c=db()
                    try:
                        if not _lock_journey_owner(c, u["id"], session.get("session_version", 1)):
                            return redirect(url_for("login", next=page_location()[0]))
                        cur=c.execute("INSERT INTO journeys(user_id,title,itinerary,result_json,created_at) VALUES(?,?,?,?,?)",
                                  (u["id"], result.get("title",title), itinerary, json.dumps(result,ensure_ascii=False), now()))
                        c.commit()
                        journey_id=cur.lastrowid
                    finally:
                        c.close()
                    try:
                        log(u["id"],"JOURNEY_ANALYZED","JOURNEY")
                    except Exception:
                        pass
                except Exception as exc:
                    # Analysis is still useful even when the ephemeral Vercel SQLite store is unavailable.
                    error = "Phân tích thành công nhưng chưa lưu được lịch sử. Bạn có thể tiếp tục xem kết quả."
            if error:
                flash("Không thể hoàn tất phân tích hành trình. Sếp kiểm tra lại dữ liệu và thử lại.")
        except Exception as exc:
            traceback.print_exc()
            result=None
            error="Không thể hoàn tất phân tích hành trình. Bạn vui lòng thử lại sau."
    try:
        workspace = workspace_view(result, journey_id)
        if journey_id:
            workspace["context_token"] = issue_context(
                app.secret_key, current_user()["id"], session.get("session_version", 1),
                result, journey_id, retained_journey_id=journey_id,
            )
        recent = None
        from journey_delay_view import delay_cards
        trial_cards = delay_cards(result) if request.method == "POST" and not (archived or error) else []
        display_result = _journey_for_display(result)
        if display_result and request.method == "POST" and _journey_english(request.form):
            from journey_language import english_summary
            display_result = {**display_result, "answer": english_summary(display_result, workspace)
                              + "\n\n" + (display_result.get("answer") or "")}
        response = app.make_response(render_template(
            "journey.html", recent_journey=recent, view=view, view_title=JOURNEY_VIEW_TITLES.get(view), result=display_result, journey_error=error, delay_cards=trial_cards,
            hdvia_trial=os.environ.get("VERCEL_ENV") == "preview",
            assistant_mode=mode, assistant_active=True, index_page=False,
            assistant_form_action=ASSISTANT_PATH if request.endpoint != "journey" else page_location()[0],
            workspace_data=workspace, query=query, initial_query=bool(request.method == "GET" and query),
            original_itinerary=itinerary if archived or (result or {}).get("operations", {}).get("kind") == "SUPPLIED_TOUR" else None,
            reliability_notice=answer_reliability_notice(result), saved_workspace=archived,
            offline_journey_id=journey_id if archived else None,
        ))
        response.headers["Cache-Control"] = "no-store"
        return response
    except Exception:
        app.logger.exception("Journey workspace rendering failed")
        # Final safety net: never turn a journey analysis failure into a blank
        # Vercel 500 page. The analysis form remains usable even if a template
        # receives an unexpected/partial result from the engine.
        fallback = """<!doctype html><html lang='vi'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'><title>HDVIA — Phân tích hành trình</title><style>body{font-family:Arial,sans-serif;max-width:900px;margin:40px auto;padding:0 20px;color:#172033}textarea,input{width:100%;box-sizing:border-box;padding:12px;margin:8px 0;border:1px solid #ccd3df;border-radius:8px}textarea{min-height:180px}button{padding:12px 18px;border:0;border-radius:8px;background:#1769e0;color:#fff;font-weight:600}.alert{padding:12px;border-radius:8px;background:#fff3cd;margin-bottom:16px}.back{display:inline-block;margin-bottom:20px}</style></head><body><a class='back' href='/'>← Về HDVIA</a><h1>Phân tích hành trình</h1><div class='alert'>HDVIA chưa thể hiển thị đầy đủ kết quả ở lần này. Bạn có thể giữ nguyên nội dung và bấm phân tích lại.</div><form method='post'>
        <input type='hidden' name='csrf_token' value='{{ retry_csrf }}'>
        {% if query or request.form.get('query') %}
          <textarea name='query' required aria-label='Câu hỏi'>{{ query or request.form.get('query') }}</textarea>
        {% else %}
          <input name='title' value='{{ request.form.get("title", title) }}' required aria-label='Tên hành trình'>
          <input type='date' name='start_date' value='{{ request.form.get("start_date", "") }}' aria-label='Ngày khởi hành'>
          <textarea name='itinerary' required aria-label='Lịch trình'>{{ itinerary }}</textarea>
        {% endif %}
        <button type='submit'>Phân tích lại</button></form></body></html>"""
        return render_template_string(fallback, retry_csrf=csrf_token(), query=query, title=title, itinerary=itinerary), 200



@app.post("/api/v1/journey/document")
@login_required
@permission_required("journey.analyze")
def journey_document_api():
    """Private text extraction; never store the uploaded binary or execute document content."""
    if not require_csrf():
        return jsonify({"ok": False, "error": "Phiên bảo mật đã hết hạn."}), 400
    from journey_document import DocumentError, MAX_BYTES, extract_document_bounded
    upload = request.files.get("document")
    if not upload or len(request.files) != 1:
        return jsonify({"ok": False, "error": "Chọn một tài liệu để đọc."}), 400
    try:
        text = extract_document_bounded(upload.filename, upload.stream.read(MAX_BYTES + 1))
    except DocumentError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 422
    return jsonify({"ok": True, "text": text})


def _has_journey_program(result, error, *, explicit=False):
    return bool(result and not error and not result.get("pending_clarification")
                and result.get("days") and result.get("places")
                and (explicit or result.get("intent") == "ITINERARY" or result.get("mutation")))


def _conversation_receipt(connection, user_id, key):
    return connection.execute(
        "SELECT id,itinerary,result_json,created_at,conversation_request_digest FROM journeys "
        "WHERE user_id=? AND conversation_request_key=?", (user_id, key),
    ).fetchone()


@app.post("/api/v1/conversation")
@login_required
@permission_required("journey.analyze")
def conversation_api():
    """Realtime chat adapter for the unified HDVIA journey assistant.

    Keeps the existing specialist engines and permissions; the browser receives
    JSON and updates the conversation without navigating or reloading the page.
    """
    if not require_csrf():
        return jsonify({"ok": False, "error": "Phiên bảo mật đã hết hạn. Vui lòng tải lại trang."}), 400
    body = request.get_json(silent=True) or {}
    if not isinstance(body, dict):
        return jsonify({"ok": False, "error": "Yêu cầu không hợp lệ."}), 400
    raw_message = body.get("message")
    message = raw_message if isinstance(raw_message, str) else ""
    if len(message) > 50000 or "\x00" in message:
        return jsonify({"ok": False, "error": "Nội dung vượt giới hạn hoặc chứa ký tự không hợp lệ."}), 400
    if not message.strip():
        return jsonify({"ok": False, "error": "Bạn hãy nhập nội dung cần HDVIA hỗ trợ."}), 400
    request_id = body.get("request_id")
    if request_id is not None and (not isinstance(request_id, str) or
            not re.fullmatch(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", request_id)):
        return jsonify({"ok": False, "error": "Mã yêu cầu không hợp lệ."}), 400
    context_token = body.get("context_token")
    confirmation = body.get("departure_confirmation")
    change_confirmation = body.get("change_confirmation")
    if change_confirmation is not None and (confirmation is not None or not isinstance(change_confirmation, str) or len(change_confirmation) > 1024):
        return jsonify({"ok": False, "error": "Xác nhận thay đổi không hợp lệ."}), 400
    try:
        started = time.perf_counter()
        user = current_user()
        if not user:
            return jsonify({"ok": False, "error": "Phiên đăng nhập đã hết hiệu lực."}), 401
        sv = session.get("session_version", 1)
        request_key = request_digest = None
        if request_id:
            session_id = session.get("journey_session_id")
            if not session_id:
                return jsonify({"ok": False, "error": "Vui lòng tải lại trang Hành trình để gửi yêu cầu."}), 400
            request_key = hashlib.sha256(f"{session_id}:{sv}:{request_id}".encode()).hexdigest()
            request_scope = [message, context_token]
            if confirmation is not None:
                request_scope.append(confirmation)
            if change_confirmation is not None:
                request_scope.append({"change_confirmation": change_confirmation})
            request_digest = hashlib.sha256(json.dumps(request_scope, ensure_ascii=False).encode()).hexdigest()
            c = db()
            try:
                receipt = _conversation_receipt(c, user["id"], request_key)
            finally:
                c.close()
            if receipt:
                return _replay_conversation(receipt, request_digest, user["id"], sv, message)

        context_started = time.perf_counter()
        context = read_context(app.secret_key, context_token, user["id"], sv)
        # Only the intent adapter sees a translated copy. Receipts, user
        # messages, supplied schedules and confirmation tokens stay verbatim.
        from english_request import route_english_request
        routed = (route_english_request(message)
                  if confirmation is None and change_confirmation is None else message)
        # Only local recognition is used for this gate; the specialist engine
        # still performs its normal retrieval/verification for the actual query.
        explicit_subject = False
        explicit_places = []
        if context or routed.casefold().startswith("chuyển sang "):
            recognized = conversation_engine.recognition(routed)
            explicit_subject = bool(recognized.get("entities") or recognized.get("ambiguities") or recognized.get("unresolved_specific") or has_unqualified_person(routed))
            if not recognized.get("ambiguities") and not recognized.get("unresolved_specific"):
                explicit_places = [entity["name"] for entity in recognized.get("entities", [])
                                   if entity.get("is_geographic")
                                   and entity.get("recognition_status") != "PENDING_OFFICIAL_RECONCILIATION"]
        from chat_context import departure_answer, issue_departure_proposal, valid_departure_proposal
        from journey_operations import explicit_tour_request, requested_departure, supplied_tour
        departure = requested_departure(message) if confirmation is not None else None
        if confirmation is not None and (
            not valid_departure_proposal(app.secret_key, confirmation, user["id"], sv,
                                         context.get("journey_id"), departure)
            or message != f"Xác nhận khởi hành {departure}"
        ):
            return jsonify({"ok": False, "error": "Đề xuất đã hết hiệu lực. Hãy phân tích lại ngày khởi hành."}), 409
        new_tour = supplied_tour(routed) or explicit_tour_request(routed)
        effective, scoped, clarification = (routed, False, "") if new_tour else contextualize(
            routed, context, explicit_subject, explicit_places=explicit_places,
        )
        if change_confirmation is not None and (not scoped or not context.get("journey_id")):
            return jsonify({"ok": False, "error": "Hãy mở lại hành trình để xác nhận đề xuất."}), 409
        if clarification:
            return jsonify({"ok": True, "message": message, "answer": clarification,
                            "predicted_questions": [], "context_token": body.get("context_token") if context else "",
                            "result": {}, "workspace": {}, "replace_workspace": False})
        analysis_started = time.perf_counter()
        from guide_dialogue import food_followup, party_update, grouping, compact
        use_profile = context.get("party") and not new_tour and not context.get("journey_id") and (
            party_update(message) or grouping(compact(message), context["party"]))
        food_reply = food_followup(message, context) if context.get("food_scope") and not new_tour and not scoped else None
        visit_context = not new_tour and not explicit_subject and (context.get("reference_scope") or {}).get("short_visit")
        if food_reply:
            result, error = food_reply, None
        else:
            from request_timing import trace_phases
            with trace_phases(request.environ.get("hdvia.performance")):
                result, error = _ai_query_analyze(
                    effective, chat_context=context if scoped or use_profile or visit_context else {})
        if context and result and result.get("guide_help"):
            from guide_reference import reference_reply
            from guide_dialogue import spoken_reference
            result.update(reference_reply(spoken_reference(effective), context) or {})
        analysis_finished = time.perf_counter()
        timing = request.environ.get('hdvia.performance')
        if timing is not None:
            timing['ai_ms'] = (analysis_finished - started) * 1000
            timing['context_ms'] = (analysis_started - context_started) * 1000
            timing['analysis_ms'] = (analysis_finished - analysis_started) * 1000
        if error and not result:
            return jsonify({"ok": False, "error": "Hiện chưa thể hoàn tất yêu cầu. Bạn vui lòng thử lại."}), 503
        result = result or {}
        party = result.pop("_party", None)
        day_focus = result.pop("_followup_day", None)
        spoken_day = result.pop("_spoken_day", None)
        # Revalidate after potentially long AI processing before any write.
        user = current_user(fresh=True)
        if not user:
            return jsonify({"ok": False, "error": "Phiên đăng nhập đã hết hiệu lực. Vui lòng đăng nhập lại."}), 401
        status = result.get("data_status")
        reference_started = time.perf_counter()
        if not scoped and not result.get("field_task") and not result.get("guide_choices") and status in {"UNKNOWN","REFERENCE","CANDIDATE"} and result.get("intent") not in {
                "WEATHER","CURRENT_STATUS","RISK","PLAN_B","ITINERARY","ROUTE"}:
            reference = hdvia21_orchestrator.answer_reference(effective, conversation_engine.recognition(effective))
            if reference:
                result["research_references"] = [reference]
                result["answer"] = (result.get("answer") or "") + (
                    "\nTài liệu đang chờ kiểm chứng: " + reference["title"] +
                    " (Wikipedia). Nội dung liên quan đến câu hỏi vẫn cần được xác minh."
                )
        from answer_presentation import present_answer
        result = present_answer(result, message)
        reference_finished = time.perf_counter()
        if timing is not None:
            timing["reference_ms"] = (reference_finished - reference_started) * 1000
        profile = (result.get("central_nervous_system") or {}).get("language_profile")
        if profile:
            outcome = {"VERIFIED":"success","LIVE":"success","UNKNOWN":"unresolved"}.get(status,"partial")
            language = hdvia21_orchestrator.language
            try:
                language.record_learning_signal(Path(RUNTIME_DIR), language.learning_signal(profile,outcome=outcome))
            except OSError:
                app.logger.warning("Language learning signal could not be saved")
        result["predicted_questions"] = result.get("guide_choices") or relevant_suggestions(result, effective)
        if isinstance(result.get("unified_intelligence"), dict):
            result["unified_intelligence"]["followups"] = result["predicted_questions"]
        reuse_journey = result.pop("_reuse_context_journey", False)
        journey_id = context.get("journey_id") if scoped and reuse_journey else None
        proposed_departure = result.pop("_proposed_departure", None)
        confirmed_departure = confirmation is not None and proposed_departure == departure
        if confirmation is not None and not confirmed_departure:
            return jsonify({"ok": False, "error": "Chưa xác nhận được ngày khởi hành mới."}), 409
        proposal = None
        if proposed_departure and not confirmed_departure:
            proposal = {"date": proposed_departure, "token": issue_departure_proposal(
                app.secret_key, user["id"], sv, context["journey_id"], proposed_departure,
            )}
        change = result.get("mutation") or {}
        change_proposal = None
        if change.get("changed") and scoped and context.get("journey_id") and _has_journey_program(result, error):
            if change_confirmation is None:
                result["answer"] = "Đề xuất điều chỉnh, chưa lưu thay đổi.\n" + change["itinerary"] + "\nBạn muốn xác nhận phương án này hay giữ lịch cũ?"
            else:
                result["answer"] = "Lịch sau khi xác nhận\n" + change["itinerary"]
            scope_digest = hashlib.sha256(json.dumps([effective, change["itinerary"]], ensure_ascii=False).encode()).hexdigest()
            change_scope = "mutation:" + scope_digest
            if change_confirmation is None:
                change_proposal = {"token": issue_departure_proposal(
                    app.secret_key, user["id"], sv, context["journey_id"], change_scope,
                ), "message": message}
            elif not valid_departure_proposal(app.secret_key, change_confirmation, user["id"], sv,
                                              context["journey_id"], change_scope):
                return jsonify({"ok": False, "error": "Nội dung đề xuất đã đổi. Vui lòng xem lại trước khi xác nhận."}), 409
        elif change_confirmation is not None:
            return jsonify({"ok": False, "error": "Không còn đề xuất phù hợp để xác nhận."}), 409
        replace_workspace = (
            not reuse_journey and proposal is None and change_proposal is None
            and _has_journey_program(result, error, explicit=new_tour)
        )
        if confirmed_departure:
            if not replace_workspace:
                return jsonify({"ok": False, "error": "Chưa xác nhận được ngày khởi hành mới."}), 409
            result["answer"] = departure_answer(result, departure, confirmed=True)
        if replace_workspace and not journey_id:
            try:
                c = db()
                try:
                    if not _lock_journey_owner(c, user["id"], sv):
                        return jsonify({"ok": False, "error": "Phiên đăng nhập đã hết hiệu lực."}), 401
                    cur = c.execute(
                        """INSERT INTO journeys(user_id,title,itinerary,result_json,created_at,
                                               conversation_request_key,conversation_request_digest)
                           VALUES(?,?,?,?,?,?,?) ON CONFLICT(user_id,conversation_request_key) DO NOTHING
                           RETURNING id""",
                        (user["id"], result.get("title") or "Hành Trình AI",
                         message if supplied_tour(message) else result.get("itinerary") or effective,
                         json.dumps(result, ensure_ascii=False),
                         now(), request_key, request_digest),
                    )
                    inserted = cur.fetchone()
                    receipt = _conversation_receipt(c, user["id"], request_key) if not inserted and request_key else None
                    c.commit()
                finally:
                    c.close()
                if receipt:
                    return _replay_conversation(receipt, request_digest, user["id"], sv, message)
                if inserted:
                    journey_id = inserted["id"]
            except Exception:
                # Chat response remains available if optional history persistence fails.
                app.logger.exception("Journey history write failed")
        if confirmed_departure and not journey_id:
            return jsonify({"ok": False, "error": "Chưa lưu được ngày khởi hành mới. Lịch đã lưu chưa đổi."}), 503
        try:
            log(user["id"], "CHAT_MESSAGE", "CONVERSATION", None, "message_processed")
        except Exception:
            pass
        # A scoped tour follow-up retains the existing signed context. An
        # independent question refreshes the conversational subject while
        # retaining the separately scoped tour reference, not its old subjects.
        retained_journey_id = context.get("journey_id") if context and not replace_workspace else None
        if (context and result.get("guide_help")) or (retained_journey_id and (scoped or error)):
            active_token = context_token
        else:
            active_token = issue_context(app.secret_key, user["id"], sv, result, journey_id,
                                         retained_journey_id=retained_journey_id, message=message) if not error else ""
        if active_token and not error:
            from chat_context import with_tour_state
            from guide_session import tour_party
            if replace_workspace and new_tour:
                party = tour_party(message)
            elif replace_workspace and (confirmed_departure or change_confirmation is not None):
                party = context.get("party")
            if (party or context.get("party") or day_focus or spoken_day or
                    context.get("_followup_day") or context.get("_spoken_day") or active_token != context_token):
                active_token = with_tour_state(app.secret_key, user["id"], sv, active_token,
                                              {} if replace_workspace else context, party,
                                              day_focus=day_focus, spoken_day=spoken_day)
        supplied_original = message if new_tour and supplied_tour(message) else result.get("itinerary")
        reply = _conversation_reply(message, result, journey_id, active_token, replace_workspace, error,
                                    original_itinerary=supplied_original, departure_proposal=proposal, change_proposal=change_proposal)
        if timing is not None:
            timing["postprocess_ms"] = (time.perf_counter() - reference_finished) * 1000
        return reply
    except Exception:
        app.logger.exception("Realtime conversation request failed")
        return jsonify({"ok": False, "error": "HDVIA gặp sự cố khi xử lý. Nội dung của bạn vẫn còn trong ô nhập để gửi lại."}), 500


def _conversation_reply(message, result, journey_id, context_token, replace_workspace, error=None, *, archived=False, original_itinerary=None, departure_proposal=None, change_proposal=None):
    from adaptive_content import adaptive_content
    result, verified_sources, withheld = _screen_chat_evidence(result, archived=archived)
    if withheld:
        replace_workspace = False
        departure_proposal = change_proposal = None
        context_token = ""

    # Sample only real, screened, non-replayed conversation turns. This
    # private CPU shadow lane never changes or gates the user response.
    if (not (archived or withheld or error or departure_proposal or change_proposal)
            and has_request_context() and request.endpoint == "conversation_api"
            and session.get("uid") and os.environ.get("HDVIA_NEURAL_RUNTIME") == "shadow"):
        try:
            from neural_runtime_shadow import observe_screened
            observe_screened(message, result, emit=lambda event: print(event, flush=True))
        except Exception:
            app.logger.warning("HDVIA_NEURAL_SHADOW adapter unavailable")

    # Explicit empty list disables the legacy name-only profile image fallback.
    illustrations = []
    if not (withheld or archived or error or replace_workspace or departure_proposal or change_proposal):
        from answer_photos import illustrate
        result, illustrations = illustrate(message, result)
    reliability = answer_reliability_notice(result)
    archived_alerts = archived and any(row.get("official_alerts") for row in result.get("weather_impact", []))
    if archived_alerts:
        reliability = "Cảnh báo dưới đây thuộc bản phân tích đã lưu. Kiểm tra bản tin hiện hành trước khi di chuyển."
    cns = result.get("central_nervous_system") or {}
    feedback = (cns.get("cognitive_control") or {}).get("research_feedback") or {}
    if not (archived or withheld or error):
        if feedback.get("state") == "GAP_REVIEW_QUEUED" and feedback.get("retained_count", 0) > 0:
            reliability = (reliability or "") + f" HDVIA đã tự lưu {feedback['retained_count']} mục thiếu vào hàng đợi đối chiếu."
            if feedback.get("reference_receipt_count", 0) > 0:
                reliability += " Đã tìm được tư liệu tham khảo; đang chờ xác minh độc lập."
        elif feedback.get("state") == "GAP_REVIEW_ALREADY_QUEUED":
            reliability = (reliability or "") + " Các mục thiếu đã có trong hàng đợi đối chiếu."
    profile = cns.get("language_profile") or {}
    basis = {"data_status":result.get("data_status"),
             "reliability":reliability,
             "research_references":result.get("research_references") or []}
    # Observe the actual screened response, not a planning draft or a replay.
    # The existing scheduled review lane is the only writer of lifecycle receipts.
    if (not (archived or withheld or error or replace_workspace or journey_id
             or departure_proposal or change_proposal)
            and os.environ.get("VERCEL_ENV") == "production"
            and has_request_context() and request.endpoint == "conversation_api"
            and session.get("uid") and shared_knowledge_authority()
            and (result.get("cognition") or {}).get("action") == "GUIDE_SCRIPT"):
        try:
            from on_demand_guide_research import observe_learning
            from production_knowledge_reader import production_current_claim
            from release_identity import deployment_commit
            learning = observe_learning(result, open_db=db, current_claim=production_current_claim,
                                        commit=deployment_commit())
            counts = learning["counts"]
            if counts:
                basis["gap_learning"] = learning
                parts = []
                for state, label in (("GAP_REVIEW_PENDING","chờ nghiên cứu và đối chiếu"),
                    ("GAP_CANDIDATE_STAGED","chờ duyệt dữ kiện"),
                    ("GAP_RETEST_PENDING","chờ kiểm tra lại trên web"),
                    ("GAP_REVIEW_HOLD","cần xác minh lại quan hệ/nguồn"),
                    ("GAP_RECHECK_FAILED","chưa truy xuất đúng khi thuyết minh"),
                    ("GAP_ONLINE_VERIFIED","đã dùng dữ kiện có nguồn và qua kiểm tra trực tuyến")):
                    if counts.get(state):
                        parts.append(f"{counts[state]} mục {label}")
                # This is progress on individual public scopes, not the duration
                # or completeness of the guide. Do not upgrade data_status.
                reliability = (reliability or "") + " Tiến độ tự bổ sung: " + "; ".join(parts) + "."
                basis["reliability"] = reliability
        except Exception:
            pass
    if verified_sources:
        basis["verified_sources"] = list(dict.fromkeys(verified_sources))[:8]
    if result.get("supplement_status") == "REFERENCE":
        basis["supplement_status"] = "REFERENCE"
    if profile:
        basis["request_language"] = profile["language"]
        basis["explain_terms_in_context"] = profile["response_strategy"]["explain_terms_in_context"]
    if archived_alerts:
        basis["official_alerts_snapshot"] = "ARCHIVED"
    workspace = workspace_view(result, journey_id)
    from journey_operations import field_brief
    brief = field_brief(result) if replace_workspace and not archived and not error and original_itinerary and message == original_itinerary else None
    answer = result.get("answer") or "HDVIA đã xử lý yêu cầu. Bạn có thể xem phần kết quả chi tiết bên dưới."
    english = has_request_context() and _journey_english(request.get_json(silent=True))
    if english:
        from journey_language import english_summary
        summary = english_summary(result, workspace, archived=archived)
        answer = summary + "\n\n" + answer
        if brief:
            brief = summary + "\n\n" + brief
    cards = []
    if replace_workspace and not (archived or withheld or error or departure_proposal or change_proposal):
        from journey_delay_view import delay_cards
        cards = delay_cards(result)
    return jsonify({
        **({"delay_cards": cards} if cards else {}),
        **({"response_language": "en", "partial_translation": True, "english_summary": summary} if english else {}),
        **({"field_brief": brief} if brief else {}),
        "ok": True, "message": message, "context_token": context_token,
        "answer": answer,
        "predicted_questions": result.get("predicted_questions") or [],
        "reliability_notice": reliability,
        "answer_basis": basis, "answer_illustrations": illustrations,
        "result": _journey_for_display(result), "workspace": workspace,
        "adaptive_content": adaptive_content(result, workspace, archived=archived),
        **({"departure_proposal": departure_proposal} if departure_proposal else {}),
        **({"change_proposal": change_proposal} if change_proposal else {}),
        **({"original_itinerary": original_itinerary}
           if replace_workspace and (result.get("operations") or {}).get("kind") == "SUPPLIED_TOUR" else {}),
        "replace_workspace": replace_workspace, "error": error,
    })


def _replay_conversation(receipt, digest, user_id, session_version, message):
    if receipt["conversation_request_digest"] != digest:
        return jsonify({"ok": False, "error": "Mã yêu cầu đã được dùng cho nội dung khác."}), 409
    result = json.loads(receipt["result_json"])
    _refresh_tour_briefing(result)
    journey_id = receipt["id"]
    created_at = datetime.fromisoformat(receipt["created_at"])
    age = (datetime.now(timezone.utc) - created_at).total_seconds()
    token = (issue_context(app.secret_key, user_id, session_version, result, journey_id, message=message)
             if 0 <= age <= CHAT_CONTEXT_MAX_AGE else "")
    return _conversation_reply(message, result, journey_id, token, True, archived=True,
                               original_itinerary=receipt["itinerary"])


@app.post("/api/v1/journey/analyze")
@login_required
@permission_required("journey.analyze")
def journey_api():
    data=request.get_json(silent=True) or {}
    result, error = _safe_journey_analyze(data.get("title","Hành trình mới"), data.get("itinerary",""), data.get("start_date"))
    if error:
        return jsonify({"error":"Không thể phân tích hành trình.","detail":"Dữ liệu hoặc nguồn phân tích tạm thời không khả dụng."}), 422
    try:
        log(current_user()["id"],"JOURNEY_ANALYZED_API","JOURNEY")
    except Exception:
        pass
    if _journey_english(data):
        from journey_language import english_summary
        summary = english_summary(result, workspace_view(result))
        return jsonify({**result, "response_language": "en", "partial_translation": True,
                        "answer": summary + "\n\n" + (result.get("answer") or "")})
    return jsonify(result)

@app.get("/api/v1/weather")
def weather_api():
    name=request.args.get("name","").strip(); lat=request.args.get("lat"); lon=request.args.get("lon")
    if known_person_name(name):
        return jsonify({"error":"Vui lòng chọn địa điểm cụ thể để xem thời tiết."}),422
    if not lat or not lon:
        p=engine.detect_places(name)
        if not p:return jsonify({"error":"Không nhận diện được địa điểm"}),404
        lat,lon=p[0]["lat"],p[0]["lon"]; name=p[0]["name"]
    try:
        lat, lon = float(lat), float(lon)
    except (TypeError, ValueError):
        return jsonify({"error": "Tọa độ không hợp lệ."}), 400
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return jsonify({"error": "Tọa độ ngoài phạm vi."}), 400
    p={"name":name,"lat":lat,"lon":lon}
    from weather_tour_analysis import LOCAL, has_forecast_values
    rows = engine.weather_provider(p)
    updated_at = min((row["fetched_at"] for row in rows if has_forecast_values(row)
                      and isinstance(row.get("fetched_at"), str)), default=None)
    return jsonify({"place":p,"weather":rows,"updated_at":updated_at,"timezone":LOCAL.key})

@app.post("/api/v1/weather-watch/refresh")
def weather_watch_refresh():
    # Prefer short-lived GitHub Actions OIDC identity; retain the legacy
    # bearer-token path only for an explicitly configured operator integration.
    token=os.environ.get("HDVIA_WEATHER_WATCH_TOKEN", "").strip()
    auth=request.headers.get("Authorization", "")
    bearer=auth[7:] if auth.startswith("Bearer ") else ""
    cron_ok=bool(token and hmac.compare_digest(bearer.encode("utf-8"), token.encode("utf-8")))
    oidc_ok=bool(not cron_ok and bearer and verify_weather_watch_oidc(bearer))
    u=current_user() if not (cron_ok or oidc_ok) else None
    if not (cron_ok or oidc_ok):
        if effective_role(u) not in ("ADMIN", "SUPER_ADMIN"):
            return jsonify({"ok":False,"error":"Không có quyền refresh weather watch."}),403
        if not require_csrf():
            return jsonify({"ok":False,"error":"Yêu cầu không hợp lệ."}),400
    body = request.get_json(silent=True)
    if isinstance(body,dict) and "expected_sha" in body:
        from release_identity import deployment_commit
        actual=deployment_commit()
        if not actual or body["expected_sha"]!=actual:
            return jsonify({"ok":False,"status":"HOLD_VERSION_MISMATCH","count":0}),409
    try:
        limit = max(1, min(50, int(body.get("limit", 25) if body is not None else 25)))
    except (AttributeError, TypeError, ValueError, OverflowError):
        return jsonify({"ok": False, "error": "Giới hạn không hợp lệ."}), 400
    from vercel_automation_tick import native_owns, run_watch_refresh
    if (cron_ok or oidc_ok) and native_owns(os.environ):
        return jsonify({"ok":False,"status":"DELEGATED_TO_VERCEL","count":0}),409
    # Authenticated operators and the legacy cron share the native exclusion
    # boundary. The native ownership decision above remains unchanged.
    enabled = lambda: (os.environ.get("HDVIA_AUTOMATION_STOP")=="0"
                       and not ((cron_ok or oidc_ok) and native_owns(os.environ)))
    try:
        with provider_budget(15):
            result=run_watch_refresh(db,lambda: _refresh_weather_watch(limit,enabled=enabled),
                    enabled=enabled,require_postgres=bool(os.environ.get("VERCEL") or
                                      os.environ.get("VERCEL_ENV") in {"production","preview"}))
    except Exception:
        app.logger.warning("HDVIA weather watch could not confirm execution")
        return jsonify({"ok":False,"status":"HOLD_RECONCILE","count":0}),503
    state=result.get("status")
    return jsonify(result), 409 if state=="HOLD_TICK_BUSY" else 503 if state in {"HOLD_DISABLED","HOLD_RECONCILE"} else 200


def _refresh_weather_watch(limit, *, enabled=lambda: True):
    c = db()
    try:
        from weather_shared import watch_cutoff
        cutoff = watch_cutoff(datetime.now(timezone.utc))
        rows = c.execute("""SELECT * FROM weather_watch_points WHERE active=1 AND
            (last_checked_at IS NULL OR last_checked_at <= ? OR latest_weather_json = '[]')
            ORDER BY COALESCE(last_checked_at,''),id LIMIT ?""", (cutoff, limit)).fetchall()
    finally:
        c.close()
    updated = []
    failed = 0
    skipped_non_geographic = 0
    stopped = False
    for row in rows:
        if enabled() is not True:
            stopped = True
            break
        if known_person_name(row["name"]):
            skipped_non_geographic += 1
            continue
        try:
            place = {"name": row["name"], "lat": float(row["lat"]), "lon": float(row["lon"])}
            forecast = engine.weather_provider(place)
            if enabled() is not True:
                stopped = True
                break
            if not _complete_watch_forecast(forecast):
                raise ValueError("forecast_incomplete")
            from operational_cycle import watch_impact
            impact = watch_impact(forecast)
            stamp = now()
            c = db()
            try:
                saved = c.execute(
                    """UPDATE weather_watch_points SET latest_weather_json=?,last_checked_at=?,updated_at=?
                       WHERE id=? AND active=1 AND updated_at=?""",
                    (json.dumps(forecast, ensure_ascii=False), stamp, stamp, row["id"], row["updated_at"]),
                ).rowcount == 1
                c.commit()
            finally:
                c.close()
            if not saved:
                raise ValueError("watch_point_changed")
            updated.append({"name": place["name"], "updated_at": stamp, "days": len(forecast),
                            "impact": impact})
        except Exception as exc:
            failed += 1
            updated.append({"name": row["name"], "error": str(exc) if str(exc) in
                            {"forecast_incomplete", "watch_point_changed"} else "forecast_refresh_failed"})
    return {"ok": failed == 0 and not stopped, "count": len(updated), "updated": updated, "failed": failed,
            "stopped": stopped, "skipped_non_geographic": skipped_non_geographic, "server_time": now()}


@app.get("/api/internal/automation/tick")
def vercel_automation_tick():
    from vercel_automation_tick import authorized, native_enabled, run_tick
    if not authorized(os.environ, request.headers.get("Authorization","")):
        return jsonify({"ok":False,"status":"UNAUTHORIZED"}),401
    if not native_enabled(os.environ):
        return jsonify({"ok":False,"status":"HOLD_DISABLED"}),503
    if not database_url():
        return jsonify({"ok":False,"status":"HOLD_DATABASE"}),503
    try:
        with provider_budget(15):
            enabled = lambda: native_enabled(os.environ)
            result = run_tick(db, lambda limit: _refresh_weather_watch(limit, enabled=enabled), enabled=enabled)
    except Exception:
        app.logger.warning("HDVIA automation tick could not confirm durable execution")
        return jsonify({"ok":False,"status":"HOLD_RECONCILE"}),503
    return jsonify(result), 200 if result["ok"] else 503


def _complete_watch_forecast(rows):
    from weather_tour_analysis import FORECAST_DAYS, LOCAL, complete_planning_metrics, planning_metric
    if not isinstance(rows, list) or len(rows) != FORECAST_DAYS:
        return False
    today = datetime.now(LOCAL).date()
    return all(complete_planning_metrics(row)
               and row.get("date") == (today + timedelta(days=index)).isoformat()
               and (low := planning_metric(row, "tmin")) is not None
               and low <= row["tmax"] for index, row in enumerate(rows))

def _public_knowledge_profile(profile):
    """Return visitor-safe knowledge while retaining factual content and attribution."""
    if not isinstance(profile, dict):
        return {}
    allowed = ("name", "canonical_name", "coordinates", "wikipedia",
               "knowledge_blocks", "representative_image", "confidence", "status",
               "acquired_at")
    public = {key: profile[key] for key in allowed if key in profile}
    blocks = public.get("knowledge_blocks")
    if isinstance(blocks, list):
        public["knowledge_blocks"] = [
            {key: block[key] for key in ("title", "extract", "language", "domain", "source", "url")
             if key in block}
            for block in blocks if isinstance(block, dict)
        ]
    if "representative_image" in public:
        image = _public_image_payload(public["representative_image"])
        public["representative_image"] = (
            {key: image[key] for key in ("image_url", "title", "artist", "source_url")}
            | {"license": image["provenance"]["license"]}
            if image["ok"] else None
        )
    return public


def _public_image_payload(payload):
    """Strip resolver internals while preserving the verified image and its license."""
    if not isinstance(payload, dict):
        return {"ok": False, "name": "", "image_url": None,
                "message": "Chưa có hình ảnh đủ tin cậy cho địa điểm này."}
    source = payload.get("source")
    public_source = ("Openverse" if source == "openverse" else
                     "Wikimedia Commons" if source in {"wikidata_p18", "commons_search", "commons_geosearch"}
                     else None)
    provenance = payload.get("provenance") if isinstance(payload.get("provenance"), dict) else {}
    artist = clean_artist(payload.get("artist"))
    license_ok = attribution_metadata_present(provenance.get("license"), artist)
    source_url = payload.get("source_url")
    source_url_ok = _media_https_url(source_url)
    urls_ok = _media_https_url(payload.get("image_url")) and source_url_ok
    strict_pixels = (OPEN_API_ADAPTER.live_image_vision or
                     os.getenv("HDVIA_IMAGE_TRUTH_FAIL_CLOSED", "0").lower() in {"1", "true", "yes", "on"})
    ok = bool(payload.get("ok") and license_ok and urls_ok and
              (not strict_pixels or pixel_verification_passes(payload)))
    held = ok and retained_image_reference_blocked(payload)
    public = {
        "ok": ok and not held,
        "name": payload.get("name"),
        "image_url": payload.get("image_url") if ok and not held else None,
        "confidence": payload.get("confidence"),
        "title": payload.get("title"),
        "source": public_source,
        "source_url": source_url if source_url_ok and not held else None,
        "artist": artist,
        "provenance": {key: provenance[key] for key in ("license", "retrieved_at") if key in provenance},
    }
    if not public["ok"]:
        public["message"] = "Chưa tìm thấy hình ảnh đủ tin cậy cho địa điểm này."
    return public


@app.get("/api/v1/knowledge/enrich")
def knowledge_enrich_api():
    """Bounded read-only destination knowledge acquisition endpoint."""
    name=request.args.get("q", "").strip()
    if not name:
        return jsonify({"ok":False,"error":"missing q"}),400
    try:
        result=SmartKnowledgeAcquirer().acquire(name)
        if result.get("ok"):
            result = {"ok": True, "profile": _public_knowledge_profile(result.get("profile"))}
        else:
            result = {"ok": False, "message": "Hiện chưa thể bổ sung thông tin địa điểm."}
        return jsonify(result), 200 if result.get("ok") else 502
    except Exception as exc:
        app.logger.exception("Public knowledge enrichment failed")
        return jsonify({"ok":False,"error":"knowledge_acquisition_unavailable","message":"Hiện chưa thể bổ sung thông tin địa điểm. Vui lòng thử lại sau."}),502


@app.get("/api/v1/place-image")
def place_image_api():
    name=request.args.get("name","").strip()
    if not name:
        return jsonify({"ok":False,"error":"missing name"}),400

    name = re.sub(r"\s+Vietnam$", "", name, flags=re.I).strip()
    if not name or len(name) > 120 or known_person_name(name):
        return jsonify({"ok": False, "image_url": None, "error": "invalid place name"}), 400

    lat = request.args.get("lat", type=float)
    lon = request.args.get("lon", type=float)
    if ("lat" in request.args or "lon" in request.args) and not (
        lat is not None and lon is not None and -90 <= lat <= 90 and -180 <= lon <= 180
    ):
        return jsonify({"ok": False, "image_url": None, "error": "invalid coordinates"}), 400

    key = canonical_place_key(name)
    catalog = [d for d in DESTINATIONS if key in {
        canonical_place_key(value) for value in (d["name"], *(d.get("aliases") or []))
    }]
    if len(catalog) == 1:
        name = catalog[0]["name"]
        if lat is None:
            lat, lon = catalog[0].get("lat"), catalog[0].get("lon")
    if lat is None or lon is None:
        # Only a unique, exact local geocode may supply a missing scope.
        try:
            geo = OPEN_API_ADAPTER.geocode(name)
            rows = geo.get("data", {}).get("results", []) if geo.get("ok") else []
            matches = {(float(row["latitude"]), float(row["longitude"])) for row in rows
                       if row.get("country_code", "").upper() == "VN"
                       and canonical_place_key(row.get("name")) == key}
        except (AttributeError, KeyError, TypeError, ValueError):
            matches = set()
        if len(matches) == 1:
            lat, lon = matches.pop()
        elif len(catalog) != 1 or len(matches) > 1:
            return jsonify({"ok": False, "name": name, "image_url": None,
                            "message": "Cần xác định rõ địa điểm để tìm ảnh."}), 404

    try:
        entity = EntityResolver(OPEN_API_ADAPTER).resolve(name)
    except Exception:
        entity = {"canonical_name": name, "confidence": "UNRESOLVED", "wikidata": None}

    try:
        verified=VerifiedImageResolver(OPEN_API_ADAPTER).resolve(
            name, entity=entity, lat=lat, lon=lon, require_geography=lat is not None and lon is not None
        )
    except Exception as exc:
        app.logger.exception("Public place image resolution failed")
        return jsonify({
            "ok":False, "name":name, "image_url":None,
            "message":"Hiện chưa thể xác minh hình ảnh địa điểm. Vui lòng thử lại sau."
        }), 502

    public_image = _public_image_payload(verified)
    public_image["canonical_name"] = entity.get("canonical_name", name)
    public_image["entity_confidence"] = entity.get("confidence")
    if public_image.get("ok"):
        return jsonify(public_image)
    # 404 is intentional: fail closed rather than displaying a potentially
    # wrong tourist image.
    return jsonify(public_image),404

@app.get("/api/v1/route")
def route_api():
    names=[x.strip() for x in request.args.get("places","").split(",") if x.strip()]; points=[]
    for n in names:
        p=engine.detect_places(n)
        if p: points.append(p[0])
    return jsonify({"points":points,"total_km":round(sum(haversine_km(points[i],points[i+1]) for i in range(len(points)-1)),1) if len(points)>1 else 0})

def _load_latest_journey_for_user(u):
    c=db(); row=c.execute("SELECT result_json FROM journeys WHERE user_id=? ORDER BY id DESC LIMIT 1",(u["id"],)).fetchone(); c.close()
    if not row: return None
    try: return json.loads(row["result_json"])
    except Exception: return None

def _open_api_auth():
    raw=request.headers.get("X-HDVia-Key","").strip()
    if raw:
        c=db(); row=c.execute("SELECT id,owner_id FROM api_keys WHERE key_hash=? AND status='ACTIVE'",(hash_key(raw),)).fetchone()
        if row:
            c.execute("UPDATE api_keys SET last_used_at=? WHERE id=?",(utcnow(),row["id"])); c.commit(); c.close(); return row["owner_id"]
        c.close()
    u=current_user()
    return u["id"] if u else None

def _open_api_required(f):
    @wraps(f)
    def w(*a,**kw):
        owner=_open_api_auth()
        if not owner: return jsonify({"ok":False,"error":"API key hoặc phiên đăng nhập không hợp lệ."}),401
        return f(*a,**kw)
    return w



@app.get("/api/v1/public-api/health")
def public_api_health():
    # Public health is intentionally coarse; adapter/provider configuration is internal.
    return jsonify({"ok": True, "service": "available", "time": now()})

@app.get("/api/v1/public-api/connectivity")
@app.get("/api/v1/public-api/connectivity/")
@role_required("ADMIN", "SUPER_ADMIN")
def public_api_connectivity():
    # Live provider diagnostics are operational data and must never be public.
    place = request.args.get("place", "Chùa Cầu Hội An").strip() or "Chùa Cầu Hội An"
    lat = request.args.get("lat", default=15.8777, type=float)
    lon = request.args.get("lon", default=108.3268, type=float)
    return jsonify(OPEN_API_ADAPTER.probe_connectivity(place, lat, lon))

# Public responses expose capabilities only. Provider identities, endpoints, policies,
# limits, trust scores and configuration state remain server-side administrative data.
_PUBLIC_DATA_CAPABILITIES = {
    "GEOGRAPHY": "Thông tin địa lý và địa danh",
    "HISTORY": "Lịch sử và bối cảnh",
    "CULTURE": "Văn hóa và di sản",
    "TOURISM": "Điểm tham quan và dịch vụ du lịch",
    "ROUTE": "Tuyến đường và thời gian di chuyển",
    "WEATHER": "Thời tiết và điều kiện môi trường",
    "SAFETY": "Thông tin an toàn hành trình",
    "MEDIA": "Tư liệu hình ảnh đã kiểm tra quyền sử dụng",
    "FOOD": "Ẩm thực địa phương",
    "FESTIVAL": "Lễ hội và sự kiện"
}

@app.get("/api/v1/public-api/catalog")
def public_api_catalog():
    return jsonify({"ok": True, "capabilities": list(_PUBLIC_DATA_CAPABILITIES.values())})

@app.get("/api/v1/public-api/sources")
def public_api_sources():
    domain = (request.args.get("domain", "") or "").strip().upper()
    if domain and domain not in _PUBLIC_DATA_CAPABILITIES:
        return jsonify({"ok": False, "error": "Nhóm dữ liệu không hợp lệ.", "code": "INVALID_DATA_DOMAIN"}), 400
    rows = ([{"domain": domain, "capability": _PUBLIC_DATA_CAPABILITIES[domain]}]
            if domain else [{"domain": k, "capability": v} for k, v in _PUBLIC_DATA_CAPABILITIES.items()])
    return jsonify({"ok": True, "capabilities": rows})

@app.get("/api/v1/public-api/sources/status")
def public_api_sources_status():
    # Deliberately aggregate-only: never reveal provider IDs, URLs, keys,
    # configuration state, failure details, quotas or internal topology.
    return jsonify({"ok": True, "service": "available", "detail": "Thông tin dịch vụ du lịch được cung cấp theo yêu cầu."})

def _public_provider_result(result):
    """Expose provider data and attribution, never operational diagnostics."""
    if not isinstance(result, dict):
        return {"ok": False, "message": "Hiện chưa thể lấy dữ liệu. Vui lòng thử lại sau."}
    if not result.get("ok"):
        return {"ok": False, "message": "Nguồn dữ liệu hiện chưa sẵn sàng. Vui lòng thử lại sau."}
    public = {"ok": True}
    if "data" in result:
        public["data"] = result.get("data")
    if result.get("attribution"):
        public["attribution"] = result["attribution"]
    if result.get("fetched_at"):
        public["updated_at"] = result["fetched_at"]
    return public


def _public_destination_enrichment(result):
    """Sanitize every nested provider envelope in destination enrichment."""
    if not isinstance(result, dict) or not result.get("ok"):
        return {"ok": False, "query": result.get("query") if isinstance(result, dict) else None,
                "message": "Hiện chưa thể bổ sung dữ liệu địa điểm."}
    public = {"ok": True, "query": result.get("query")}
    if isinstance(result.get("coordinates"), dict):
        public["coordinates"] = result["coordinates"]
    for key in ("geocode", "weather", "air_quality", "sun", "marine", "osm",
                "opentripmap", "wikidata", "wikipedia"):
        if key in result:
            public[key] = _public_provider_result(result[key])
    return public


def _public_api_coords():
    """Parse and validate geographic query parameters for public data endpoints."""
    try:
        lat = float(request.args.get("lat", ""))
        lon = float(request.args.get("lon", ""))
    except (TypeError, ValueError):
        return None, None, (jsonify({"ok": False, "error": "Tọa độ không hợp lệ.", "code": "INVALID_COORDINATES"}), 400)
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return None, None, (jsonify({"ok": False, "error": "Tọa độ ngoài phạm vi.", "code": "INVALID_COORDINATES"}), 400)
    return lat, lon, None

def _public_api_query(name):
    value = (request.args.get(name, "") or "").strip()
    if not value:
        return None, (jsonify({"ok": False, "error": f"Thiếu tham số {name}.", "code": f"MISSING_{name.upper()}"}), 400)
    return value, None

def _public_api_int(name, default, minimum, maximum):
    """Parse bounded integer query parameters and return a stable 400 on invalid input."""
    try:
        value = int(request.args.get(name, default))
    except (TypeError, ValueError):
        return None, (jsonify({"ok": False, "error": f"{name} không hợp lệ.", "code": f"INVALID_{name.upper()}"}), 400)
    if not minimum <= value <= maximum:
        return None, (jsonify({"ok": False, "error": f"{name} ngoài phạm vi cho phép.", "code": f"INVALID_{name.upper()}"}), 400)
    return value, None

@app.get("/api/v1/public-api/weather")
def public_api_weather():
    lat, lon, error = _public_api_coords()
    if error: return error
    try:
        days = int(request.args.get("days", 7))
    except (TypeError, ValueError):
        return jsonify({"ok": False, "error": "days không hợp lệ.", "code": "INVALID_DAYS"}), 400
    if not 1 <= days <= 16:
        return jsonify({"ok": False, "error": "days phải từ 1 đến 16.", "code": "INVALID_DAYS"}), 400
    return jsonify(_public_provider_result(OPEN_API_ADAPTER.weather(lat, lon, days)))

@app.get("/api/v1/public-api/geocode")
def public_api_geocode():
    q, error = _public_api_query("q")
    if error: return error
    return jsonify(_public_provider_result(OPEN_API_ADAPTER.geocode(q)))

@app.get("/api/v1/public-api/air-quality")
def public_api_air_quality():
    lat, lon, error = _public_api_coords()
    if error: return error
    return jsonify(_public_provider_result(OPEN_API_ADAPTER.air_quality(lat, lon)))

@app.get("/api/v1/public-api/marine")
def public_api_marine():
    lat, lon, error = _public_api_coords()
    if error: return error
    return jsonify(_public_provider_result(OPEN_API_ADAPTER.marine(lat, lon)))

@app.get("/api/v1/public-api/search-place")
def public_api_search_place():
    q, error = _public_api_query("q")
    if error: return error
    limit, error = _public_api_int("limit", 5, 1, 20)
    if error: return error
    return jsonify(_public_provider_result(search_place(q, limit)))

@app.get("/api/v1/public-api/route")
def public_api_route():
    coords, error = _public_api_query("coords")
    if error: return error
    profile = (request.args.get("profile", "driving") or "").strip().lower()
    if profile not in ("driving", "walking", "cycling"):
        return jsonify({"ok": False, "error": "profile không hợp lệ.", "code": "INVALID_PROFILE"}), 400
    # Validate the OSRM coordinate grammar before reaching the provider.
    parts = [p.strip() for p in coords.split(";") if p.strip()]
    if len(parts) < 2:
        return jsonify({"ok": False, "error": "coords cần ít nhất 2 điểm.", "code": "INVALID_COORDS"}), 400
    try:
        for part in parts:
            lon_s, lat_s = [x.strip() for x in part.split(",", 1)]
            lon, lat = float(lon_s), float(lat_s)
            if not (-180 <= lon <= 180 and -90 <= lat <= 90):
                raise ValueError
    except (ValueError, TypeError):
        return jsonify({"ok": False, "error": "coords phải theo dạng lon,lat;lon,lat.", "code": "INVALID_COORDS"}), 400
    return jsonify(_public_provider_result(OPEN_API_ADAPTER.route(coords, profile)))

@app.get("/api/v1/public-api/sun")
def public_api_sun():
    lat, lon, error = _public_api_coords()
    if error: return error
    return jsonify(_public_provider_result(OPEN_API_ADAPTER.sun(lat, lon, request.args.get("date"))))

@app.get("/api/v1/public-api/osm")
def public_api_osm():
    q, error = _public_api_query("q")
    if error: return error
    limit, error = _public_api_int("limit", 5, 1, 20)
    if error: return error
    return jsonify(_public_provider_result(OPEN_API_ADAPTER.osm_search(q, limit)))

@app.get("/api/v1/public-api/opentripmap/places")
def public_api_opentripmap_places():
    lat, lon, error = _public_api_coords()
    if error: return error
    radius, error = _public_api_int("radius", 5000, 1, 50000)
    if error: return error
    return jsonify(_public_provider_result(OPEN_API_ADAPTER.opentripmap_places(lat, lon, radius, request.args.get("kinds", "interesting_places"))))

@app.get("/api/v1/public-api/opentripmap/details")
def public_api_opentripmap_details():
    xid, error = _public_api_query("xid")
    if error: return error
    return jsonify(_public_provider_result(OPEN_API_ADAPTER.opentripmap_details(xid)))

@app.get("/api/v1/public-api/destination/enrich")
def public_api_destination_enrich():
    q, error = _public_api_query("q")
    if error: return error
    lat_raw, lon_raw = request.args.get("lat"), request.args.get("lon")
    if (lat_raw is None) != (lon_raw is None):
        return jsonify({"ok": False, "error": "Cần cung cấp đồng thời lat và lon.", "code": "INVALID_COORDINATES"}), 400
    lat = lon = None
    if lat_raw is not None:
        lat, lon, error = _public_api_coords()
        if error: return error
    return jsonify(_public_destination_enrichment(OPEN_API_ADAPTER.enrich_destination(q, lat, lon)))

@app.get("/api/v1/public-api/wikipedia")
def public_api_wikipedia():
    q, error = _public_api_query("q")
    if error: return error
    limit, error = _public_api_int("limit", 5, 1, 20)
    if error: return error
    return jsonify(_public_provider_result(wikipedia_search(q, request.args.get("lang", "en"), limit)))

@app.get("/api/v1/public-api/wikidata")
def public_api_wikidata():
    q, error = _public_api_query("q")
    if error: return error
    limit, error = _public_api_int("limit", 5, 1, 20)
    if error: return error
    return jsonify(_public_provider_result(wikidata_search(q, limit)))

@app.get("/api/v1/public-api/country")
def public_api_country():
    q, error = _public_api_query("q")
    if error: return error
    return jsonify(_public_provider_result(country(q)))

@app.get("/api/v1/external-world/status")
@role_required("ADMIN", "SUPER_ADMIN")
def external_world_status():
    return jsonify({"ok": True, "version": API_LAYER_VERSION, "layers": {
        "two_way_sync": True, "provider_integration": True, "external_ai_orchestration": False, "agent_execution": True
    }, "providers": external_world.status(), "agent": {"dry_run_default": True}})

def external_world_command(f):
    @role_required("ADMIN", "SUPER_ADMIN")
    @wraps(f)
    def guarded(*args, **kwargs):
        if not require_csrf():
            return jsonify({"ok": False, "error": "Phiên bảo mật đã hết hạn."}), 400
        if os.environ.get("HDVIA_AUTOMATION_STOP", "0") != "0":
            return jsonify({"ok": False, "error": "Kết nối bên ngoài đang tạm dừng."}), 503
        if request.is_json:
            body = request.get_json(silent=True)
            if not isinstance(body, dict):
                return jsonify({"ok": False, "error": "Yêu cầu phải là đối tượng JSON."}), 400
            text_fields = ("provider", "resource", "records_key", "task", "tool")
            if any(key in body and (not isinstance(body[key], str) or len(body[key]) > 2048)
                   for key in text_fields):
                return jsonify({"ok": False, "error": "Tham số văn bản không hợp lệ."}), 400
            if "providers" in body and (not isinstance(body["providers"], list)
                    or len(body["providers"]) > 12 or not all(
                        isinstance(name, str) and len(name) <= 64 for name in body["providers"])):
                return jsonify({"ok": False, "error": "Danh sách provider không hợp lệ."}), 400
            if "payload" in body and not isinstance(body["payload"], dict):
                return jsonify({"ok": False, "error": "Dữ liệu tác vụ phải là đối tượng."}), 400
        return f(*args, **kwargs)
    return guarded


@app.post("/api/v1/external-world/provider/<provider>/connect")
@external_world_command
def external_world_provider_connect(provider):
    return jsonify(external_world.connect(provider))

@app.post("/api/v1/external-world/provider/<provider>/disconnect")
@external_world_command
def external_world_provider_disconnect(provider):
    return jsonify(external_world.disconnect(provider))

@app.get("/api/v1/external-world/agent/audit")
@role_required("ADMIN", "SUPER_ADMIN")
def external_world_agent_audit():
    return jsonify({"ok": True, "count": len(external_agent.audit_log), "records": external_agent.audit_log[-100:]})

@app.post("/api/v1/external-world/sync/pull")
@external_world_command
def external_world_pull():
    body=request.get_json(silent=True) or {}
    result=external_sync.pull((body.get("provider") or "").strip(), (body.get("resource") or "/").strip(), records_key=body.get("records_key", "records"))
    return jsonify({"ok": result.ok, "provider": result.provider, "direction": result.direction, "records_read": result.records_read, "records_written": result.records_written, "skipped": result.skipped, "error": result.error, "trace_id": result.trace_id}), (200 if result.ok else 400)

@app.post("/api/v1/external-world/sync/push")
@external_world_command
def external_world_push():
    body=request.get_json(silent=True) or {}
    records=body.get("records") or []
    if not isinstance(records, list): return jsonify({"ok":False,"error":"records phải là list"}),400
    result=external_sync.push((body.get("provider") or "").strip(), (body.get("resource") or "/").strip(), records)
    return jsonify({"ok": result.ok, "provider": result.provider, "direction": result.direction, "records_written": result.records_written, "error": result.error, "trace_id": result.trace_id}), (200 if result.ok else 400)

@app.post("/api/v1/external-world/ai/orchestrate")
@external_world_command
def external_world_ai_orchestrate():
    body=request.get_json(silent=True) or {}
    result=external_ai.run((body.get("task") or "").strip(), body.get("payload") or {}, providers=body.get("providers"))
    return jsonify(result), (200 if result.get("ok") else 502)

@app.post("/api/v1/external-world/agent/execute")
@external_world_command
def external_world_agent_execute():
    body=request.get_json(silent=True) or {}
    requested_dry = body.get("dry_run", True)
    tool = body.get("tool", "")
    provider = body.get("provider", "")
    resource = body.get("resource", "/")
    payload = body.get("payload", {})
    requested_tools = body.get("allowed_tools")
    if (type(requested_dry) is not bool or not isinstance(payload, dict)
            or not all(isinstance(value, str) for value in (tool, provider, resource))
            or (requested_tools is not None and (not isinstance(requested_tools, list)
                or not all(isinstance(value, str) for value in requested_tools)))):
        return jsonify({"ok": False, "error": "Tham số tác vụ không hợp lệ."}), 400
    # The request may narrow the program's grants but cannot create one.
    tool, provider, resource = tool.strip(), provider.strip(), resource.strip()
    try:
        grants = json.loads(os.environ.get("HDVIA_AGENT_TOOL_GRANTS", "{}"))
    except ValueError:
        grants = {}
    grant = grants.get(tool) if isinstance(grants, dict) else None
    allowed = {tool} if (tool and grant == {"provider": provider, "resource": resource}
                         and (requested_tools is None or tool in requested_tools)) else set()
    # Production execution is opt-in at both request and environment level.
    dry_run = requested_dry or os.environ.get("HDVIA_AGENT_LIVE_EXECUTION", "0") != "1"
    policy = AgentExecutionPolicy(allowed_tools=allowed, dry_run=dry_run)
    try:
        result = external_agent.execute(tool=tool, provider=provider, resource=resource, payload=payload, policy=policy)
    except ExternalWorldError:
        return jsonify({"ok": False, "error": "Tác vụ ngoài phạm vi được cấp."}), 403
    return jsonify(result), (200 if result.get("ok") else 502)

@app.get("/api/v1/openapi/status")
@_open_api_required
def openapi_status():
    return jsonify({"ok":True,"version":OPEN_API_VERSION,"service":"HDVIA","endpoints":OPEN_API_CATALOG,"connectors":external_connect.status()})

@app.post("/api/v1/openapi/copilot")
@_open_api_required
def openapi_copilot():
    u=current_user() or {"id":_open_api_auth(),"role":"API_CLIENT"}
    data=request.get_json(silent=True) or {}
    journey=data.get("journey") or _load_latest_journey_for_user(u)
    return jsonify(copilot_engine.compose(user=dict(u),journey=journey,question=str(data.get("question","")),data_context=(journey or {}).get("data_context")))

@app.post("/api/v1/openapi/agent/inspect-tour")
@_open_api_required
def openapi_agent():
    u=current_user() or {"id":_open_api_auth(),"role":"API_CLIENT"}
    data=request.get_json(silent=True) or {}
    journey=data.get("journey") or _load_latest_journey_for_user(u)
    return jsonify(agent_engine.inspect_tour(user=dict(u),journey=journey,data_context=(journey or {}).get("data_context")))

@app.get("/api/v1/openapi/connect/status")
@_open_api_required
def openapi_connect_status(): return jsonify({"ok":True,"connectors":external_connect.status()})

@app.post("/admin/api-keys")
@app.post("/quan-tri/khoa-api")
@role_required("SUPER_ADMIN")
def admin_issue_api_key():
    if not require_csrf(): return "Yêu cầu không hợp lệ",400
    actor = current_user()
    if not actor or actor["role"] != "SUPER_ADMIN":
        return "403 Forbidden", 403
    name=request.form.get("name","HDVIA API Client").strip()[:100] or "HDVIA API Client"
    raw,digest=issue_key("hdvia")
    c = db()
    try:
        key = c.execute("INSERT INTO api_keys(name,key_hash,owner_id,status,created_at) VALUES(?,?,?,?,?)",
                        (name,digest,actor["id"],"ACTIVE",utcnow()))
        if key.rowcount != 1:
            return "Không thể lưu khóa mới.", 409
        c.execute("INSERT INTO audit_logs(actor_id,action,target_type,target_id,detail,ip,created_at) VALUES(?,?,?,?,?,?,?)",
                  (actor["id"],"API_KEY_CREATED","API_KEY",key.lastrowid,"",request.remote_addr or "",now()))
        c.commit()
    finally:
        c.close()
    if request.form.get("redirect") == "1":
        flash(f"Đã tạo API key '{name}'.")
        return redirect(url_for("admin_api_keys"))
    if request.form.get("display") == "1":
        response=app.make_response(render_template("admin_api_keys.html", new_key=raw, key_name=name))
    else:
        response=jsonify({"ok":True,"name":name,"api_key":raw,"warning":"Lưu khóa ngay; HDVIA không hiển thị lại khóa thô."})
    response.headers["Cache-Control"] = "private, no-store"
    return response

@app.get("/admin/connect")
@app.get("/quan-tri/ket-noi")
@role_required("ADMIN","SUPER_ADMIN")
def admin_connect():
    connectors = external_connect.status()
    for connector in connectors:
        if connector["category"] == "identity":
            connector["configuration"] = "Đã cấu hình OAuth" if provider_enabled(connector["name"]) else "Chưa cấu hình OAuth"
        else:
            connector["configuration"] = "Có tích hợp trong ứng dụng" if connector["enabled"] else "Chưa có cấu hình trong danh mục"
    return render_template("admin_connect.html", connectors=connectors)

@app.post("/admin/knowledge/learning")
@role_required("ADMIN","SUPER_ADMIN")
def admin_learning_ingest():
    if not require_csrf(): return "Yêu cầu không hợp lệ",400
    rec=learning_pipeline.ingest(source_type=request.form.get("source_type","manual"),title=request.form.get("title",""),content=request.form.get("content",""),source_url=request.form.get("source_url",""))
    rec["validation"]=learning_pipeline.validate(rec)
    return jsonify(rec)

@app.post("/api/v1/self-update/run")
def self_update_run():
    # An endpoint-specific, signed GitHub identity replaces stored CI credentials.
    # Keep the explicitly configured operator token and admin path compatible.
    cron_token=os.environ.get("HDVIA_SELF_UPDATE_CRON_TOKEN", "").strip()
    auth=request.headers.get("Authorization", "")
    bearer=auth[7:] if auth.startswith("Bearer ") else ""
    cron_ok=bool(cron_token and hmac.compare_digest(bearer.encode("utf-8"),cron_token.encode("utf-8")))
    body=request.get_json(silent=True)
    bound_review = isinstance(body, dict) and body.get("mode") in ("shared_review", "catalog_review")
    identity_scope = {}
    if bound_review:
        from release_identity import deployment_commit
        identity_scope = {"expected_sha": deployment_commit()}
    oidc_ok=bool(not cron_ok and bearer and verify_self_update_oidc(bearer, **identity_scope))
    if bound_review and not oidc_ok:
        return jsonify({"ok":False,"status":"HOLD_WORKFLOW_IDENTITY_REQUIRED","count":0}),403
    u=current_user() if not (cron_ok or oidc_ok) else None
    if not (cron_ok or oidc_ok):
        if effective_role(u) not in ("ADMIN", "SUPER_ADMIN"):
            return jsonify({"ok":False,"error":"Chỉ ADMIN/SUPER_ADMIN hoặc scheduler đã xác thực được chạy Self-Update."}),403
        if not require_csrf():
            return jsonify({"ok":False,"error":"Yêu cầu không hợp lệ."}),400
    body=request.get_json(silent=True) or {}
    if not isinstance(body,dict):
        return jsonify({"ok":False,"error":"Dữ liệu không hợp lệ."}),400
    if "expected_sha" in body:
        from release_identity import deployment_commit
        actual=deployment_commit()
        if not actual or body["expected_sha"]!=actual:
            return jsonify({"ok":False,"status":"HOLD_VERSION_MISMATCH","count":0}),409
    if body.get("probe_only") is True:
        return jsonify({"ok":True,"status":"AUTHENTICATED","auth_mode":"GITHUB_OIDC" if oidc_ok else "OPERATOR_TOKEN" if cron_ok else "ADMIN","count":0})
    def enabled():
        return os.environ.get("HDVIA_AUTOMATION_STOP") == "0"

    if body.get("mode") == "capacity_snapshot":
        if not oidc_ok:
            return jsonify({"ok":False,"status":"HOLD_WORKFLOW_IDENTITY_REQUIRED"}),403
        from release_identity import deployment_commit
        from production_knowledge_reader import production_read_enabled
        from capacity_control import read_snapshot
        sha = deployment_commit()
        if not sha or body.get("expected_sha") != sha:
            return jsonify({"ok":False,"status":"HOLD_VERSION_MISMATCH"}),409
        result = read_snapshot(db, sha=sha, enabled=lambda: (
            enabled() and production_read_enabled()
            and os.environ.get("HDVIA_PUBLISHED_COGNITION", "1") == "1"
            and os.environ.get("HDVIA_AI_AUTO_ENRICH", "0") == "0"))
        return jsonify(result), 200 if result["ok"] else 503

    if bound_review or body.get("mode") in ("online_review", "adaptive_review", "campaign_review", "campaign_plan", "campaign_step"):
        adaptive = body.get("mode") == "adaptive_review"
        campaign = body.get("mode") == "campaign_review"
        rollover = body.get("mode") in ("campaign_plan", "campaign_step")
        if rollover and not oidc_ok:
            return jsonify({"ok":False,"status":"HOLD_WORKFLOW_IDENTITY_REQUIRED","count":0}),403
        if body.get("mode") == "shared_review":
            from shared_evidence_worker import run_shared_review
            from online_learning_review import hold
            if "development_targets" in body:
                from development_priorities import valid_targets
                if not valid_targets(body["development_targets"], deployment_commit()):
                    return jsonify(hold("HOLD_INVALID_DEVELOPMENT_TARGETS")), 400
            MAX_CASES = 3
        elif body.get("mode") == "catalog_review":
            from online_catalog_review import review, hold, MAX_CASES
        elif rollover:
            from campaign_rollover import plan, step, hold, MAX_CASES, PAGE
        elif campaign:
            from online_training_campaign import review, hold, MAX_CASES, current_slot
        elif adaptive:
            from online_adaptive_review import review, hold, MAX_CASES, current_slot
        else:
            from online_learning_review import review, hold, MAX_CASES
        from production_knowledge_reader import production_read_enabled
        from knowledge_layer import knowledge_read_scope, load_typed_claims, request_knowledge_diagnostic
        from release_identity import deployment_commit
        sha = deployment_commit()
        limit = body.get("limit", MAX_CASES)

        def live_enabled():
            return (enabled() and production_read_enabled()
                    and (not bound_review or bool(sha) and sha == deployment_commit() == identity_scope["expected_sha"])
                    and os.environ.get("HDVIA_PUBLISHED_COGNITION", "1") == "1"
                    and os.environ.get("HDVIA_AI_AUTO_ENRICH", "0") == "0")

        # No legacy-queue fallthrough, no pretend production, no arbitrary
        # questions or external AI. The request must match the deployed SHA.
        if not live_enabled():
            return jsonify(hold("HOLD_DISABLED")), 503
        if not sha or body.get("expected_sha") != sha:
            return jsonify(hold("HOLD_VERSION_MISMATCH")), 409
        cap = PAGE if rollover and body["mode"]=="campaign_plan" else MAX_CASES
        if type(limit) is not int or not 1 <= limit <= cap:
            return jsonify(hold("HOLD_INVALID_LIMIT")), 400
        if not research_review_lock.acquire(blocking=False):
            return jsonify(hold("HOLD_TICK_BUSY")), 409
        try:
            with knowledge_read_scope():
                rows = load_typed_claims()
                view = request_knowledge_diagnostic()
                if (view.get("state") != "LEDGER_VIEW_AVAILABLE"
                        or bound_review and (view.get("authority") != "PRODUCTION_READER" or not rows)):
                    return jsonify(hold("HOLD_LEDGER_UNAVAILABLE")), 503
                def answer(question):
                    # Stable, fixed public questions only. No inline research;
                    # a very short cooperative provider budget limits network work.
                    with provider_budget(0.05):
                        return conversation_engine.answer(question, allow_inline_research=False)
                if body.get("mode") == "shared_review":
                    result = run_shared_review(db, sha=sha, expected_sha=body["expected_sha"],
                                               approved_rows=rows, enabled=live_enabled, limit=limit,
                                               answer=answer, development_targets=body.get("development_targets"))
                    return jsonify(result), 200 if result["ok"] else 503
                if rollover:
                    if body["mode"]=="campaign_plan":
                        result=plan(sha=sha,expected_sha=body.get("expected_sha"),approved_rows=rows,
                                    enabled=live_enabled,cursor=body.get("cursor"),limit=limit)
                    else:
                        ids=body.get("case_ids")
                        if not isinstance(ids,list) or len(ids)!=limit:
                            return jsonify(hold("HOLD_INVALID_CASES")),400
                        result=step(sha=sha,expected_sha=body.get("expected_sha"),approved_rows=rows,
                                    enabled=live_enabled,answer=answer,snapshot=body.get("snapshot"),case_ids=ids,
                                    fixed_probe=body.get("fixed_probe",False))
                    return jsonify(result),200 if result["ok"] else 503
                options = {"slot": current_slot()} if adaptive or campaign else {}
                if body.get("mode") == "catalog_review":
                    options = {"offset": body.get("offset"), "snapshot": body.get("snapshot")}
                result = review(sha=sha, expected_sha=body.get("expected_sha"),
                                approved_rows=rows, answer=answer, enabled=live_enabled, limit=limit,
                                **options)
                return jsonify(result), 200 if result["ok"] else 503
        except Exception:
            app.logger.warning("HDVIA online review could not confirm execution")
            return jsonify(hold("HOLD_RECONCILE")), 503
        finally:
            research_review_lock.release()
    if body.get("mode") not in (None, "self_update"):
        return jsonify({"ok": False, "status": "HOLD_UNSUPPORTED_MODE"}), 400

    try:
        limit = max(1, min(10, int(body.get("limit", 5))))
    except (TypeError, ValueError, OverflowError):
        return jsonify({"ok":False,"error":"Giới hạn không hợp lệ."}),400
    from self_update_queue import run_update_queue
    try:
        result = run_update_queue(db, self_update_engine.enrich, limit, enabled=enabled, now=now,
                                  require_postgres=bool(os.environ.get("VERCEL") or
                                                        os.environ.get("VERCEL_ENV") in {"production", "preview"}))
    except Exception:
        app.logger.warning("HDVIA self-update could not confirm execution")
        return jsonify(ok=False, status="HOLD_RECONCILE", count=0), 503
    state = result.get("status")
    return jsonify(result), 409 if state == "HOLD_TICK_BUSY" else 503 if state == "HOLD_DISABLED" else 200

@app.get("/admin/knowledge/learning-status")
@role_required("ADMIN","SUPER_ADMIN")
def admin_learning_status():
    from admin_operations import learning_status
    report = learning_status(db)
    if request.args.get("acceptance") == "1":
        from qa.acceptance_board import readiness
        from release_identity import deployment_commit
        report["acceptance"] = readiness(os.environ, deployment_commit(), phase=request.args.get("phase"))
    return jsonify(report), 200 if report["ok"] else 503

@app.get("/health")
def health():
    if request.args.get("learning") == "1":
        started = time.perf_counter()
        try:
            from guide_cycle import health as practice_health
            status = practice_health()
        finally:
            if timing := request.environ.get("hdvia.performance"):
                timing["learning_probe_ms"] = (time.perf_counter() - started) * 1000
        return jsonify(status), 200, {"Cache-Control":"no-store"}
    return jsonify({"status":"ok","service":"HDVIA","version":f"HDVIA {HDVIA_RELEASE_VERSION}","modules":["journey_intelligence","ai_copilot","ai_agent","external_connect","open_api","knowledge_learning","mobile_contract","weather_7_day","route_intelligence","geo_temporal_intelligence","continuous_learning","knowledge_hub","admin_full_control","continuous_knowledge_media_learning","autonomous_warehouse_sync"],"time":now()})

@app.get("/__version")
def build_info():
    # Public release identity only (the repository commit is public).
    # Never expose configuration, tokens, provider inventory or deployment internals.
    from release_identity import deployment_commit
    commit = deployment_commit()
    response = jsonify({"service":"HDVIA","version":f"HDVIA {HDVIA_RELEASE_VERSION}","commit":commit.lower()})
    response.headers["Cache-Control"] = "no-store"
    return response


@app.post("/api/v1/reports/system")
def private_system_report_api():
    # Disabled by default until UI, retention and access acceptance.
    if os.environ.get("HDVIA_PRIVATE_REPORTS_ENABLED") != "1":
        return jsonify({"ok":False,"error":"Chức năng chưa được kích hoạt."}),404
    actor = current_user(fresh=True)
    if not actor:
        return jsonify({"ok":False,"error":"Vui lòng đăng nhập lại."}),401
    if not require_csrf():
        return jsonify({"ok":False,"error":"Phiên bảo mật không hợp lệ."}),400
    if not request.is_json or request.content_length is None or not 0 < request.content_length <= 4096:
        return jsonify({"ok":False,"error":"Dữ liệu báo lỗi không hợp lệ."}),400
    from quick_incident_repository import submit
    conn = None
    try:
        payload = request.get_json(silent=True)
        conn = db()
        result = submit(conn, payload, actor_id=actor["id"],
                        session_version=int(session.get("session_version",1)))
    except ValueError:
        return jsonify({"ok":False,"error":"Dữ liệu báo lỗi không hợp lệ."}),400
    except Exception:
        return jsonify({"ok":False,"error":"Chưa lưu được báo lỗi. Vui lòng thử lại."}),503
    finally:
        if conn is not None:
            conn.close()
    if result in {"STORED","DUPLICATE"}:
        return jsonify({"ok":True,"state":"RECEIVED"}),201 if result=="STORED" else 200
    if result=="UNAUTHORIZED":
        return jsonify({"ok":False,"error":"Vui lòng đăng nhập lại."}),401
    if result=="CONFLICT":
        return jsonify({"ok":False,"error":"Mã yêu cầu đã được sử dụng."}),409
    if result=="RATE_LIMIT":
        return jsonify({"ok":False,"error":"Vui lòng thử lại sau."}),429
    return jsonify({"ok":False,"error":"Chưa lưu được báo lỗi."}),503


@app.post("/api/v1/journey/feedback")
@login_required
@permission_required("journey.read")
def journey_feedback_api():
    if not require_csrf(): return jsonify({"ok":False,"error":"Phiên bảo mật không hợp lệ. Vui lòng tải lại trang."}),400
    data=request.get_json(silent=True) or {}
    try: score=int(data.get("score",0))
    except (TypeError,ValueError): score=0
    if score not in (1,2,3,4,5): return jsonify({"error":"score phải từ 1 đến 5"}),400
    journey_id=data.get("journey_id"); comment=str(data.get("comment","")).strip()[:2000]
    if journey_id is not None and (not isinstance(journey_id,int) or isinstance(journey_id,bool) or journey_id<=0): return jsonify({"error":"Mã hành trình không hợp lệ"}),400
    user=current_user()
    if not user:
        return jsonify({"error":"Phiên đăng nhập đã hết hiệu lực."}),401
    c=db()
    try:
        if not _lock_journey_owner(c,user["id"],session.get("session_version",1)):
            return jsonify({"error":"Phiên đăng nhập đã hết hiệu lực."}),401
        if journey_id:
            row=c.execute("SELECT id FROM journeys WHERE id=? AND user_id=?",(journey_id,user["id"])).fetchone()
            if not row:
                return jsonify({"error":"Không tìm thấy hành trình"}),404
        cur=c.execute("INSERT INTO journey_feedback(user_id,journey_id,score,comment,created_at) VALUES(?,?,?,?,?)",
                      (user["id"],journey_id,score,comment,now()))
        c.commit()
        fid=cur.lastrowid
    finally:
        c.close()
    log(user["id"],"JOURNEY_FEEDBACK","JOURNEY")
    return jsonify({"ok":True,"feedback_id":fid})

@app.get("/admin/bao-loi")
@app.get("/quan-tri/bao-loi")
@role_required("SUPER_ADMIN")
def admin_private_reports():
    if os.environ.get("HDVIA_PRIVATE_REPORTS_ENABLED") != "1":
        return "Chức năng chưa được kích hoạt.",404
    from quick_incident_repository import review_summary, RETENTION_DAYS
    clock = datetime.now(timezone.utc)
    # Sign the snapshot boundary so a subsequent click cannot acknowledge
    # reports outside the view the administrator was presented with.
    stamp = clock.isoformat()
    signed = hmac.new(app.secret_key.encode("utf-8"),("report-review:"+stamp).encode("utf-8"),hashlib.sha256).hexdigest()
    c = db()
    try:
        rows = review_summary(c,now=clock)
    finally:
        c.close()
    return render_template("admin_private_reports.html",rows=rows,stamp=stamp,signature=signed,retention_days=RETENTION_DAYS)


@app.post("/admin/bao-loi")
@app.post("/quan-tri/bao-loi")
@role_required("SUPER_ADMIN")
def admin_private_reports_action():
    if os.environ.get("HDVIA_PRIVATE_REPORTS_ENABLED") != "1":
        return "Chức năng chưa được kích hoạt.",404
    if not require_csrf():
        return "Yêu cầu không hợp lệ",400
    from quick_incident_repository import acknowledge_group, purge_expired
    action = request.form.get("action")
    clock = datetime.now(timezone.utc)
    if action not in {"acknowledge","purge_expired"}:
        return "Yêu cầu không hợp lệ",400
    c = db()
    try:
        if action == "acknowledge":
            stamp=request.form.get("stamp","")
            signature=request.form.get("signature","")
            if len(stamp)>40 or len(signature)!=64:
                return "Yêu cầu không hợp lệ",400
            expected=hmac.new(app.secret_key.encode("utf-8"),("report-review:"+stamp).encode("utf-8"),hashlib.sha256).hexdigest()
            if not hmac.compare_digest(expected,signature):
                return "Yêu cầu không hợp lệ",400
            acknowledge_group(c,kind=request.form.get("kind"),component=request.form.get("component"),
                              through=stamp,now=clock)
        else:
            purge_expired(c,now=clock)
    except ValueError:
        return "Yêu cầu không hợp lệ",400
    finally:
        c.close()
    return redirect(url_for("admin_private_reports"))


@app.get("/admin/phan-quyen")
@app.get("/quan-tri/phan-quyen")
@role_required("ADMIN","SUPER_ADMIN")
def admin_permissions():
    c=db(); roles=["USER","GUIDE","PARTNER","ADMIN","SUPER_ADMIN"]
    rows=c.execute("SELECT role,permission,can_view,can_rate,can_publish,can_approve FROM role_permissions ORDER BY role,permission").fetchall(); c.close()
    return render_template("admin_permissions.html",roles=roles,rows=rows)

@app.get("/admin/xac-minh")
@app.get("/quan-tri/xac-minh")
@role_required("ADMIN","SUPER_ADMIN")
def admin_verification():
    c=db(); rows=c.execute("SELECT u.id,u.name,u.email,u.role,u.status,u.created_at,p.account_type,p.verification_status,p.verified_at,p.note FROM users u LEFT JOIN user_identity_profiles p ON p.user_id=u.id WHERE u.status<>'DELETED' ORDER BY u.id DESC LIMIT 500").fetchall(); c.close()
    return render_template("admin_verification.html",rows=rows)

@app.post("/admin/users/<int:user_id>/identity")
@app.post("/quan-tri/thanh-vien/<int:user_id>/dinh-danh")
@role_required("ADMIN","SUPER_ADMIN")
def admin_user_identity(user_id):
    if not require_csrf(): return "Yêu cầu không hợp lệ",400
    account_type=request.form.get("account_type","TRAVELER").upper()
    verification=request.form.get("verification_status","UNVERIFIED").upper()
    note=request.form.get("note","").strip()[:500]
    allowed={"TRAVELER","GUIDE","TOUR_OPERATOR","TRANSPORT","HOTEL","RESTAURANT","SHOPPING"}
    statuses={"UNVERIFIED","PENDING","VERIFIED","REJECTED","SUSPENDED"}
    if account_type not in allowed or verification not in statuses: return "Dữ liệu xác minh không hợp lệ",400
    actor=current_user()
    role_for_verified = {"GUIDE":"GUIDE", "TOUR_OPERATOR":"PARTNER", "TRANSPORT":"PARTNER", "HOTEL":"PARTNER", "RESTAURANT":"PARTNER", "SHOPPING":"PARTNER"}
    target_role = role_for_verified.get(account_type, "USER") if verification == "VERIFIED" else "USER"
    c=db()
    try:
        # Lock the eligible user row before changing identity; reject inactive,
        # removed and privileged accounts, including a concurrent status change.
        changed=c.execute("UPDATE users SET role=?,session_version=session_version+1 WHERE id=? AND status='ACTIVE' AND role NOT IN ('ADMIN','SUPER_ADMIN')",(target_role,user_id))
        if changed.rowcount != 1:
            c.rollback()
            return "Tài khoản không đủ điều kiện xác minh.",403
        c.execute("INSERT INTO user_identity_profiles(user_id,account_type,verification_status,verified_at,verified_by,note) VALUES(?,?,?,?,?,?) ON CONFLICT(user_id) DO UPDATE SET account_type=excluded.account_type,verification_status=excluded.verification_status,verified_at=excluded.verified_at,verified_by=excluded.verified_by,note=excluded.note",(user_id,account_type,verification,now() if verification=="VERIFIED" else None,actor["id"],note))
        c.commit()
    except Exception:
        c.rollback()
        raise
    finally:
        c.close()
    log(actor["id"],"USER_IDENTITY_UPDATED","USER",user_id,f"{account_type}/{verification}; role={target_role}")
    flash("Đã cập nhật nhóm và trạng thái xác minh. Chỉ tài khoản được quản trị viên VERIFIED mới được cấp quyền HDV/Đối tác.")
    return redirect(url_for("admin_verification"))

@app.post("/admin/kinh-nghiem/<int:post_id>/policy")
@app.post("/quan-tri/kiem-duyet-kho-nghe/<int:post_id>/chinh-sach")
@role_required("ADMIN","SUPER_ADMIN")
def admin_knowledge_policy(post_id):
    if not require_csrf(): return "Yêu cầu không hợp lệ",400
    visibility=request.form.get("visibility","PUBLIC").upper(); allow_ai=1 if request.form.get("allow_ai")=="1" else 0; allow_community=1 if request.form.get("allow_community")=="1" else 0
    if visibility not in {"PUBLIC","GUIDE_ONLY","PARTNER_ONLY","PRIVATE"}: return "Phạm vi hiển thị không hợp lệ",400
    c=db(); c.execute("INSERT INTO knowledge_policies(post_id,visibility,allow_ai,allow_community,moderation_note,updated_by,updated_at) VALUES(?,?,?,?,?,?,?) ON CONFLICT(post_id) DO UPDATE SET visibility=excluded.visibility,allow_ai=excluded.allow_ai,allow_community=excluded.allow_community,updated_by=excluded.updated_by,updated_at=excluded.updated_at",(post_id,visibility,allow_ai,allow_community,request.form.get("moderation_note","").strip()[:500],current_user()["id"],now())); c.commit(); c.close(); log(current_user()["id"],"KNOWLEDGE_POLICY_UPDATED","KNOWLEDGE",post_id,visibility); flash("Đã cập nhật phạm vi và quyền sử dụng bài viết."); return redirect(url_for("admin_knowledge"))

@app.get("/admin")
@app.get("/quan-tri")
@role_required("ADMIN","SUPER_ADMIN")
def admin_dashboard():
    c=db()
    stats={
        "users": c.execute("SELECT COUNT(*) FROM users").fetchone()[0],
        "active_users": c.execute("SELECT COUNT(*) FROM users WHERE status='ACTIVE'").fetchone()[0],
        "pending_guides": c.execute("SELECT COUNT(*) FROM guide_applications WHERE status='PENDING_REVIEW'").fetchone()[0],
        "pending_verifications": c.execute("SELECT COUNT(*) FROM user_identity_profiles WHERE verification_status='PENDING'").fetchone()[0],
        "pending_partners": c.execute("SELECT COUNT(*) FROM partner_applications WHERE status='PENDING_REVIEW'").fetchone()[0],
        "pending_knowledge": c.execute("SELECT COUNT(*) FROM knowledge_posts WHERE status='PENDING_REVIEW'").fetchone()[0],
        "warehouse": c.execute("SELECT COUNT(*) FROM warehouse_records").fetchone()[0],
        "published_knowledge": c.execute("SELECT COUNT(*) FROM knowledge_posts WHERE status='PUBLISHED'").fetchone()[0],
        "audit": c.execute("SELECT COUNT(*) FROM audit_logs").fetchone()[0],
    }
    from admin_operations import automation_status, learning_status, storage_backend
    backend = storage_backend(c)
    c.close()
    from hdvia_process_registry import process_inventory
    return render_template("admin_dashboard.html", stats=stats, processes=process_inventory(Path(app.root_path)),
                           automation=automation_status(db, os.environ), backend=backend,
                           learning=learning_status(db))

@app.get("/admin/doi-tac")
@app.get("/quan-tri/doi-tac")
@role_required("ADMIN","SUPER_ADMIN")
def admin_partners():
    c=db()
    rows=c.execute("SELECT p.*,u.name,u.email,u.status AS user_status FROM partner_applications p JOIN users u ON u.id=p.user_id ORDER BY p.id DESC LIMIT 500").fetchall()
    c.close()
    return render_template("admin_partners.html",rows=rows)


def _review_business_application(kind, appid):
    if not require_csrf():
        return "Yêu cầu không hợp lệ", 400
    action = request.form.get("action", "").upper()
    statuses = {"APPROVE": "APPROVED", "REJECT": "REJECTED", "MORE": "NEED_MORE_INFORMATION",
                "NEED_MORE_INFORMATION": "NEED_MORE_INFORMATION"}
    if action not in statuses:
        return "Dữ liệu xử lý không hợp lệ", 400
    actor = current_user()
    if not actor or actor["role"] not in ("ADMIN", "SUPER_ADMIN"):
        return "403 Forbidden", 403
    note = request.form.get("note", "").strip()[:500]
    status = statuses[action]
    expected = request.form.get("review_status")
    guide = kind == "GUIDE"
    table = "guide_applications" if guide else "partner_applications"
    application_type = "'GUIDE' AS account_type" if guide else "account_type"
    c = db()
    try:
        lock = _account_write_lock(c)
        application = c.execute(f"SELECT user_id FROM {table} WHERE id=?", (appid,)).fetchone()
        if not application:
            return "Không tìm thấy hồ sơ.", 404
        uid = application["user_id"]
        eligible = c.execute("SELECT id FROM users WHERE id=? AND status='ACTIVE' AND role NOT IN ('ADMIN','SUPER_ADMIN')" + lock, (uid,)).fetchone()
        if not eligible:
            return "Tài khoản không đủ điều kiện xác minh.", 403
        latest = c.execute(f"SELECT id,status,{application_type} FROM {table} WHERE user_id=? ORDER BY id DESC LIMIT 1", (uid,)).fetchone()
        identity = c.execute("SELECT account_type FROM user_identity_profiles WHERE user_id=?", (uid,)).fetchone()
        if (not latest or latest["id"] != appid or (expected and latest["status"] != expected)
                or (identity and identity["account_type"] != latest["account_type"])):
            return "Hồ sơ hoặc danh tính vừa thay đổi. Vui lòng tải lại trang.", 409
        if not identity:
            # Legacy pending applications may predate identity profiles.
            other_table = "partner_applications" if guide else "guide_applications"
            competing = c.execute(f"SELECT 1 FROM {other_table} WHERE user_id=? LIMIT 1", (uid,)).fetchone()
            if latest["status"] != "PENDING_REVIEW" or competing:
                return "Cần xác minh lại danh tính trước khi xử lý hồ sơ.", 409
        if status == latest["status"]:
            return "Hồ sơ đã có kết quả này.", 409

        stamp = now()
        if action == "APPROVE":
            verification = "VERIFIED"
            c.execute("UPDATE users SET role=?,trust_level='L2',session_version=session_version+1 WHERE id=?", (kind, uid))
        else:
            verification = "REJECTED" if action == "REJECT" else "PENDING"
            c.execute("UPDATE users SET role='USER',trust_level='L1',session_version=session_version+1 WHERE id=?", (uid,))
        c.execute("""INSERT INTO user_identity_profiles(user_id,account_type,verification_status,verified_at,verified_by,note)
                  VALUES(?,?,?,?,?,?) ON CONFLICT(user_id) DO UPDATE SET verification_status=excluded.verification_status,
                  verified_at=excluded.verified_at,verified_by=excluded.verified_by,note=excluded.note""",
                  (uid, latest["account_type"], verification, stamp if verification == "VERIFIED" else None, actor["id"], note))
        c.execute(f"UPDATE {table} SET status=?,admin_note=?,reviewed_by=?,reviewed_at=? WHERE id=?",
                  (status, note, actor["id"], stamp, appid))

        label = "HDV" if guide else "đối tác"
        titles = {"APPROVED": f"Hồ sơ {label} đã được duyệt", "REJECTED": f"Hồ sơ {label} chưa được chấp thuận",
                  "NEED_MORE_INFORMATION": f"Hồ sơ {label} cần bổ sung"}
        message = "Bạn có thể xem kết quả và ghi chú của quản trị viên trong Tài khoản."
        c.execute("INSERT INTO notifications(user_id,category,title,message,link,created_at) VALUES(?,?,?,?,?,?)",
                  (uid, kind, titles[status], message, "/tai-khoan", stamp))
        audit_action = action if guide else "PARTNER_" + action
        c.execute("INSERT INTO audit_logs(actor_id,action,target_type,target_id,detail,ip,created_at) VALUES(?,?,?,?,?,?,?)",
                  (actor["id"], audit_action, kind + "_APPLICATION", appid, status, request.remote_addr or "", stamp))
        c.commit()
    finally:
        c.close()
    flash("Đã cập nhật hồ sơ.")
    return redirect(url_for("admin_guide", appid=appid) if guide else url_for("admin_partners"))


@app.post("/admin/doi-tac/<int:appid>")
@app.post("/quan-tri/doi-tac/<int:appid>")
@role_required("ADMIN","SUPER_ADMIN")
def admin_partner_update(appid):
    return _review_business_application("PARTNER", appid)

@app.get("/admin/api-keys")
@app.get("/quan-tri/khoa-api")
@role_required("SUPER_ADMIN")
def admin_api_keys():
    c=db(); rows=c.execute("SELECT id,name,status,created_at,owner_id FROM api_keys ORDER BY id DESC LIMIT 200").fetchall(); c.close()
    return render_template("admin_api_keys.html",rows=rows)

@app.get("/admin/users")
@app.get("/quan-tri/thanh-vien")
@role_required("ADMIN","SUPER_ADMIN")
def admin_users():
    c=db(); rows=c.execute("SELECT u.id,u.name,u.email,u.role,u.trust_level,u.status,u.created_at,p.account_type,p.verification_status FROM users u LEFT JOIN user_identity_profiles p ON p.user_id=u.id WHERE u.status<>'DELETED' ORDER BY u.id DESC LIMIT 500").fetchall(); c.close()
    return render_template("admin_users.html",rows=rows)

@app.post("/admin/users/<int:user_id>/update")
@app.post("/quan-tri/thanh-vien/<int:user_id>/cap-nhat")
@role_required("ADMIN","SUPER_ADMIN")
def admin_user_update(user_id):
    if not require_csrf(): return "Yêu cầu không hợp lệ", 400
    role=request.form.get("role","USER").strip().upper()
    status=request.form.get("status","ACTIVE").strip().upper()
    if role not in ("USER","GUIDE","PARTNER","ADMIN","SUPER_ADMIN") or status not in ("ACTIVE","SUSPENDED","PENDING"):
        return "Dữ liệu quyền không hợp lệ",400
    actor=current_user()
    if user_id==actor["id"] and role != "SUPER_ADMIN":
        return "Không thể tự hạ quyền tài khoản quản trị hiện tại.",400
    # ADMIN không được tự cấp ADMIN/SUPER_ADMIN; chỉ SUPER_ADMIN mới được quản lý cấp quản trị.
    if actor["role"] == "ADMIN" and role in ("ADMIN","SUPER_ADMIN"):
        return "Chỉ SUPER_ADMIN mới được cấp quyền quản trị.",403
    c=db()
    try:
        target=c.execute("SELECT role,status,session_version FROM users WHERE id=?",(user_id,)).fetchone()
        if not target:
            return "Không tìm thấy tài khoản.",404
        if target["status"]=="DELETED":
            return "Không thể khôi phục tài khoản đã xóa bằng chức năng đổi quyền.",403
        if actor["role"]=="ADMIN" and target["role"] in ("ADMIN","SUPER_ADMIN"):
            return "ADMIN không được thay đổi tài khoản quản trị cấp cao.",403
        if user_id==actor["id"] and status!="ACTIVE":
            return "Không thể tự khóa tài khoản quản trị hiện tại.",400
        if role in ("GUIDE","PARTNER"):
            if role == "GUIDE":
                verified=c.execute("SELECT verification_status FROM user_identity_profiles WHERE user_id=? AND account_type='GUIDE'",(user_id,)).fetchone()
            else:
                verified=c.execute("SELECT verification_status FROM user_identity_profiles WHERE user_id=? AND account_type IN ('TOUR_OPERATOR','TRANSPORT','HOTEL','RESTAURANT','SHOPPING')",(user_id,)).fetchone()
            if not verified or verified["verification_status"] != "VERIFIED":
                return "Nhóm nghiệp vụ không khớp hoặc hồ sơ chưa VERIFIED; không thể cấp quyền.",403
        changed=c.execute("UPDATE users SET role=?,status=?,session_version=session_version+1 WHERE id=? AND status=? AND role=? AND session_version=? AND status<>'DELETED'",(role,status,user_id,target["status"],target["role"],target["session_version"]))
        if changed.rowcount!=1:
            c.rollback()
            return "Tài khoản vừa thay đổi; cần kiểm tra lại.",409
        c.commit()
    except Exception:
        c.rollback()
        raise
    finally:
        c.close()
    log(actor["id"],"USER_ADMIN_UPDATE","USER",user_id,f"role={role};status={status};session_invalidated=1")
    flash("Đã cập nhật quyền và trạng thái thành viên.")
    return redirect(url_for("admin_users"))

@app.get("/admin/kho-du-lieu-8")
@app.get("/quan-tri/kho-du-lieu-8")
@role_required("ADMIN","SUPER_ADMIN")
def admin_data_core():
    return render_template_string("""{% extends 'base.html' %}{% block title %}8 kho dữ liệu – HDVIA{% endblock %}{% block content %}<div class="page-head"><div><span class="eyebrow">HDVIA DATA CORE</span><h1>8 kho dữ liệu sống</h1><p>Kiến trúc dữ liệu chuẩn hóa, có nguồn, phiên bản và trạng thái kiểm duyệt.</p></div></div><div class="warehouse-grid">{% for k in collections %}<div class="card"><span class="eyebrow">{{k}}</span><h2>{{schema[k].label}}</h2><p>Trường bắt buộc: {{schema[k].required|join(', ')}}</p><span class="badge">{{counts[k]}} bản ghi</span></div>{% endfor %}</div>{% endblock %}""",collections=CORE_COLLECTIONS,schema=core_schema()["collections"],counts=counts_core())

def counts_core():
    c=db(); out={}
    for k in CORE_COLLECTIONS:
        out[k]=c.execute("SELECT COUNT(*) FROM warehouse_records WHERE kind=?",(k,)).fetchone()[0]
    c.close(); return out

@app.get("/admin/hoc-hoi-cap-nhat")
@app.get("/quan-tri/hoc-hoi-cap-nhat")
@role_required("ADMIN","SUPER_ADMIN")
def admin_learning_center():
    from admin_operations import learning_status
    from qa.acceptance_board import readiness
    from release_identity import deployment_commit

    report = learning_status(db, review=request.args)
    report["acceptance"] = readiness(os.environ, deployment_commit(), phase=request.args.get("phase"))
    return render_template("admin_learning_center.html", learning=report), 200 if report["ok"] else 503

@app.get("/admin/kho-du-lieu")
@app.get("/quan-tri/kho-du-lieu")
@role_required("ADMIN","SUPER_ADMIN")
def admin_data_warehouse():
    schema = warehouse_schema().get("collections", {})
    c = db()
    counts = {kind: c.execute("SELECT COUNT(*) FROM warehouse_records WHERE kind=?", (kind,)).fetchone()[0] for kind in COLLECTIONS}
    c.close()
    return render_template("admin_data_warehouse.html", schema=schema, counts=counts)

@app.post("/admin/kho-du-lieu/add")
@app.post("/quan-tri/kho-du-lieu/them")
@role_required("ADMIN","SUPER_ADMIN")
def admin_data_warehouse_add():
    if not require_csrf(): return "Yêu cầu không hợp lệ", 400
    kind = request.form.get("kind", "").strip()
    try:
        payload = normalize_record(kind, request.form.to_dict(flat=True))
    except ValueError as exc:
        flash(str(exc)); return redirect(url_for("admin_data_warehouse"))
    c = db(); cur = c.execute("INSERT INTO warehouse_records(kind,payload_json,status,created_by,created_at,updated_at) VALUES(?,?,?,?,?,?)", (kind, json.dumps(payload, ensure_ascii=False), payload.get("status", "DRAFT") or "DRAFT", current_user()["id"], now(), now())); rid = cur.lastrowid; c.commit(); c.close()
    log(current_user()["id"], "WAREHOUSE_RECORD_CREATED", "WAREHOUSE", rid, kind)
    flash("Đã nạp dữ liệu vào Kho dữ liệu HDVIA.")
    return redirect(url_for("admin_data_warehouse"))

@app.get("/admin/kho-du-lieu/export/<kind>")
@app.get("/quan-tri/kho-du-lieu/xuat/<kind>")
@role_required("ADMIN","SUPER_ADMIN")
def admin_data_warehouse_export(kind):
    if kind not in COLLECTIONS: return "Loại dữ liệu không hợp lệ", 400
    c = db(); rows = c.execute("SELECT payload_json FROM warehouse_records WHERE kind=? ORDER BY id", (kind,)).fetchall(); c.close()
    records = [json.loads(r["payload_json"]) for r in rows]
    response = jsonify({"version":"1.0","kind":kind,"count":len(records),"records":records})
    response.headers["Content-Disposition"] = f'attachment; filename="hdvia_{kind}.json"'
    return response

@app.get("/api/v1/data-acquisition/status")
def data_acquisition_status():
    return jsonify({"ok":True,"version":"1.0.0","manifest":source_manifest()})

@app.post("/api/v1/data-acquisition/fetch")
@login_required
def data_acquisition_fetch():
    if effective_role(current_user()) not in ("ADMIN","SUPER_ADMIN"):
        return jsonify({"ok":False,"error":"Chỉ ADMIN/SUPER_ADMIN được chạy ingestion."}),403
    body=request.get_json(silent=True) or {}
    url=(body.get("url") or "").strip()
    kind=(body.get("kind") or "knowledge").strip()
    if not url: return jsonify({"ok":False,"error":"Thiếu url."}),400
    try:
        item=candidate_from_web(url=url, requested_kind=kind, destination_id=(body.get("destination_id") or ""), admin_id=(body.get("admin_id") or ""))
    except (ValueError, RuntimeError) as exc:
        return jsonify({"ok":False,"error":str(exc)}),400
    c=db(); now_s=now(); rec=item["record"]; rec["status"]="CANDIDATE"
    cur=c.execute("INSERT INTO warehouse_records(kind,payload_json,status,created_by,created_at,updated_at) VALUES(?,?,?,?,?,?)", (item["kind"], json.dumps(rec,ensure_ascii=False), "CANDIDATE", current_user()["id"], now_s, now_s))
    # Store lineage as a separate first-class warehouse record.
    lin=item["lineage"]; c.execute("INSERT INTO warehouse_records(kind,payload_json,status,created_by,created_at,updated_at) VALUES(?,?,?,?,?,?)", ("lineage", json.dumps(lin,ensure_ascii=False), "CANDIDATE", current_user()["id"], now_s, now_s))
    c.commit(); c.close(); log(current_user()["id"],"DATA_ACQUISITION_CANDIDATE","WAREHOUSE",cur.lastrowid,item["kind"]+" <- "+item["fetch"]["url"])
    return jsonify({"ok":True,"status":"CANDIDATE","kind":item["kind"],"record":rec,"lineage":lin,"fetch":item["fetch"]}),201

@app.get("/api/v1/data-acquisition/google-search")
@login_required
def data_acquisition_google_search():
    if effective_role(current_user()) not in ("ADMIN","SUPER_ADMIN"):
        return jsonify({"ok":False,"error":"Chỉ ADMIN/SUPER_ADMIN được dùng connector."}),403
    q=(request.args.get("q") or "").strip()
    if not q:return jsonify({"ok":False,"error":"Thiếu q."}),400
    try:
        num = max(1, min(10, int(request.args.get("num", 5))))
        return jsonify({"ok":True,"query":q,"results":google_cse_search(q,num=num)})
    except (ValueError,RuntimeError) as exc:
        return jsonify({"ok":False,"error":str(exc)}),400

@app.post("/api/v1/tour-reference/observations")
@login_required
def tour_reference_observations_ingest():
    """Intake is fail-closed until company/domain registry is verified."""
    if effective_role(current_user()) not in ("ADMIN", "SUPER_ADMIN"):
        return jsonify({"ok": False, "error": "Chỉ ADMIN/SUPER_ADMIN được nạp dữ liệu."}), 403
    return jsonify({
        "ok": False,
        "status": "DISABLED_PENDING_SOURCE_REGISTRY",
        "error": "Tiếp nhận tên địa điểm đang tạm khóa cho đến khi xác minh danh mục công ty và domain nguồn.",
    }), 410


@app.post("/api/v1/tour-reference/collect")
@login_required
def tour_reference_collect_page():
    """Network collection is disabled until source-policy and telemetry controls are verified."""
    if effective_role(current_user()) not in ("ADMIN", "SUPER_ADMIN"):
        return jsonify({"ok": False, "error": "Chỉ ADMIN/SUPER_ADMIN được thu thập nguồn."}), 403
    return jsonify({
        "ok": False,
        "status": "DISABLED_PENDING_SAFETY_REVIEW",
        "error": "Thu thập trực tiếp từ trang nguồn đang tạm khóa; chỉ tiếp nhận danh sách tên địa điểm đã được xử lý.",
    }), 410


@app.get("/api/v1/tour-reference/observations")
@login_required
def tour_reference_observations_list():
    if effective_role(current_user()) not in ("ADMIN", "SUPER_ADMIN"):
        return jsonify({"ok": False, "error": "Chỉ ADMIN/SUPER_ADMIN được xem dữ liệu này."}), 403
    c = None
    try:
        limit = max(1, min(int(request.args.get("limit", 100)), 500))
        c = db()
        rows = list_name_observations(c, limit=limit)
        return jsonify({"ok": True, "count": len(rows), "records": rows})
    except (TypeError, ValueError):
        return jsonify({"ok": False, "error": "Giới hạn truy vấn không hợp lệ."}), 400
    except Exception:
        app.logger.exception("Tour-reference observation listing failed")
        return jsonify({"ok": False, "error": "Không thể đọc danh sách quan sát địa điểm."}), 500
    finally:
        if c is not None:
            c.close()


@app.get("/api/v1/tour-reference/review-preview")
@login_required
def tour_reference_review_preview():
    """Read-only admin preview; suggestions never approve or publish observations."""
    if effective_role(current_user()) not in ("ADMIN", "SUPER_ADMIN"):
        return jsonify({"ok": False, "error": "Chỉ ADMIN/SUPER_ADMIN được xem đề xuất ghép."}), 403
    c = None
    try:
        limit = max(1, min(int(request.args.get("limit", 100)), 200))
        c = db()
        observations = list_name_observations(c, limit=limit)
        c.close()
        c = None
        core_records = DataCoreBridge(db).load_active()
        previews = []
        for observation in observations:
            match = suggest_existing_entity_matches(
                observation.get("observed_place_name") or "",
                destinations=core_records.get("destinations", []),
                administrative=core_records.get("administrative", []),
            )
            previews.append({
                "observation_id": observation.get("observation_id"),
                "observed_name": observation.get("observed_place_name") or "",
                "observed_at": observation.get("observed_at"),
                "source_company_id": observation.get("source_company_id"),
                "source_url": observation.get("source_url"),
                "source_verification": "UNVERIFIED_REGISTRY_NOT_IMPLEMENTED",
                "review_status": "PENDING_HUMAN_REVIEW",
                "match_suggestion": match,
                "publishable": False,
            })
        return jsonify({
            "ok": True,
            "mode": "READ_ONLY_PREVIEW",
            "count": len(previews),
            "records": previews,
            "notice": "Đề xuất không phải quyết định phê duyệt; nguồn chưa được xác minh qua danh mục domain.",
        })
    except (TypeError, ValueError):
        return jsonify({"ok": False, "error": "Giới hạn truy vấn không hợp lệ."}), 400
    except Exception:
        app.logger.exception("Tour-reference review preview failed")
        return jsonify({"ok": False, "error": "Không thể tạo bản xem trước ghép địa điểm."}), 500
    finally:
        if c is not None:
            c.close()


@app.get("/api/v1/data-warehouse/<kind>")
def data_warehouse_api(kind):
    if kind not in COLLECTIONS: return jsonify({"ok":False,"error":"Loại dữ liệu không hợp lệ."}),400
    c=db(); rows=c.execute("SELECT payload_json FROM warehouse_records WHERE kind=? AND status IN ('PUBLISHED','ACTIVE') ORDER BY id",(kind,)).fetchall(); c.close()
    return jsonify({"ok":True,"version":"1.0","kind":kind,"count":len(rows),"records":[json.loads(r["payload_json"]) for r in rows]})

@app.get("/api/v1/data-core/audit")
def data_core_audit():
    """Read-only aggregate audit of persistent core rows and legacy compatibility rows."""
    legacy_id_fields={"destinations":"slug","knowledge":"title","experiences":"title"}
    c=db()
    try:
        core_records={kind:[] for kind in CORE_COLLECTIONS}
        warehouse_row_counts={}
        core_row_counts={}
        core_status={}
        legacy_compatibility={}
        unclassified_rows={}
        invalid_json={}
        for kind in CORE_COLLECTIONS:
            rows=c.execute(
                "SELECT payload_json,status FROM warehouse_records WHERE kind=? ORDER BY id",
                (kind,)
            ).fetchall()
            warehouse_row_counts[kind]=len(rows)
            statuses={}
            legacy_count=0
            unclassified_count=0
            bad=0
            core_count=0
            for row in rows:
                status=str(row["status"] or "UNKNOWN").upper()
                try:
                    payload=json.loads(row["payload_json"])
                except (TypeError,ValueError,json.JSONDecodeError):
                    bad+=1
                    continue
                core_id=payload.get(CORE_ID_FIELDS[kind])
                if not core_id:
                    legacy_field=legacy_id_fields.get(kind)
                    if legacy_field and payload.get(legacy_field):
                        legacy_count+=1
                    else:
                        unclassified_count+=1
                    continue
                core_count+=1
                statuses[status]=statuses.get(status,0)+1
                if status in {"ACTIVE","PUBLISHED"}:
                    core_records[kind].append(payload)
            core_row_counts[kind]=core_count
            core_status[kind]=statuses
            legacy_compatibility[kind]=legacy_count
            unclassified_rows[kind]=unclassified_count
            invalid_json[kind]=bad
        legacy_counts={}
        for kind in COLLECTIONS:
            legacy_counts[kind]=c.execute(
                "SELECT COUNT(*) FROM warehouse_records WHERE kind=?",
                (kind,)
            ).fetchone()[0]
        actor_row=c.execute(
            "SELECT COUNT(*) FROM users WHERE role IN ('SUPER_ADMIN','ADMIN') AND status='ACTIVE'"
        ).fetchone()
        active_admin_actor=bool(actor_row[0] if actor_row else 0)
    finally:
        c.close()
    integrity=graph_integrity_report(core_records)
    duplicate_groups=[]
    seen_duplicate_keys=set()
    for issue in integrity.get("issues",[]):
        if issue.get("type")!="DUPLICATE_ID":
            continue
        kind=str(issue.get("kind") or "")
        rid=str(issue.get("id") or "")
        key=(kind,rid)
        if key in seen_duplicate_keys or kind not in CORE_COLLECTIONS:
            continue
        seen_duplicate_keys.add(key)
        field=CORE_ID_FIELDS[kind]
        matching=[row for row in core_records.get(kind,[]) if str(row.get(field) or "")==rid]
        canonical=[json.dumps(row,ensure_ascii=False,sort_keys=True,separators=(",",":")) for row in matching]
        all_fields=set().union(*(row.keys() for row in matching)) if matching else set()
        varying_fields=sorted(
            field for field in all_fields
            if len({json.dumps(row.get(field),ensure_ascii=False,sort_keys=True) for row in matching})>1
        )
        duplicate_groups.append({
            "kind":kind,"id":rid,"row_count":len(matching),
            "distinct_payloads":len(set(canonical)),
            "varying_fields":varying_fields,
            "content_variants":len({str(row.get("content") or "") for row in matching}),
            "updated_at_values":sorted({str(row.get("updated_at") or "") for row in matching if row.get("updated_at")}),
            "sources":sorted({str(row.get("source") or "") for row in matching if row.get("source")}),
            "admin_ids":sorted({str(row.get("admin_id") or "") for row in matching if row.get("admin_id")}),
            "destination_ids":sorted({str(row.get("destination_id") or "") for row in matching if row.get("destination_id")}),
            "titles":sorted({str(row.get("title") or "") for row in matching if row.get("title")}),
            "record_refs":sorted({str(row.get("record_ref") or "") for row in matching if row.get("record_ref")})
        })
    issue_groups={}
    issue_samples=[]
    for issue in integrity.get("issues",[]):
        key=str(issue.get("kind","unknown"))+":"+str(issue.get("type","unknown"))
        issue_groups[key]=issue_groups.get(key,0)+1
        if len(issue_samples)<50:
            issue_samples.append({
                field:issue[field] for field in
                ("kind","type","id","field","value","target","record_ref")
                if field in issue
            })
    response=jsonify({
        "ok":True,
        "read_only":True,
        "backend":"postgres" if database_url() else ("unavailable" if os.environ.get("VERCEL") else "sqlite"),
        "persistent":bool(database_url()),
        "core":{
            "warehouse_row_counts":warehouse_row_counts,
            "core_record_counts":core_row_counts,
            "active_counts":{k:len(v) for k,v in core_records.items()},
            "status_counts":core_status,
            "legacy_compatibility_counts":legacy_compatibility,
            "unclassified_rows":unclassified_rows,
            "invalid_json":invalid_json
        },
        "legacy_total_counts":legacy_counts,
        "bootstrap":{"active_admin_actor_available":active_admin_actor},
        "integrity":{
            "ok":integrity.get("ok",False),
            "issue_count":len(integrity.get("issues",[])),
            "duplicate_ids":integrity.get("duplicate_ids",0),
            "broken_references":integrity.get("broken_references",0),
            "missing_lineage":integrity.get("missing_lineage",0),
            "issues_by_kind_type":issue_groups,
            "issue_samples":issue_samples,
            "duplicate_groups":duplicate_groups
        }
    })
    response.headers["Cache-Control"]="no-store"
    return response

@app.get("/api/v1/data-core/context/<journey_id>")
def data_core_context(journey_id):
    """Return one linked context graph for a journey across all eight domains."""
    records=DataCoreBridge(db).load_active()
    graph=resolve_context(records, journey_id=journey_id)
    return jsonify({"ok":True,"version":"2.0.0-linked","journey_id":journey_id,"graph":graph,"counts":{k:len(v) for k,v in graph.items()}})

@app.get("/api/v1/data-core/context/destination/<destination_id>")
def data_core_destination_context(destination_id):
    """Return all eight-domain records linked to a destination."""
    records=DataCoreBridge(db).load_active()
    graph=resolve_context(records, destination_id=destination_id)
    return jsonify({"ok":True,"version":"2.0.0-linked","destination_id":destination_id,"graph":graph,"counts":{k:len(v) for k,v in graph.items()}})

@app.get("/admin/guides")
@app.get("/quan-tri/huong-dan-vien")
@role_required("ADMIN","SUPER_ADMIN")
def admin_guides():
    c=db(); rows=c.execute("SELECT g.id,g.card_type,g.status,u.name,u.email FROM guide_applications g JOIN users u ON u.id=g.user_id ORDER BY g.id DESC").fetchall(); c.close(); return render_template("admin_guides.html",rows=rows)

@app.route("/admin/guides/<int:appid>",methods=["GET","POST"])
@app.route("/quan-tri/huong-dan-vien/<int:appid>",methods=["GET","POST"])
@role_required("ADMIN","SUPER_ADMIN")
def admin_guide(appid):
    if request.method == "POST":
        return _review_business_application("GUIDE", appid)
    c = db()
    try:
        g = c.execute("""SELECT g.id,g.user_id,g.card_number,g.card_type,g.area,g.languages,g.status,g.admin_note,
                         u.name,u.email,u.phone FROM guide_applications g JOIN users u ON u.id=g.user_id WHERE g.id=?""",
                      (appid,)).fetchone()
    finally:
        c.close()
    if not g:
        return "Không tìm thấy hồ sơ.", 404
    return render_template("admin_guide.html", g=g)


@app.get("/admin/guides/<int:appid>/image")
@app.get("/quan-tri/huong-dan-vien/<int:appid>/anh")
@role_required("ADMIN","SUPER_ADMIN")
def guide_image(appid):
    from guide_card import CARD_PREFIX, card_bytes

    c = db()
    try:
        row = c.execute("SELECT card_image FROM guide_applications WHERE id=?", (appid,)).fetchone()
    finally:
        c.close()
    if not row or not row["card_image"]:
        return "Không tìm thấy ảnh thẻ.", 404
    stored = row["card_image"]
    if stored.startswith(CARD_PREFIX):
        try:
            response = app.response_class(card_bytes(stored), mimetype="image/jpeg")
        except ValueError:
            return "Không đọc được ảnh thẻ.", 404
    else:
        response = send_from_directory(UPLOAD, stored)
    response.headers["Cache-Control"] = "private, no-store"
    return response

@app.get("/admin/kinh-nghiem")
@app.get("/quan-tri/kiem-duyet-kho-nghe")
@role_required("ADMIN","SUPER_ADMIN")
def admin_knowledge():
    c=db(); rows=c.execute("SELECT k.*,u.name,u.email,p.visibility,p.allow_ai,p.allow_community,p.moderation_note FROM knowledge_posts k JOIN users u ON u.id=k.user_id LEFT JOIN knowledge_policies p ON p.post_id=k.id ORDER BY k.id DESC LIMIT 300").fetchall(); c.close()
    return render_template("admin_knowledge.html",rows=rows)

@app.post("/admin/kinh-nghiem/<int:post_id>/<action>", endpoint="admin_knowledge_action_legacy")
@app.post("/quan-tri/kiem-duyet-kho-nghe/<int:post_id>/xuat-ban", defaults={"action": "publish"})
@app.post("/quan-tri/kiem-duyet-kho-nghe/<int:post_id>/tu-choi", defaults={"action": "reject"})
@role_required("ADMIN","SUPER_ADMIN")
def admin_knowledge_action(post_id, action):
    if not require_csrf(): return "Yêu cầu không hợp lệ", 400
    if action not in ("publish","reject"):
        return "Không hợp lệ",400
    c=db(); status="PUBLISHED" if action=="publish" else "REJECTED"; c.execute("UPDATE knowledge_posts SET status=?,updated_at=? WHERE id=?",(status,now(),post_id)); c.commit(); c.close()
    log(current_user()["id"],"KNOWLEDGE_"+action.upper(),"KNOWLEDGE",post_id)
    flash("Đã cập nhật bài viết.")
    return redirect(url_for("admin_knowledge"))

@app.get("/ai-assistant")
def ai_assistant_alias(): return redirect_with_query(url_for("ai_assistant"))

@app.get("/knowledge")
def knowledge_alias(): return redirect_with_query(url_for("knowledge"))

@app.get("/terms")
def terms_alias(): return redirect_with_query(url_for("terms"))

@app.get("/privacy")
def privacy_alias(): return redirect_with_query(url_for("privacy"))

@app.get("/dieu-khoan")
def terms(): return render_template("terms.html")

@app.get("/chinh-sach")
@app.get("/chinh-sach-rieng-tu")
def privacy(): return render_template("privacy.html")

@app.get("/chinh-sach-du-lieu")
def data_policy(): return render_template("data_policy.html")

@app.post("/account/delete")
@app.post("/tai-khoan/xoa-tai-khoan")
@login_required
def account_delete():
    if not require_csrf(): return "Yêu cầu không hợp lệ", 400
    uid=current_user()["id"]
    try:
        removed = delete_account(uid, deleted_by=uid, permanent_ban=False, deletion_type='SELF_DELETED')
    except (JourneyCleanupUnavailable, RuntimePostgresError, sqlite3.DatabaseError):
        return "Chưa thể xóa tài khoản và hành trình. Vui lòng thử lại sau.", 503
    if not removed:
        return "Không tìm thấy tài khoản đang hoạt động.", 404
    session.clear(); flash("Tài khoản đã được xoá. Bạn có thể đăng ký lại bằng thông tin cũ.")
    return redirect(url_for("home"))

@app.post("/admin/users/<int:user_id>/delete")
@app.post("/quan-tri/thanh-vien/<int:user_id>/xoa")
@role_required("ADMIN","SUPER_ADMIN")
def admin_user_delete(user_id):
    if not require_csrf(): return "Yêu cầu không hợp lệ", 400
    actor = current_user()
    if not actor: return "403 Forbidden", 403
    if user_id == actor["id"]: return "Không thể tự xoá tài khoản quản trị hiện tại.",400
    permanent=request.form.get("permanent_ban") == "1"
    try:
        removed = delete_account(user_id, deleted_by=actor["id"], permanent_ban=permanent,
                                 deletion_type='ADMIN_DELETED', admin_role=actor["role"])
    except PermissionError:
        return "Chỉ SUPER_ADMIN mới được xóa tài khoản quản trị.", 403
    if not removed:
        return "Không tìm thấy tài khoản đang tồn tại.", 404
    flash("Đã xoá tài khoản." + (" Người dùng bị cấm vĩnh viễn." if permanent else " Người dùng có thể đăng ký lại."))
    return redirect(url_for("admin_users"))

@app.get("/api/v1/auth/persistence")
def auth_persistence_status():
    from admin_operations import storage_backend
    configured = bool(database_url())
    serverless = bool(os.environ.get("VERCEL")) or os.environ.get("VERCEL_ENV") == "preview"
    backend = "unavailable"
    status = "NOT_CONFIGURED"
    if configured or not serverless:
        connection = None
        try:
            connection = db()
            connection.execute("SELECT id FROM users WHERE 1=0")
            backend = storage_backend(connection)
            status = "POSTGRES_VERIFIED" if backend == "postgres" else "LOCAL_SQLITE"
        except Exception:
            status = "HOLD_STORAGE_UNAVAILABLE"
        finally:
            if connection is not None:
                connection.close()
    return jsonify(ok=backend != "unavailable", persistent=backend == "postgres", configured=configured,
                   backend=backend, status=status,
                   account_retention="tombstone_with_re_registration_unless_permanent_ban"), (503 if backend == "unavailable" else 200)

@app.get("/data-deletion")
@app.get("/data_deletion")
@app.get("/xoa-du-lieu")
def data_deletion():
    # Public page used by external providers (e.g. Facebook) to explain how
    # a user can request deletion of HDVIA account data.
    return render_template(
        "data_deletion.html",
        contact_email=os.environ.get("HDVIA_ADMIN_EMAIL", "").strip() or "admin@hdvia.vn",
    )

@app.get("/admin/audit")
@app.get("/quan-tri/nhat-ky")
@role_required("ADMIN","SUPER_ADMIN")
def audit():
    c=db(); rows=c.execute("SELECT a.*,u.email FROM audit_logs a LEFT JOIN users u ON u.id=a.actor_id ORDER BY a.id DESC LIMIT 300").fetchall(); c.close(); return render_template("audit.html",rows=rows)

@app.get("/api/v1/ai-connect/status")
def ai_connect_status():
    return jsonify({"ok":True,"ai":ai_gateway.status(),"self_update":self_update_engine.health()})

@app.post("/api/v1/ai-connect/ask")
@ai_connect_guard
def ai_connect_ask():
    payload=request.get_json(silent=True) or {}
    if not isinstance(payload, dict):
        return jsonify({"ok": False, "error": "Yêu cầu phải là đối tượng JSON."}), 400
    question = payload.get("question")
    if not isinstance(question, str) or not question.strip() or len(question) > 2000:
        return jsonify({"ok": False, "error": "Câu hỏi phải có nội dung và tối đa 2.000 ký tự."}), 400
    question = question.strip()
    # External AI is an optional enrichment layer. It does not replace the local
    # Hành Trình AI routing or publish directly into the knowledge warehouse.
    if payload.get("external_ai_consent") is not True:
        return jsonify({"ok": False, "status": "HOLD_AI_DISCLOSURE_REQUIRED",
                        "error": "Cần đồng ý gửi câu hỏi đến nhà cung cấp AI đã được duyệt."}), 400
    return jsonify(ai_gateway.ask(question, consent=True,
                   system="Bạn là AI hỗ trợ HDVIA. Trả lời ngắn, có cấu trúc, chỉ nêu điều có căn cứ."))

@app.post("/api/v1/ai-connect/knowledge-gap")
@ai_connect_guard
def ai_connect_knowledge_gap():
    payload=request.get_json(silent=True) or {}
    if not isinstance(payload, dict):
        return jsonify({"ok": False, "error": "Yêu cầu phải là đối tượng JSON."}), 400
    question = payload.get("question")
    if not isinstance(question, str) or not question.strip() or len(question) > 2000:
        return jsonify({"ok": False, "error": "Câu hỏi phải có nội dung và tối đa 2.000 ký tự."}), 400
    question = question.strip()
    if payload.get("external_ai_consent") is not True:
        return jsonify({"ok": False, "status": "HOLD_AI_DISCLOSURE_REQUIRED",
                        "error": "Cần đồng ý gửi câu hỏi, địa điểm và lĩnh vực đến nhà cung cấp AI đã được duyệt."}), 400
    place, domain = payload.get("place", ""), payload.get("domain", "")
    if not isinstance(place, str) or not isinstance(domain, str):
        return jsonify({"ok": False, "error": "Địa điểm và lĩnh vực phải là văn bản."}), 400
    return jsonify(self_update_engine.discover(question, place=place, domain=domain, consent=True))

# SQLite initializes on demand. PostgreSQL requests verify the owner-provisioned contract.
_runtime_init_lock = threading.Lock()
_runtime_initialized = False

@app.before_request
def _ensure_runtime_ready():
    global _runtime_initialized
    # Request-local measurement contains only durations, never identity or query text.
    if request.endpoint in {'home', 'login', 'register', 'journey', 'conversation_api', 'health'}:
        request.environ['hdvia.performance'] = {'start': time.perf_counter(), 'db_connect_ms': 0.0, 'db_connect_count': 0}
    # Anonymous production homepage is a public template with no DB read.
    # Keep the existing persistence guard for unconfigured deployments and
    # all authenticated or data-changing requests.
    if (request.endpoint == 'home' and request.method in ('GET', 'HEAD')
            and not session.get('uid') and os.environ.get('VERCEL_ENV') == 'production'
            and database_url()):
        return
    # Flask static files are public, immutable-by-convention resources; they
    # do not depend on account tables or production migrations. Private
    # uploads use a separate authenticated route outside the static folder.
    if request.endpoint in {"static", "reviewed_map_view", "reviewed_map_bundle", "offline_reader", "offline_worker"}:
        return
    # Logging out must remain possible even when runtime initialization fails.
    if request.endpoint == "logout":
        return
    # Cron must authenticate before any database initialization or work.
    if request.endpoint == "vercel_automation_tick":
        return
    # A paused legacy refresh must not initialize or seed the database before
    # its handler applies the same execution gate.
    if request.endpoint == "weather_watch_refresh" and os.environ.get("HDVIA_AUTOMATION_STOP") != "0":
        return
    # Keep the persistence diagnostic reachable even when Vercel has not yet
    # been connected to PostgreSQL; it must report "unavailable", not initialize
    # an ephemeral database or fail before the diagnostic route can respond.
    if request.endpoint == "auth_persistence_status" and (database_url() or os.environ.get("VERCEL") or os.environ.get("VERCEL_ENV") == "preview"):
        return
    if database_url():
        # Check the actual database on requests even after a warm invocation.
        # The first connection is reused by the request's initial DB operation.
        g.runtime_db = db()
        if timing := request.environ.get("hdvia.performance"):
            timing["bootstrap_ms"] = (time.perf_counter() - timing["start"]) * 1000
        return
    if os.environ.get("VERCEL") or os.environ.get("VERCEL_ENV") == "preview":
        return jsonify(ok=False, persistent=False, backend="unavailable",
                       message="Kho dữ liệu bền vững chưa được cấu hình."), 503
    if _runtime_initialized:
        return
    with _runtime_init_lock:
        if not _runtime_initialized:
            try:
                init_db()
            except DatabaseConfigurationError:
                return jsonify({
                    "ok": False,
                    "persistent": False,
                    "backend": "unavailable",
                    "message": "Kho dữ liệu bền vững chưa được cấu hình."
                }), 503
            _runtime_initialized = True
            if timing := request.environ.get("hdvia.performance"):
                timing["bootstrap_ms"] = (time.perf_counter() - timing["start"]) * 1000

@app.teardown_request
def _close_unused_runtime_connection(_error):
    connection = g.pop("runtime_db", None)
    if connection is not None:
        connection.close()


@app.errorhandler(RuntimeDatabaseHold)
def _runtime_database_hold(error):
    app.logger.warning("HDVIA PostgreSQL readiness: %s", error.code)
    return jsonify(ok=False, code=error.code,
                   message="Kho dữ liệu chưa sẵn sàng. Vui lòng liên hệ quản trị."), 503


engine=JourneyIntelligenceEngine()
conversation_engine=ConversationIntelligenceEngine()
copilot_engine=CopilotEngine()
data_core_bridge=DataCoreBridge(db)
external_connect=ExternalConnectManager(DEFAULT_EXTERNAL_CONNECTORS)
external_world=build_external_world_from_env()
external_sync=SyncEngine(external_world)
external_ai=ExternalAIOrchestrator({p.name:p for p in [external_world.get("external_ai")] if p}, default_order=("external_ai",))
external_agent=AgentExecutor(external_world)
learning_pipeline=KnowledgeLearningPipeline()
ai_gateway=build_ai_gateway_from_env()
self_update_engine=SelfUpdateEngine(ai_gateway, learning_pipeline)
conversation_engine.set_external_enricher(self_update_engine.enrich)
agent_tools=ToolRegistry()
agent_tools.register("journey.summary", lambda journey=None: {"title": (journey or {}).get("title",""), "days": len((journey or {}).get("days",[])), "risk_count": len((journey or {}).get("risks",[]))})
agent_tools.register("weather.summary", lambda journey=None: {"risk_count": len([x for x in ((journey or {}).get("risks") or []) if x.get("level") in ("HIGH","MEDIUM")]), "risk_levels": [x.get("level") for x in ((journey or {}).get("risks") or [])]})
agent_engine=HDVIAAgent(agent_tools)
from championship import register_championship
def _championship_schema_identity():
    path = Path(DB).resolve()
    try:
        stat = path.stat()
        return ("sqlite", str(path), stat.st_dev, stat.st_ino)
    except FileNotFoundError:
        return ("sqlite", str(path), None, None)


register_championship(app, db, current_user, csrf_token, require_csrf,
                      schema_identity=_championship_schema_identity,
                      postgres_configured=lambda: bool(database_url()))
if __name__=="__main__": app.run(host=os.environ.get("HOST","0.0.0.0"),port=int(os.environ.get("PORT","8000")),debug=os.environ.get("FLASK_DEBUG","0")=="1")
