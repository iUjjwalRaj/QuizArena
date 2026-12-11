"""Tests for DurableObjectSQLiteConnection, transactionSync, and DO reconstruction recovery."""

from __future__ import annotations

import sqlite3
from typing import Any

import pytest

from backend.app import create_app
from backend.config import (
    COUNTDOWN_MS,
    MATCH_RECONNECT_GRACE_MS,
    QUESTIONS_PER_MATCH,
    REVEAL_DURATION_MS,
    SESSION_COOKIE_NAME,
)
from backend.db import SCHEMA_PATH, SCHEMA_VERSION
from backend.do_sqlite import DurableObjectSQLiteConnection
from tests.conftest import ApiClient, FakeClock


class _FakeRawCursor:
    def __init__(self, rows: list[list[Any]]) -> None:
        self._rows = rows

    def toArray(self) -> list[list[Any]]:
        return self._rows


class _FakeSqlStatement:
    def __init__(self, columns: list[str], rows: list[list[Any]], rows_written: int) -> None:
        self.columnNames = columns
        self._rows = rows
        self.rowsWritten = rows_written

    def raw(self) -> _FakeRawCursor:
        return _FakeRawCursor(self._rows)


class FakeDoSqlApi:
    """In-memory stand-in for Cloudflare Durable Object ctx.storage.sql."""

    def __init__(self, underlying: sqlite3.Connection) -> None:
        self._db = underlying
        self._in_sync_tx = False

    def exec(self, query: str, *params: Any) -> _FakeSqlStatement:
        stripped = query.strip().upper()
        for forbidden in ("BEGIN", "COMMIT", "ROLLBACK", "SAVEPOINT", "RELEASE", "PRAGMA JOURNAL_MODE"):
            if stripped == forbidden or stripped.startswith(forbidden + " ") or stripped.startswith(forbidden + ";"):
                raise AssertionError(f"Forbidden raw transaction SQL executed on DO: {query!r}")

        cur = self._db.execute(query, params)
        if cur.description:
            columns = [d[0] for d in cur.description]
            rows = [list(r) for r in cur.fetchall()]
            rows_written = 0
        else:
            columns = []
            rows = []
            rows_written = cur.rowcount if cur.rowcount is not None and cur.rowcount >= 0 else 0
        return _FakeSqlStatement(columns=columns, rows=rows, rows_written=rows_written)


class FakeDoStorage:
    """In-memory stand-in for Cloudflare Durable Object ctx.storage."""

    def __init__(self, sqlite_conn: sqlite3.Connection) -> None:
        self._db = sqlite_conn
        self.sql = FakeDoSqlApi(sqlite_conn)

    def transactionSync(self, callback):
        assert not self.sql._in_sync_tx, "Nested transactionSync must not be invoked"
        self.sql._in_sync_tx = True
        self._db.execute("BEGIN IMMEDIATE;")
        try:
            result = callback()
        except BaseException:
            if self._db.in_transaction:
                self._db.execute("ROLLBACK;")
            raise
        else:
            if self._db.in_transaction:
                self._db.execute("COMMIT;")
            return result
        finally:
            self.sql._in_sync_tx = False


def _new_raw_sqlite() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:", isolation_level=None, check_same_thread=False)
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def _make_do_app(storage: FakeDoStorage, clock: FakeClock):
    conn = DurableObjectSQLiteConnection(storage)
    conn.ensure_schema(SCHEMA_PATH.read_text(encoding="utf-8"), clock())
    return create_app(
        now_ms_fn=clock,
        cleanup_on_start=False,
        db_conn_provider=lambda: conn,
        serve_frontend=False,
    )


def test_do_sqlite_rejects_raw_tx_and_rolls_back_on_exception():
    raw_db = _new_raw_sqlite()
    storage = FakeDoStorage(raw_db)
    clock = FakeClock()
    conn = DurableObjectSQLiteConnection(storage)
    conn.ensure_schema(SCHEMA_PATH.read_text(encoding="utf-8"), clock())

    ver = conn.execute("SELECT version FROM schema_migrations").fetchone()
    assert ver is not None
    assert int(ver["version"]) == SCHEMA_VERSION

    with pytest.raises(RuntimeError, match="Raw transaction-control SQL"):
        conn.execute("BEGIN IMMEDIATE;")
    with pytest.raises(RuntimeError, match="Raw transaction-control SQL"):
        conn.execute("COMMIT;")
    with pytest.raises(RuntimeError, match="Raw transaction-control SQL"):
        conn.execute("ROLLBACK;")

    def _failing_tx(tx: DurableObjectSQLiteConnection):
        tx.execute(
            "INSERT INTO players (id, nickname, avatar_id, created_at_ms, updated_at_ms) VALUES (?, ?, ?, ?, ?)",
            ("p-rollback", "RollbackUser", "compass", 1, 1),
        )
        # Verify None binding works directly inside transactionSync.
        tx.execute(
            "INSERT INTO matches (id, topic_id, mode, room_code, status, end_reason, winner_player_id, current_round, phase_started_at_ms, phase_deadline_ms, state_version, xp_awarded, created_at_ms, finished_at_ms) "
            "VALUES (?, 'india', 'practice', NULL, 'countdown', NULL, NULL, 1, 1, 2, 1, 0, 1, NULL)",
            ("m-rollback",),
        )
        raise ValueError("simulated mid-transaction failure")

    with pytest.raises(ValueError, match="simulated mid-transaction failure"):
        conn.run_in_write_tx(_failing_tx)

    assert conn.execute("SELECT id FROM players WHERE id = 'p-rollback'").fetchone() is None
    assert conn.execute("SELECT id FROM matches WHERE id = 'm-rollback'").fetchone() is None


def test_do_reconstruction_recovers_active_match_and_preserves_progress():
    raw_db = _new_raw_sqlite()
    storage = FakeDoStorage(raw_db)
    clock = FakeClock()

    app_v1 = _make_do_app(storage, clock)
    p1 = ApiClient(app_v1.test_client())
    p2 = ApiClient(app_v1.test_client())

    p1.post("/api/session/setup", {"nickname": "DO_Alpha", "avatar_id": "compass"})
    p2.post("/api/session/setup", {"nickname": "DO_Beta", "avatar_id": "owl"})

    room = p1.post("/api/rooms", {"topic_id": "computer-science"}).get_json()
    code = room["code"]
    assert p2.post(f"/api/rooms/{code}/join", {}).status_code == 200
    assert p1.post(f"/api/rooms/{code}/ready", {"ready": True}).status_code == 200
    ready_res = p2.post(f"/api/rooms/{code}/ready", {"ready": True}).get_json()
    match_id = ready_res["match_id"]
    assert match_id

    # Advance past countdown into round 1 and answer round 1 for both players.
    clock.advance(COUNTDOWN_MS)
    bank = app_v1.config["QUESTION_BANK"]
    r1_state = p1.get(f"/api/matches/{match_id}").get_json()
    q1 = bank.get(r1_state["round"]["question"]["id"])
    opts1 = r1_state["round"]["question"]["options"]
    c1 = opts1.index(q1["options"][q1["correct_index"]])

    clock.advance(1000)
    assert p1.post(f"/api/matches/{match_id}/answer", {"round_number": 1, "selected_option": c1}).status_code == 200
    assert p2.post(f"/api/matches/{match_id}/answer", {"round_number": 1, "selected_option": (c1 + 1) % 4}).status_code == 200

    # Advance into round 2 and lock P1's answer BEFORE Durable Object reconstruction.
    clock.advance(REVEAL_DURATION_MS)
    r2_pre = p1.get(f"/api/matches/{match_id}").get_json()
    assert r2_pre["current_round"] == 2
    p1.post(f"/api/matches/{match_id}/answer", {"round_number": 2, "selected_option": 0, "request_id": "r2-retry"})

    p1_cookie = p1.raw.get_cookie(SESSION_COOKIE_NAME).value
    p2_cookie = p2.raw.get_cookie(SESSION_COOKIE_NAME).value
    saved_p1_score = p1.get(f"/api/matches/{match_id}").get_json()["me"]["score"]
    assert saved_p1_score > 0

    # Simulate Worker/DO reconstruction (fresh DurableObjectSQLiteConnection + create_app over SAME storage).
    app_v2 = _make_do_app(storage, clock)
    p1_rebuilt = ApiClient(app_v2.test_client())
    p2_rebuilt = ApiClient(app_v2.test_client())
    p1_rebuilt.raw.set_cookie(SESSION_COOKIE_NAME, p1_cookie)
    p2_rebuilt.raw.set_cookie(SESSION_COOKIE_NAME, p2_cookie)

    # Match MUST still be active at round 2 with P1's locked answer & score intact!
    rec_p1 = p1_rebuilt.get(f"/api/matches/{match_id}").get_json()
    assert rec_p1["status"] == "question_active"
    assert rec_p1["current_round"] == 2
    assert rec_p1["round"]["my_answer_locked"] is True
    assert rec_p1["round"]["my_selected_option"] == 0
    assert rec_p1["me"]["score"] == saved_p1_score

    # Duplicate retry after DO reconstruction remains idempotent!
    dup = p1_rebuilt.post(
        f"/api/matches/{match_id}/answer",
        {"round_number": 2, "selected_option": 0, "request_id": "r2-retry"},
    ).get_json()
    assert dup["answer_acceptance"]["duplicate"] is True

    # P2 finishes round 2 and both finish rounds 3..7.
    assert p2_rebuilt.post(f"/api/matches/{match_id}/answer", {"round_number": 2, "selected_option": 1}).status_code == 200
    clock.advance(REVEAL_DURATION_MS)
    for rn in range(3, QUESTIONS_PER_MATCH + 1):
        st = p1_rebuilt.get(f"/api/matches/{match_id}").get_json()
        q = bank.get(st["round"]["question"]["id"])
        opts = st["round"]["question"]["options"]
        c_idx = opts.index(q["options"][q["correct_index"]])
        p1_rebuilt.post(f"/api/matches/{match_id}/answer", {"round_number": rn, "selected_option": c_idx})
        p2_rebuilt.post(f"/api/matches/{match_id}/answer", {"round_number": rn, "selected_option": (c_idx + 1) % 4})
        clock.advance(REVEAL_DURATION_MS)

    res1 = p1_rebuilt.get(f"/api/matches/{match_id}/results").get_json()
    res2 = p2_rebuilt.get(f"/api/matches/{match_id}/results").get_json()
    assert res1["status"] == "finished"
    assert res1["end_reason"] == "completed"
    assert res1["me"]["xp_earned"] == 30
    assert res2["me"]["xp_earned"] == 10

    lb = p1_rebuilt.get("/api/rankings/computer-science").get_json()
    assert len(lb["entries"]) == 2
    assert lb["entries"][0]["nickname"] == "DO_Alpha"
    assert lb["entries"][0]["xp"] == 30


def test_do_overdue_match_expires_normally_after_reconstruction_and_api_errors():
    raw_db = _new_raw_sqlite()
    storage = FakeDoStorage(raw_db)
    clock = FakeClock()

    app_v1 = _make_do_app(storage, clock)
    # In serve_frontend=False mode, unknown /api/* and non-API paths return JSON 404 from Flask.
    anon = app_v1.test_client()
    r404 = anon.get("/api/does-not-exist")
    assert r404.status_code == 404
    assert r404.get_json()["error"]["code"] == "NOT_FOUND"
    assert r404.headers.get("Cache-Control") == "no-store"

    # X-Forwarded-Proto: https sets Secure flag on session cookie.
    setup_res = anon.post(
        "/api/session/setup",
        json={"nickname": "HttpsGuest", "avatar_id": "lotus"},
        headers={"X-QuizArena-Request": "1", "X-Forwarded-Proto": "https"},
    )
    assert setup_res.status_code == 201
    set_cookie = setup_res.headers.get("Set-Cookie", "")
    assert "Secure" in set_cookie
    assert "HttpOnly" in set_cookie
    assert "SameSite=Lax" in set_cookie

    # Genuinely overdue match expires via grace rules after DO reconstruction.
    p1 = ApiClient(app_v1.test_client())
    p2 = ApiClient(app_v1.test_client())
    p1.post("/api/session/setup", {"nickname": "GraceA", "avatar_id": "compass"})
    p2.post("/api/session/setup", {"nickname": "GraceB", "avatar_id": "owl"})
    p1.post("/api/queue/join", {"topic_id": "india"})
    mid = p2.post("/api/queue/join", {"topic_id": "india"}).get_json()["match_id"]
    p2_cookie = p2.raw.get_cookie(SESSION_COOKIE_NAME).value

    clock.advance(COUNTDOWN_MS + MATCH_RECONNECT_GRACE_MS + 1000)
    app_v2 = _make_do_app(storage, clock)
    p2_rebuilt = ApiClient(app_v2.test_client())
    p2_rebuilt.raw.set_cookie(SESSION_COOKIE_NAME, p2_cookie)
    res = p2_rebuilt.get(f"/api/matches/{mid}/results").get_json()
    assert res["status"] == "canceled"
    assert res["end_reason"] == "both_absent"
    assert res["me"]["xp_earned"] == 0


def test_do_additive_migration_v1_to_v2_preserves_existing_data():
    raw_db = _new_raw_sqlite()
    storage = FakeDoStorage(raw_db)
    clock = FakeClock()

    # Initialize legacy v1 schema WITHOUT player_question_history
    full_schema = SCHEMA_PATH.read_text(encoding="utf-8")
    v1_schema = full_schema.split("CREATE TABLE IF NOT EXISTS player_question_history")[0] + (
        "\nCREATE TABLE IF NOT EXISTS schema_migrations (version INTEGER PRIMARY KEY, applied_at_ms INTEGER NOT NULL);"
    )
    conn = DurableObjectSQLiteConnection(storage)
    conn.ensure_schema(v1_schema, clock())
    conn.execute("UPDATE schema_migrations SET version = 1 WHERE version = ?", (SCHEMA_VERSION,))
    assert conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='player_question_history'"
    ).fetchone() is None

    # Seed existing v1 player, category_stats, and active match referencing cs-01..cs-07
    conn.execute(
        "INSERT INTO players (id, nickname, avatar_id, created_at_ms, updated_at_ms) VALUES ('p-v1', 'LegacyUser', 'crest', 100, 100)"
    )
    conn.execute(
        "INSERT INTO category_stats (player_id, topic_id, xp, wins, losses, draws, completed_matches, first_completed_at_ms, updated_at_ms) VALUES ('p-v1', 'computer-science', 140, 4, 2, 0, 6, 100, 100)"
    )
    conn.execute(
        "INSERT INTO matches (id, topic_id, mode, room_code, status, end_reason, winner_player_id, current_round, phase_started_at_ms, phase_deadline_ms, state_version, xp_awarded, created_at_ms, finished_at_ms) "
        "VALUES ('m-v1', 'computer-science', 'practice', NULL, 'question_active', NULL, NULL, 1, 100, 15100, 1, 0, 100, NULL)"
    )
    conn.execute(
        "INSERT INTO match_participants (match_id, player_id, slot, nickname_snapshot, avatar_snapshot, score, connected, left_at_ms, last_seen_ms, xp_earned, result) "
        "VALUES ('m-v1', 'p-v1', 1, 'LegacyUser', 'crest', 0, 1, NULL, 100, 0, NULL)"
    )
    conn.execute(
        "INSERT INTO match_rounds (match_id, round_number, question_id, options_order_json) VALUES ('m-v1', 1, 'cs-01', '[0,1,2,3]')"
    )

    # Upgrade to v2 schema over the same storage -> zero data loss, additive table created!
    app_v2 = _make_do_app(storage, clock)
    assert conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='player_question_history'"
    ).fetchone() is not None
    assert conn.execute("SELECT xp FROM category_stats WHERE player_id='p-v1'").fetchone()["xp"] == 140
    assert conn.execute("SELECT question_id FROM match_rounds WHERE match_id='m-v1'").fetchone()["question_id"] == "cs-01"

    # Subsequent new matches record into player_question_history cleanly
    c_new = ApiClient(app_v2.test_client())
    new_pid = c_new.post("/api/session/setup", {"nickname": "PostV2", "avatar_id": "owl"}).get_json()["player"]["id"]
    assert c_new.post("/api/practice", {"topic_id": "japan"}).status_code == 201
    hist_cnt = conn.execute(
        "SELECT COUNT(*) FROM player_question_history WHERE player_id = ? AND topic_id = 'japan'",
        (new_pid,),
    ).fetchone()[0]
    assert hist_cnt == QUESTIONS_PER_MATCH
