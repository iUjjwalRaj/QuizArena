"""HTTP JSON API routes, session/CSRF enforcement, and static SPA delivery."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
import secrets
import sqlite3
from typing import Any
from urllib.parse import urlparse
import uuid

from flask import Blueprint, Flask, current_app, jsonify, request, send_from_directory

from backend import game, matchmaking, rankings
from backend.config import (
    AVATAR_IDS,
    AVATARS,
    NICKNAME_MAX_LEN,
    NICKNAME_MIN_LEN,
    POLL_INTERVAL_MS,
    SESSION_COOKIE_NAME,
    SESSION_TTL_SECONDS,
    TOPICS,
)
from backend.db import get_db, run_in_write_tx
from backend.errors import ApiError

api_bp = Blueprint("api", __name__, url_prefix="/api")

STATE_CHANGING_METHODS = frozenset({"POST", "PATCH", "PUT", "DELETE"})


def _now_ms() -> int:
    clock = current_app.config["NOW_MS_FN"]
    return int(clock())


def _hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def _use_secure_cookie() -> bool:
    flag = os.environ.get("QUIZARENA_HTTPS", "").strip().lower()
    forwarded_proto = request.headers.get("X-Forwarded-Proto", "").strip().lower()
    return flag in ("1", "true", "yes") or bool(request.is_secure) or forwarded_proto == "https"


def _validate_nickname(raw: Any) -> str:
    if not isinstance(raw, str):
        raise ApiError("INVALID_NICKNAME", "Nickname must be text.", status_code=400)
    cleaned = " ".join(raw.strip().split())
    if any(ord(ch) < 32 for ch in raw):
        raise ApiError("INVALID_NICKNAME", "Nickname contains invalid characters.", status_code=400)
    if len(cleaned) < NICKNAME_MIN_LEN or len(cleaned) > NICKNAME_MAX_LEN:
        raise ApiError(
            "INVALID_NICKNAME",
            f"Nickname must be {NICKNAME_MIN_LEN} to {NICKNAME_MAX_LEN} characters.",
            status_code=400,
        )
    return cleaned


def _validate_avatar(raw: Any) -> str:
    if not isinstance(raw, str) or raw not in AVATAR_IDS:
        raise ApiError("INVALID_AVATAR", "Please choose one of the built-in avatars.", status_code=400)
    return raw


def _json_body() -> dict[str, Any]:
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise ApiError("INVALID_JSON", "Request body must be a JSON object.", status_code=400)
    return data


def _resolve_session_player(conn: sqlite3.Connection, now_ms: int) -> sqlite3.Row | None:
    raw_token = request.cookies.get(SESSION_COOKIE_NAME)
    if not raw_token:
        return None
    token_hash = _hash_token(raw_token)
    row = conn.execute(
        """
        SELECT p.*, s.expires_at_ms
        FROM sessions s
        JOIN players p ON p.id = s.player_id
        WHERE s.token_hash = ? AND s.expires_at_ms > ?
        """,
        (token_hash, now_ms),
    ).fetchone()
    if row is None:
        return None
    return row


def _require_player(conn: sqlite3.Connection, now_ms: int) -> sqlite3.Row:
    player = _resolve_session_player(conn, now_ms)
    if player is None:
        raise ApiError(
            "UNAUTHENTICATED",
            "Create a guest profile before playing.",
            status_code=401,
        )
    return player


def _serialize_player(player: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": player["id"],
        "nickname": player["nickname"],
        "avatar_id": player["avatar_id"],
        "created_at_ms": int(player["created_at_ms"]),
    }


def _summarize_topics(topics: list[dict[str, Any]]) -> dict[str, int]:
    return {
        "completed_matches": sum(int(t["completed_matches"]) for t in topics),
        "wins": sum(int(t["wins"]) for t in topics),
        "xp": sum(int(t["xp"]) for t in topics),
    }


@api_bp.before_request
def enforce_csrf_and_same_origin() -> None:
    """Reject cross-site or missing-header state-changing requests."""
    if request.method not in STATE_CHANGING_METHODS:
        return None

    if request.headers.get("X-QuizArena-Request") != "1":
        raise ApiError(
            "CSRF_REQUIRED",
            "Missing required same-origin request header.",
            status_code=403,
        )

    origin = request.headers.get("Origin")
    referer = request.headers.get("Referer")
    check_url = origin or referer
    if check_url:
        parsed = urlparse(check_url)
        if parsed.netloc and parsed.netloc.lower() != request.host.lower():
            raise ApiError(
                "ORIGIN_MISMATCH",
                "Cross-origin state-changing requests are forbidden.",
                status_code=403,
            )
    return None


@api_bp.after_request
def prevent_api_caching(response):
    response.headers["Cache-Control"] = "no-store"
    return response


@api_bp.get("/health")
def health():
    now_ms = _now_ms()
    bank = current_app.config["QUESTION_BANK"]
    conn = get_db()
    conn.execute("SELECT 1").fetchone()
    return jsonify(
        {
            "status": "ok",
            "storage": current_app.config.get("STORAGE_BACKEND", "sqlite"),
            "server_time_ms": now_ms,
            "poll_interval_ms": POLL_INTERVAL_MS,
            "topic_count": len(TOPICS),
            "question_count": bank.total_count,
        }
    )


@api_bp.get("/session")
def get_session():
    now_ms = _now_ms()
    conn = get_db()
    player = _resolve_session_player(conn, now_ms)

    if player is None:
        return jsonify(
            {
                "authenticated": False,
                "player": None,
                "avatars": list(AVATARS),
                "topics": rankings.get_player_category_stats(conn, None),
                "active": {
                    "active_match_id": None,
                    "active_match_mode": None,
                    "active_room_code": None,
                    "active_queue_topic": None,
                },
                "server_time_ms": now_ms,
                "poll_interval_ms": POLL_INTERVAL_MS,
            }
        )

    raw_token = request.cookies.get(SESSION_COOKIE_NAME)
    if raw_token:
        run_in_write_tx(
            conn,
            lambda tx: tx.execute(
                "UPDATE sessions SET last_seen_ms = ? WHERE token_hash = ?",
                (now_ms, _hash_token(raw_token)),
            ),
        )

    active = matchmaking.get_active_activity(conn, player["id"], now_ms)
    topics = rankings.get_player_category_stats(conn, player["id"])
    return jsonify(
        {
            "authenticated": True,
            "player": _serialize_player(player),
            "avatars": list(AVATARS),
            "topics": topics,
            "summary": _summarize_topics(topics),
            "active": active,
            "server_time_ms": now_ms,
            "poll_interval_ms": POLL_INTERVAL_MS,
        }
    )


@api_bp.post("/session/setup")
def setup_session():
    now_ms = _now_ms()
    conn = get_db()
    existing = _resolve_session_player(conn, now_ms)
    body = _json_body()
    nickname = _validate_nickname(body.get("nickname"))
    avatar_id = _validate_avatar(body.get("avatar_id"))

    if existing is not None:
        # If a valid cookie already exists, update that guest rather than orphaning it.
        def _update_guest(tx):
            tx.execute(
                """
                UPDATE players
                SET nickname = ?, avatar_id = ?, updated_at_ms = ?
                WHERE id = ?
                """,
                (nickname, avatar_id, now_ms, existing["id"]),
            )
            return tx.execute(
                "SELECT * FROM players WHERE id = ?", (existing["id"],)
            ).fetchone()

        player = run_in_write_tx(conn, _update_guest)
        return jsonify(
            {
                "authenticated": True,
                "player": _serialize_player(player),
                "topics": rankings.get_player_category_stats(conn, player["id"]),
                "server_time_ms": now_ms,
            }
        )

    player_id = str(uuid.uuid4())
    raw_token = secrets.token_urlsafe(32)
    token_hash = _hash_token(raw_token)
    expires_at_ms = now_ms + (SESSION_TTL_SECONDS * 1000)

    def _insert_guest(tx):
        tx.execute(
            """
            INSERT INTO players (id, nickname, avatar_id, created_at_ms, updated_at_ms)
            VALUES (?, ?, ?, ?, ?)
            """,
            (player_id, nickname, avatar_id, now_ms, now_ms),
        )
        tx.execute(
            """
            INSERT INTO sessions (token_hash, player_id, created_at_ms, expires_at_ms, last_seen_ms)
            VALUES (?, ?, ?, ?, ?)
            """,
            (token_hash, player_id, now_ms, expires_at_ms, now_ms),
        )
        return tx.execute(
            "SELECT * FROM players WHERE id = ?", (player_id,)
        ).fetchone()

    player = run_in_write_tx(conn, _insert_guest)

    resp = jsonify(
        {
            "authenticated": True,
            "player": _serialize_player(player),
            "topics": rankings.get_player_category_stats(conn, player_id),
            "server_time_ms": now_ms,
        }
    )
    resp.status_code = 201
    resp.set_cookie(
        SESSION_COOKIE_NAME,
        raw_token,
        max_age=SESSION_TTL_SECONDS,
        httponly=True,
        samesite="Lax",
        secure=_use_secure_cookie(),
        path="/",
    )
    return resp


@api_bp.patch("/session/profile")
def update_profile():
    now_ms = _now_ms()
    conn = get_db()
    player = _require_player(conn, now_ms)
    body = _json_body()

    nickname = (
        _validate_nickname(body["nickname"])
        if "nickname" in body
        else player["nickname"]
    )
    avatar_id = (
        _validate_avatar(body["avatar_id"])
        if "avatar_id" in body
        else player["avatar_id"]
    )

    def _patch_profile(tx):
        tx.execute(
            """
            UPDATE players
            SET nickname = ?, avatar_id = ?, updated_at_ms = ?
            WHERE id = ?
            """,
            (nickname, avatar_id, now_ms, player["id"]),
        )
        return tx.execute(
            "SELECT * FROM players WHERE id = ?", (player["id"],)
        ).fetchone()

    updated = run_in_write_tx(conn, _patch_profile)

    return jsonify(
        {
            "player": _serialize_player(updated),
            "topics": rankings.get_player_category_stats(conn, player["id"]),
            "server_time_ms": now_ms,
        }
    )


@api_bp.get("/topics")
def list_topics():
    now_ms = _now_ms()
    conn = get_db()
    player = _resolve_session_player(conn, now_ms)
    pid = player["id"] if player else None
    return jsonify(
        {
            "topics": rankings.get_player_category_stats(conn, pid),
            "server_time_ms": now_ms,
        }
    )


@api_bp.get("/rankings/<topic_id>")
def topic_rankings(topic_id: str):
    now_ms = _now_ms()
    conn = get_db()
    player = _resolve_session_player(conn, now_ms)
    pid = player["id"] if player else None
    payload = rankings.get_topic_leaderboard(conn, topic_id, current_player_id=pid)
    payload["server_time_ms"] = now_ms
    return jsonify(payload)


@api_bp.post("/queue/join")
def queue_join():
    now_ms = _now_ms()
    conn = get_db()
    player = _require_player(conn, now_ms)
    body = _json_body()
    topic_id = body.get("topic_id")
    if not isinstance(topic_id, str):
        raise ApiError("INVALID_TOPIC", "topic_id is required.", status_code=400)
    bank = current_app.config["QUESTION_BANK"]
    return jsonify(matchmaking.join_queue(conn, player["id"], topic_id, bank, now_ms))


@api_bp.get("/queue/status")
def queue_status():
    now_ms = _now_ms()
    conn = get_db()
    player = _require_player(conn, now_ms)
    bank = current_app.config["QUESTION_BANK"]
    return jsonify(matchmaking.poll_queue_status(conn, player["id"], bank, now_ms))


@api_bp.post("/queue/cancel")
def queue_cancel():
    now_ms = _now_ms()
    conn = get_db()
    player = _require_player(conn, now_ms)
    bank = current_app.config["QUESTION_BANK"]
    return jsonify(matchmaking.cancel_queue(conn, player["id"], bank, now_ms))


@api_bp.post("/rooms")
def room_create():
    now_ms = _now_ms()
    conn = get_db()
    player = _require_player(conn, now_ms)
    body = _json_body()
    topic_id = body.get("topic_id")
    if not isinstance(topic_id, str):
        raise ApiError("INVALID_TOPIC", "topic_id is required.", status_code=400)
    room = matchmaking.create_room(conn, player["id"], topic_id, now_ms)
    return jsonify(room), 201


@api_bp.post("/rooms/<code>/join")
def room_join(code: str):
    now_ms = _now_ms()
    conn = get_db()
    player = _require_player(conn, now_ms)
    room = matchmaking.join_room(conn, player["id"], code, now_ms)
    return jsonify(room)


@api_bp.get("/rooms/<code>")
def room_status(code: str):
    now_ms = _now_ms()
    conn = get_db()
    player = _require_player(conn, now_ms)
    return jsonify(matchmaking.get_room_state(conn, player["id"], code, now_ms))


@api_bp.post("/rooms/<code>/ready")
def room_ready(code: str):
    now_ms = _now_ms()
    conn = get_db()
    player = _require_player(conn, now_ms)
    body = _json_body()
    ready = body.get("ready")
    bank = current_app.config["QUESTION_BANK"]
    return jsonify(matchmaking.set_room_ready(conn, player["id"], code, ready, bank, now_ms))


@api_bp.post("/rooms/<code>/leave")
def room_leave(code: str):
    now_ms = _now_ms()
    conn = get_db()
    player = _require_player(conn, now_ms)
    return jsonify(matchmaking.leave_room(conn, player["id"], code, now_ms))


@api_bp.post("/practice")
def practice_start():
    now_ms = _now_ms()
    conn = get_db()
    player = _require_player(conn, now_ms)
    body = _json_body()
    topic_id = body.get("topic_id")
    if not isinstance(topic_id, str):
        raise ApiError("INVALID_TOPIC", "topic_id is required.", status_code=400)
    bank = current_app.config["QUESTION_BANK"]
    payload = matchmaking.start_practice_match(conn, player["id"], topic_id, bank, now_ms)
    return jsonify(payload), 201


@api_bp.get("/matches/<match_id>")
def match_state(match_id: str):
    now_ms = _now_ms()
    conn = get_db()
    player = _require_player(conn, now_ms)
    bank = current_app.config["QUESTION_BANK"]
    return jsonify(game.poll_match_state(conn, match_id, player["id"], bank, now_ms))


@api_bp.post("/matches/<match_id>/answer")
def match_answer(match_id: str):
    now_ms = _now_ms()
    conn = get_db()
    player = _require_player(conn, now_ms)
    body = _json_body()
    round_number = body.get("round_number")
    selected_option = body.get("selected_option")
    request_id = body.get("request_id")
    if request_id is not None and not isinstance(request_id, str):
        raise ApiError("INVALID_REQUEST_ID", "request_id must be a string.", status_code=400)
    bank = current_app.config["QUESTION_BANK"]
    return jsonify(
        game.submit_answer(
            conn,
            match_id,
            player["id"],
            round_number,
            selected_option,
            request_id,
            bank,
            now_ms,
        )
    )


@api_bp.post("/matches/<match_id>/leave")
def match_leave(match_id: str):
    now_ms = _now_ms()
    conn = get_db()
    player = _require_player(conn, now_ms)
    bank = current_app.config["QUESTION_BANK"]
    return jsonify(game.leave_match(conn, match_id, player["id"], bank, now_ms))


@api_bp.get("/matches/<match_id>/results")
def match_results(match_id: str):
    now_ms = _now_ms()
    conn = get_db()
    player = _require_player(conn, now_ms)
    bank = current_app.config["QUESTION_BANK"]
    return jsonify(game.get_match_results(conn, match_id, player["id"], bank, now_ms))


@api_bp.get("/matches/<match_id>/rematch")
def match_rematch_status(match_id: str):
    now_ms = _now_ms()
    conn = get_db()
    player = _require_player(conn, now_ms)
    return jsonify(matchmaking.get_rematch_state(conn, match_id, player["id"], now_ms))


@api_bp.post("/matches/<match_id>/rematch")
def match_rematch_action(match_id: str):
    now_ms = _now_ms()
    conn = get_db()
    player = _require_player(conn, now_ms)
    body = _json_body()
    action = body.get("action")
    if not isinstance(action, str):
        raise ApiError("INVALID_ACTION", "action is required.", status_code=400)
    bank = current_app.config["QUESTION_BANK"]
    return jsonify(
        matchmaking.handle_rematch_action(
            conn, match_id, player["id"], action, bank, now_ms
        )
    )


def _register_common_error_and_security_handlers(app: Flask) -> None:
    @app.errorhandler(ApiError)
    def handle_api_error(err: ApiError):
        return jsonify(err.to_dict()), err.status_code

    @app.errorhandler(405)
    def handle_method_not_allowed(err):
        return (
            jsonify(
                {
                    "error": {
                        "code": "METHOD_NOT_ALLOWED",
                        "message": "Method not allowed.",
                        "details": {},
                    }
                }
            ),
            405,
        )

    @app.after_request
    def add_security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        if request.path == "/api" or request.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response


def register_api_errors(app: Flask) -> None:
    """Attach JSON-only API error handlers and security headers (Workers mode)."""
    _register_common_error_and_security_handlers(app)

    @app.errorhandler(404)
    def handle_api_not_found(err):
        return (
            jsonify(
                {
                    "error": {
                        "code": "NOT_FOUND",
                        "message": "API endpoint not found.",
                        "details": {},
                    }
                }
            ),
            404,
        )


def register_frontend_and_errors(app: Flask, frontend_dir: Path) -> None:
    """Attach error handlers, security headers, and static SPA routes."""
    _register_common_error_and_security_handlers(app)

    @app.errorhandler(404)
    def handle_not_found(err):
        if request.path.startswith("/api/"):
            return (
                jsonify(
                    {
                        "error": {
                            "code": "NOT_FOUND",
                            "message": "API endpoint not found.",
                            "details": {},
                        }
                    }
                ),
                404,
            )
        return send_from_directory(frontend_dir, "index.html")

    @app.get("/")
    def index():
        return send_from_directory(frontend_dir, "index.html")

    @app.get("/<path:asset_path>")
    def frontend_asset_or_spa(asset_path: str):
        if asset_path.startswith("api/"):
            raise ApiError("NOT_FOUND", "API endpoint not found.", status_code=404)
        candidate = (frontend_dir / asset_path).resolve()
        try:
            candidate.relative_to(frontend_dir.resolve())
        except ValueError:
            return send_from_directory(frontend_dir, "index.html")

        if candidate.is_file():
            return send_from_directory(frontend_dir, asset_path)
        return send_from_directory(frontend_dir, "index.html")
