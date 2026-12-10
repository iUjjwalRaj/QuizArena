"""Random matchmaking pool, friend rooms, solo practice, and waiting-state sweeps."""

from __future__ import annotations

import secrets
import sqlite3
from typing import Any
import uuid

from backend.config import (
    QUEUE_HEARTBEAT_TTL_MS,
    REMATCH_TTL_MS,
    ROOM_CODE_ALPHABET,
    ROOM_CODE_LENGTH,
    ROOM_TTL_MS,
    TOPICS_BY_ID,
)
from backend.db import run_in_write_tx
from backend.errors import ApiError
from backend.game import advance_match, create_match, serialize_match_state
from backend.questions import QuestionBank


def sweep_waiting_state(conn: sqlite3.Connection, now_ms: int) -> None:
    """Remove expired queue tickets and mark expired waiting rooms."""
    conn.execute(
        "DELETE FROM queue_tickets WHERE expires_at_ms <= ?",
        (now_ms,),
    )
    conn.execute(
        """
        UPDATE rooms
        SET status = 'expired', updated_at_ms = ?
        WHERE status = 'waiting' AND expires_at_ms <= ?
        """,
        (now_ms, now_ms),
    )


def _find_active_match_row(
    conn: sqlite3.Connection, player_id: str, now_ms: int
) -> sqlite3.Row | None:
    """Return the player's active match row after advancing elapsed phases."""
    candidates = conn.execute(
        """
        SELECT m.id
        FROM matches m
        JOIN match_participants mp ON mp.match_id = m.id
        WHERE mp.player_id = ?
          AND mp.left_at_ms IS NULL
          AND m.status IN ('countdown', 'question_active', 'reveal')
        ORDER BY m.created_at_ms DESC
        """,
        (player_id,),
    ).fetchall()

    for row in candidates:
        updated = advance_match(conn, row["id"], now_ms)
        if updated["status"] in ("countdown", "question_active", "reveal"):
            return updated
    return None


def ensure_no_active_match(
    conn: sqlite3.Connection, player_id: str, now_ms: int
) -> None:
    """Reject starting a new queue/room/practice if the player has an active match."""
    active = _find_active_match_row(conn, player_id, now_ms)
    if active is not None:
        raise ApiError(
            "ACTIVE_MATCH_EXISTS",
            "Finish or leave your current match before starting another.",
            status_code=409,
            details={"active_match_id": active["id"]},
        )


def release_waiting_activities(
    conn: sqlite3.Connection, player_id: str, now_ms: int
) -> None:
    """Atomically release any waiting queue ticket or waiting room held by player."""
    conn.execute("DELETE FROM queue_tickets WHERE player_id = ?", (player_id,))

    # If guest in a waiting room, vacate slot and reset host readiness.
    conn.execute(
        """
        UPDATE rooms
        SET guest_player_id = NULL,
            guest_ready = 0,
            host_ready = 0,
            updated_at_ms = ?
        WHERE status = 'waiting' AND guest_player_id = ?
        """,
        (now_ms, player_id),
    )

    # If host of a waiting room, cancel the waiting room.
    conn.execute(
        """
        UPDATE rooms
        SET status = 'canceled', updated_at_ms = ?
        WHERE status = 'waiting' AND host_player_id = ?
        """,
        (now_ms, player_id),
    )


def get_active_activity(
    conn: sqlite3.Connection, player_id: str, now_ms: int
) -> dict[str, Any]:
    """Advance/sweep state and return the player's current active match, room, or queue."""
    def _tx(tx):
        sweep_waiting_state(tx, now_ms)
        active_match = _find_active_match_row(tx, player_id, now_ms)
        if active_match is not None:
            return {
                "active_match_id": active_match["id"],
                "active_match_mode": active_match["mode"],
                "active_room_code": None,
                "active_queue_topic": None,
            }

        room = tx.execute(
            """
            SELECT code
            FROM rooms
            WHERE status = 'waiting'
              AND (host_player_id = ? OR guest_player_id = ?)
            ORDER BY created_at_ms DESC
            LIMIT 1
            """,
            (player_id, player_id),
        ).fetchone()
        if room is not None:
            return {
                "active_match_id": None,
                "active_match_mode": None,
                "active_room_code": room["code"],
                "active_queue_topic": None,
            }

        ticket = tx.execute(
            """
            SELECT topic_id
            FROM queue_tickets
            WHERE player_id = ? AND expires_at_ms > ?
            """,
            (player_id, now_ms),
        ).fetchone()
        return {
            "active_match_id": None,
            "active_match_mode": None,
            "active_room_code": None,
            "active_queue_topic": ticket["topic_id"] if ticket else None,
        }

    return run_in_write_tx(conn, _tx)


def _load_player(conn: sqlite3.Connection, player_id: str) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM players WHERE id = ?", (player_id,)).fetchone()
    if row is None:
        raise ApiError("UNAUTHENTICATED", "Guest profile setup is required.", status_code=401)
    return row


def _try_pair_in_topic(
    conn: sqlite3.Connection,
    player: sqlite3.Row,
    topic_id: str,
    question_bank: QuestionBank,
    now_ms: int,
) -> str | None:
    """Attempt to pair `player` with the oldest eligible waiting ticket in `topic_id`."""
    candidates = conn.execute(
        """
        SELECT id, player_id
        FROM queue_tickets
        WHERE topic_id = ?
          AND player_id != ?
          AND expires_at_ms > ?
        ORDER BY created_at_ms ASC, id ASC
        """,
        (topic_id, player["id"], now_ms),
    ).fetchall()

    for ticket in candidates:
        other_id = ticket["player_id"]
        other_active = _find_active_match_row(conn, other_id, now_ms)
        if other_active is not None:
            conn.execute("DELETE FROM queue_tickets WHERE id = ?", (ticket["id"],))
            continue

        other_player = conn.execute(
            "SELECT * FROM players WHERE id = ?", (other_id,)
        ).fetchone()
        if other_player is None:
            conn.execute("DELETE FROM queue_tickets WHERE id = ?", (ticket["id"],))
            continue

        # Claim both players atomically inside BEGIN IMMEDIATE.
        conn.execute(
            "DELETE FROM queue_tickets WHERE player_id IN (?, ?)",
            (player["id"], other_id),
        )
        return create_match(
            conn,
            topic_id=topic_id,
            mode="random",
            players=[other_player, player],
            question_bank=question_bank,
            now_ms=now_ms,
        )

    return None


def join_queue(
    conn: sqlite3.Connection,
    player_id: str,
    topic_id: str,
    question_bank: QuestionBank,
    now_ms: int,
) -> dict[str, Any]:
    """Join the random matchmaking pool for `topic_id`, pairing immediately if possible."""
    if topic_id not in TOPICS_BY_ID:
        raise ApiError("INVALID_TOPIC", "Unknown topic.", status_code=400)

    def _tx(tx):
        player = _load_player(tx, player_id)
        sweep_waiting_state(tx, now_ms)
        ensure_no_active_match(tx, player_id, now_ms)
        release_waiting_activities(tx, player_id, now_ms)

        match_id = _try_pair_in_topic(tx, player, topic_id, question_bank, now_ms)
        if match_id is not None:
            return {
                "status": "matched",
                "topic_id": topic_id,
                "match_id": match_id,
                "match": serialize_match_state(
                    tx, match_id, player_id, question_bank, now_ms
                ),
                "server_time_ms": now_ms,
            }

        ticket_id = str(uuid.uuid4())
        expires_at_ms = now_ms + QUEUE_HEARTBEAT_TTL_MS
        tx.execute(
            """
            INSERT INTO queue_tickets (
                id, player_id, topic_id, created_at_ms, last_heartbeat_ms, expires_at_ms
            )
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (ticket_id, player_id, topic_id, now_ms, now_ms, expires_at_ms),
        )
        return {
            "status": "searching",
            "topic_id": topic_id,
            "ticket_id": ticket_id,
            "expires_at_ms": expires_at_ms,
            "server_time_ms": now_ms,
        }

    return run_in_write_tx(conn, _tx)


def poll_queue_status(
    conn: sqlite3.Connection,
    player_id: str,
    question_bank: QuestionBank,
    now_ms: int,
) -> dict[str, Any]:
    """Refresh queue heartbeat and return matched state if paired or searching state."""
    def _tx(tx):
        player = _load_player(tx, player_id)
        sweep_waiting_state(tx, now_ms)

        active_match = _find_active_match_row(tx, player_id, now_ms)
        if active_match is not None and active_match["mode"] == "random":
            return {
                "status": "matched",
                "topic_id": active_match["topic_id"],
                "match_id": active_match["id"],
                "match": serialize_match_state(
                    tx, active_match["id"], player_id, question_bank, now_ms
                ),
                "server_time_ms": now_ms,
            }

        ticket = tx.execute(
            "SELECT * FROM queue_tickets WHERE player_id = ?",
            (player_id,),
        ).fetchone()
        if ticket is None:
            return {
                "status": "idle",
                "server_time_ms": now_ms,
            }

        # Try pairing first in case another ticket appeared.
        match_id = _try_pair_in_topic(
            tx, player, ticket["topic_id"], question_bank, now_ms
        )
        if match_id is not None:
            return {
                "status": "matched",
                "topic_id": ticket["topic_id"],
                "match_id": match_id,
                "match": serialize_match_state(
                    tx, match_id, player_id, question_bank, now_ms
                ),
                "server_time_ms": now_ms,
            }

        new_expiry = now_ms + QUEUE_HEARTBEAT_TTL_MS
        tx.execute(
            """
            UPDATE queue_tickets
            SET last_heartbeat_ms = ?, expires_at_ms = ?
            WHERE id = ?
            """,
            (now_ms, new_expiry, ticket["id"]),
        )
        return {
            "status": "searching",
            "topic_id": ticket["topic_id"],
            "ticket_id": ticket["id"],
            "queued_for_ms": max(0, now_ms - int(ticket["created_at_ms"])),
            "expires_at_ms": new_expiry,
            "server_time_ms": now_ms,
        }

    return run_in_write_tx(conn, _tx)


def cancel_queue(
    conn: sqlite3.Connection,
    player_id: str,
    question_bank: QuestionBank,
    now_ms: int,
) -> dict[str, Any]:
    """Atomically cancel a waiting queue ticket; if already paired, return matched state."""
    def _tx(tx):
        _load_player(tx, player_id)
        sweep_waiting_state(tx, now_ms)

        active_match = _find_active_match_row(tx, player_id, now_ms)
        if active_match is not None and active_match["mode"] == "random":
            return {
                "status": "matched",
                "topic_id": active_match["topic_id"],
                "match_id": active_match["id"],
                "match": serialize_match_state(
                    tx, active_match["id"], player_id, question_bank, now_ms
                ),
                "server_time_ms": now_ms,
            }

        deleted = tx.execute(
            "DELETE FROM queue_tickets WHERE player_id = ?",
            (player_id,),
        ).rowcount
        return {
            "status": "canceled" if deleted > 0 else "idle",
            "server_time_ms": now_ms,
        }

    return run_in_write_tx(conn, _tx)


def _generate_room_code(conn: sqlite3.Connection) -> str:
    for _ in range(25):
        code = "".join(
            secrets.choice(ROOM_CODE_ALPHABET) for _ in range(ROOM_CODE_LENGTH)
        )
        exists = conn.execute(
            "SELECT 1 FROM rooms WHERE code = ?", (code,)
        ).fetchone()
        if exists is None:
            return code
    raise ApiError("ROOM_CODE_UNAVAILABLE", "Could not allocate room code.", status_code=503)


def normalize_room_code(raw_code: str) -> str:
    return "".join(ch for ch in (raw_code or "").upper() if ch.isalnum())


def _serialize_room(conn: sqlite3.Connection, room: sqlite3.Row, viewer_id: str, now_ms: int) -> dict[str, Any]:
    topic = TOPICS_BY_ID[room["topic_id"]]
    host = conn.execute(
        "SELECT id, nickname, avatar_id FROM players WHERE id = ?",
        (room["host_player_id"],),
    ).fetchone()
    guest = None
    if room["guest_player_id"]:
        guest = conn.execute(
            "SELECT id, nickname, avatar_id FROM players WHERE id = ?",
            (room["guest_player_id"],),
        ).fetchone()

    is_host = viewer_id == room["host_player_id"]
    return {
        "code": room["code"],
        "invite_path": f"/?invite={room['code']}",
        "topic": {
            "id": topic["id"],
            "name": topic["name"],
            "description": topic["description"],
            "accent": topic["accent"],
        },
        "status": room["status"],
        "match_id": room["match_id"],
        "is_host": is_host,
        "host": {
            "player_id": host["id"],
            "nickname": host["nickname"],
            "avatar_id": host["avatar_id"],
            "ready": bool(room["host_ready"]),
            "is_me": host["id"] == viewer_id,
        },
        "guest": (
            {
                "player_id": guest["id"],
                "nickname": guest["nickname"],
                "avatar_id": guest["avatar_id"],
                "ready": bool(room["guest_ready"]),
                "is_me": guest["id"] == viewer_id,
            }
            if guest is not None
            else None
        ),
        "expires_at_ms": int(room["expires_at_ms"]),
        "server_time_ms": now_ms,
    }


def create_room(
    conn: sqlite3.Connection,
    player_id: str,
    topic_id: str,
    now_ms: int,
) -> dict[str, Any]:
    """Create a 2-player friend room for `topic_id`."""
    if topic_id not in TOPICS_BY_ID:
        raise ApiError("INVALID_TOPIC", "Unknown topic.", status_code=400)

    def _tx(tx):
        _load_player(tx, player_id)
        sweep_waiting_state(tx, now_ms)
        ensure_no_active_match(tx, player_id, now_ms)
        release_waiting_activities(tx, player_id, now_ms)

        code = _generate_room_code(tx)
        expires_at_ms = now_ms + ROOM_TTL_MS
        tx.execute(
            """
            INSERT INTO rooms (
                code, topic_id, host_player_id, guest_player_id,
                host_ready, guest_ready, status, match_id,
                created_at_ms, updated_at_ms, expires_at_ms
            )
            VALUES (?, ?, ?, NULL, 0, 0, 'waiting', NULL, ?, ?, ?)
            """,
            (code, topic_id, player_id, now_ms, now_ms, expires_at_ms),
        )
        room = tx.execute("SELECT * FROM rooms WHERE code = ?", (code,)).fetchone()
        return _serialize_room(tx, room, player_id, now_ms)

    return run_in_write_tx(conn, _tx)


def join_room(
    conn: sqlite3.Connection,
    player_id: str,
    raw_code: str,
    now_ms: int,
) -> dict[str, Any]:
    """Join an existing friend room by 6-character code."""
    code = normalize_room_code(raw_code)
    if len(code) != ROOM_CODE_LENGTH:
        raise ApiError("ROOM_NOT_FOUND", "Enter a valid 6-character room code.", status_code=404)

    def _tx(tx):
        _load_player(tx, player_id)
        sweep_waiting_state(tx, now_ms)
        ensure_no_active_match(tx, player_id, now_ms)

        room = tx.execute("SELECT * FROM rooms WHERE code = ?", (code,)).fetchone()
        if room is None:
            raise ApiError("ROOM_NOT_FOUND", "No room matches that code.", status_code=404)

        if room["status"] == "expired" or (
            room["status"] == "waiting" and int(room["expires_at_ms"]) <= now_ms
        ):
            tx.execute(
                "UPDATE rooms SET status = 'expired', updated_at_ms = ? WHERE code = ?",
                (now_ms, code),
            )
            raise ApiError("ROOM_EXPIRED", "This room code has expired.", status_code=410)

        if room["status"] == "canceled":
            raise ApiError("ROOM_CANCELED", "The host closed this room.", status_code=410)

        if room["host_player_id"] == player_id:
            if room["status"] == "waiting":
                return _serialize_room(tx, room, player_id, now_ms)
            raise ApiError("ROOM_SELF_JOIN", "You cannot join your own room as a second player.", status_code=409)

        if room["guest_player_id"] == player_id:
            return _serialize_room(tx, room, player_id, now_ms)

        if room["status"] == "started":
            raise ApiError("ROOM_ALREADY_STARTED", "This room's match has already started.", status_code=409)

        if room["guest_player_id"] is not None:
            raise ApiError("ROOM_FULL", "This room already has two players.", status_code=409)

        # Release any other waiting queue/room before claiming this guest slot.
        release_waiting_activities(tx, player_id, now_ms)

        tx.execute(
            """
            UPDATE rooms
            SET guest_player_id = ?, guest_ready = 0, updated_at_ms = ?
            WHERE code = ? AND status = 'waiting' AND guest_player_id IS NULL
            """,
            (player_id, now_ms, code),
        )
        updated = tx.execute("SELECT * FROM rooms WHERE code = ?", (code,)).fetchone()
        if updated["guest_player_id"] != player_id:
            raise ApiError("ROOM_FULL", "This room already has two players.", status_code=409)
        return _serialize_room(tx, updated, player_id, now_ms)

    return run_in_write_tx(conn, _tx)


def get_room_state(
    conn: sqlite3.Connection,
    player_id: str,
    raw_code: str,
    now_ms: int,
) -> dict[str, Any]:
    """Return room state for a current room member."""
    code = normalize_room_code(raw_code)
    def _tx(tx):
        _load_player(tx, player_id)
        sweep_waiting_state(tx, now_ms)
        room = tx.execute("SELECT * FROM rooms WHERE code = ?", (code,)).fetchone()
        if room is None:
            raise ApiError("ROOM_NOT_FOUND", "No room matches that code.", status_code=404)
        if player_id not in (room["host_player_id"], room["guest_player_id"]):
            raise ApiError("FORBIDDEN", "You are not a member of this room.", status_code=403)
        return _serialize_room(tx, room, player_id, now_ms)

    return run_in_write_tx(conn, _tx)


def set_room_ready(
    conn: sqlite3.Connection,
    player_id: str,
    raw_code: str,
    ready: bool,
    question_bank: QuestionBank,
    now_ms: int,
) -> dict[str, Any]:
    """Set ready flag for host or guest; start match atomically when both are ready."""
    if not isinstance(ready, bool):
        raise ApiError("INVALID_READY", "ready must be a boolean.", status_code=400)
    code = normalize_room_code(raw_code)

    def _tx(tx):
        _load_player(tx, player_id)
        sweep_waiting_state(tx, now_ms)
        room = tx.execute("SELECT * FROM rooms WHERE code = ?", (code,)).fetchone()
        if room is None:
            raise ApiError("ROOM_NOT_FOUND", "No room matches that code.", status_code=404)
        if player_id not in (room["host_player_id"], room["guest_player_id"]):
            raise ApiError("FORBIDDEN", "You are not a member of this room.", status_code=403)

        if room["status"] == "started" and room["match_id"]:
            return _serialize_room(tx, room, player_id, now_ms)
        if room["status"] == "expired":
            raise ApiError("ROOM_EXPIRED", "This room code has expired.", status_code=410)
        if room["status"] != "waiting":
            raise ApiError("ROOM_CANCELED", "This room is no longer active.", status_code=410)

        col = "host_ready" if player_id == room["host_player_id"] else "guest_ready"
        tx.execute(
            f"UPDATE rooms SET {col} = ?, updated_at_ms = ? WHERE code = ?",
            (1 if ready else 0, now_ms, code),
        )
        room = tx.execute("SELECT * FROM rooms WHERE code = ?", (code,)).fetchone()

        if (
            room["guest_player_id"] is not None
            and int(room["host_ready"]) == 1
            and int(room["guest_ready"]) == 1
        ):
            host_player = _load_player(tx, room["host_player_id"])
            guest_player = _load_player(tx, room["guest_player_id"])
            match_id = create_match(
                tx,
                topic_id=room["topic_id"],
                mode="friend",
                players=[host_player, guest_player],
                question_bank=question_bank,
                now_ms=now_ms,
                room_code=code,
            )
            tx.execute(
                """
                UPDATE rooms
                SET status = 'started', match_id = ?, updated_at_ms = ?
                WHERE code = ?
                """,
                (match_id, now_ms, code),
            )
            room = tx.execute("SELECT * FROM rooms WHERE code = ?", (code,)).fetchone()

        return _serialize_room(tx, room, player_id, now_ms)

    return run_in_write_tx(conn, _tx)


def leave_room(
    conn: sqlite3.Connection,
    player_id: str,
    raw_code: str,
    now_ms: int,
) -> dict[str, Any]:
    """Leave a waiting room (guest vacates slot; host cancels waiting room)."""
    code = normalize_room_code(raw_code)
    def _tx(tx):
        _load_player(tx, player_id)
        sweep_waiting_state(tx, now_ms)
        room = tx.execute("SELECT * FROM rooms WHERE code = ?", (code,)).fetchone()
        if room is None:
            return {"status": "left", "code": code}
        if player_id not in (room["host_player_id"], room["guest_player_id"]):
            raise ApiError("FORBIDDEN", "You are not a member of this room.", status_code=403)

        if room["status"] == "waiting":
            if player_id == room["host_player_id"]:
                tx.execute(
                    "UPDATE rooms SET status = 'canceled', updated_at_ms = ? WHERE code = ?",
                    (now_ms, code),
                )
            else:
                tx.execute(
                    """
                    UPDATE rooms
                    SET guest_player_id = NULL,
                        guest_ready = 0,
                        host_ready = 0,
                        updated_at_ms = ?
                    WHERE code = ?
                    """,
                    (now_ms, code),
                )
        return {"status": "left", "code": code}

    return run_in_write_tx(conn, _tx)


def start_practice_match(
    conn: sqlite3.Connection,
    player_id: str,
    topic_id: str,
    question_bank: QuestionBank,
    now_ms: int,
) -> dict[str, Any]:
    """Start a 7-question unranked solo practice match for `player_id`."""
    if topic_id not in TOPICS_BY_ID:
        raise ApiError("INVALID_TOPIC", "Unknown topic.", status_code=400)

    def _tx(tx):
        player = _load_player(tx, player_id)
        sweep_waiting_state(tx, now_ms)
        ensure_no_active_match(tx, player_id, now_ms)
        release_waiting_activities(tx, player_id, now_ms)

        match_id = create_match(
            tx,
            topic_id=topic_id,
            mode="practice",
            players=[player],
            question_bank=question_bank,
            now_ms=now_ms,
        )
        return serialize_match_state(
            tx, match_id, player_id, question_bank, now_ms
        )

    return run_in_write_tx(conn, _tx)


def _load_match_and_participants_for_rematch(
    conn: sqlite3.Connection, match_id: str, viewer_player_id: str, now_ms: int
) -> tuple[sqlite3.Row, list[sqlite3.Row], sqlite3.Row, sqlite3.Row]:
    match = advance_match(conn, match_id, now_ms)

    participants = conn.execute(
        "SELECT * FROM match_participants WHERE match_id = ? ORDER BY slot ASC",
        (match_id,),
    ).fetchall()
    viewer = None
    opponent = None
    for p in participants:
        if p["player_id"] == viewer_player_id:
            viewer = p
        else:
            opponent = p
    if viewer is None:
        raise ApiError("FORBIDDEN", "You are not a participant in this match.", status_code=403)
    if match["mode"] == "practice" or opponent is None:
        raise ApiError("REMATCH_UNSUPPORTED", "Solo practice matches do not support rematches.", status_code=409)
    if match["status"] not in ("finished", "canceled"):
        raise ApiError("MATCH_STILL_ACTIVE", "Finish the current match before requesting a rematch.", status_code=409)
    return match, participants, viewer, opponent


def _serialize_rematch(
    conn: sqlite3.Connection,
    match: sqlite3.Row,
    viewer_id: str,
    opponent: sqlite3.Row,
    row: sqlite3.Row | None,
    opponent_unavailable: bool,
    now_ms: int,
) -> dict[str, Any]:
    if row is None:
        return {
            "previous_match_id": match["id"],
            "topic_id": match["topic_id"],
            "status": "none",
            "is_requester": False,
            "requester_nickname": None,
            "opponent_nickname": opponent["nickname_snapshot"],
            "opponent_unavailable": opponent_unavailable,
            "new_match_id": None,
            "expires_at_ms": None,
            "server_time_ms": now_ms,
        }

    req_player = conn.execute(
        "SELECT nickname FROM players WHERE id = ?", (row["requester_player_id"],)
    ).fetchone()
    return {
        "previous_match_id": match["id"],
        "topic_id": row["topic_id"],
        "status": row["status"],
        "is_requester": row["requester_player_id"] == viewer_id,
        "requester_nickname": req_player["nickname"] if req_player else None,
        "opponent_nickname": opponent["nickname_snapshot"],
        "opponent_unavailable": opponent_unavailable,
        "new_match_id": row["new_match_id"],
        "expires_at_ms": int(row["expires_at_ms"]),
        "server_time_ms": now_ms,
    }


def _sweep_and_read_rematch(
    conn: sqlite3.Connection,
    match: sqlite3.Row,
    viewer_id: str,
    opponent: sqlite3.Row,
    now_ms: int,
) -> tuple[sqlite3.Row | None, bool]:
    row = conn.execute(
        "SELECT * FROM rematch_requests WHERE previous_match_id = ?",
        (match["id"],),
    ).fetchone()
    opp_active = _find_active_match_row(conn, opponent["player_id"], now_ms)
    opp_unavailable = opp_active is not None

    if row is not None and row["status"] == "pending":
        if int(row["expires_at_ms"]) <= now_ms:
            conn.execute(
                """
                UPDATE rematch_requests
                SET status = 'expired', updated_at_ms = ?
                WHERE previous_match_id = ?
                """,
                (now_ms, match["id"]),
            )
            row = conn.execute(
                "SELECT * FROM rematch_requests WHERE previous_match_id = ?",
                (match["id"],),
            ).fetchone()
        elif opp_unavailable:
            conn.execute(
                """
                UPDATE rematch_requests
                SET status = 'canceled', updated_at_ms = ?
                WHERE previous_match_id = ?
                """,
                (now_ms, match["id"]),
            )
            row = conn.execute(
                "SELECT * FROM rematch_requests WHERE previous_match_id = ?",
                (match["id"],),
            ).fetchone()

    return row, opp_unavailable


def get_rematch_state(
    conn: sqlite3.Connection,
    match_id: str,
    viewer_player_id: str,
    now_ms: int,
) -> dict[str, Any]:
    """Return live rematch consent status for a completed multiplayer match."""
    def _tx(tx):
        _load_player(tx, viewer_player_id)
        sweep_waiting_state(tx, now_ms)
        match, _parts, _viewer, opponent = _load_match_and_participants_for_rematch(
            tx, match_id, viewer_player_id, now_ms
        )
        row, opp_unavailable = _sweep_and_read_rematch(
            tx, match, viewer_player_id, opponent, now_ms
        )
        return _serialize_rematch(
            tx, match, viewer_player_id, opponent, row, opp_unavailable, now_ms
        )

    return run_in_write_tx(conn, _tx)


def handle_rematch_action(
    conn: sqlite3.Connection,
    match_id: str,
    viewer_player_id: str,
    action: str,
    question_bank: QuestionBank,
    now_ms: int,
) -> dict[str, Any]:
    """Handle request/accept/decline/cancel for mutual two-player rematch consent."""
    if action not in ("request", "accept", "decline", "cancel"):
        raise ApiError("INVALID_ACTION", "Unsupported rematch action.", status_code=400)

    def _tx(tx):
        viewer_player = _load_player(tx, viewer_player_id)
        sweep_waiting_state(tx, now_ms)
        match, _parts, _viewer, opponent = _load_match_and_participants_for_rematch(
            tx, match_id, viewer_player_id, now_ms
        )
        row, opp_unavailable = _sweep_and_read_rematch(
            tx, match, viewer_player_id, opponent, now_ms
        )

        # Already accepted -> return existing new_match_id idempotently.
        if row is not None and row["status"] == "accepted" and row["new_match_id"]:
            return {
                "rematch": _serialize_rematch(
                    tx, match, viewer_player_id, opponent, row, opp_unavailable, now_ms
                ),
                "match_id": row["new_match_id"],
            }

        if action == "decline":
            if row is None or row["status"] != "pending":
                return {
                    "rematch": _serialize_rematch(
                        tx, match, viewer_player_id, opponent, row, opp_unavailable, now_ms
                    ),
                    "match_id": None,
                }
            if row["opponent_player_id"] != viewer_player_id:
                raise ApiError("FORBIDDEN", "Only the invited player can decline.", status_code=403)
            tx.execute(
                """
                UPDATE rematch_requests
                SET status = 'declined', updated_at_ms = ?
                WHERE previous_match_id = ?
                """,
                (now_ms, match_id),
            )
            updated = tx.execute(
                "SELECT * FROM rematch_requests WHERE previous_match_id = ?",
                (match_id,),
            ).fetchone()
            return {
                "rematch": _serialize_rematch(
                    tx, match, viewer_player_id, opponent, updated, opp_unavailable, now_ms
                ),
                "match_id": None,
            }

        if action == "cancel":
            if row is None or row["status"] != "pending":
                return {
                    "rematch": _serialize_rematch(
                        tx, match, viewer_player_id, opponent, row, opp_unavailable, now_ms
                    ),
                    "match_id": None,
                }
            if row["requester_player_id"] != viewer_player_id:
                raise ApiError("FORBIDDEN", "Only the requester can cancel.", status_code=403)
            tx.execute(
                """
                UPDATE rematch_requests
                SET status = 'canceled', updated_at_ms = ?
                WHERE previous_match_id = ?
                """,
                (now_ms, match_id),
            )
            updated = tx.execute(
                "SELECT * FROM rematch_requests WHERE previous_match_id = ?",
                (match_id,),
            ).fetchone()
            return {
                "rematch": _serialize_rematch(
                    tx, match, viewer_player_id, opponent, updated, opp_unavailable, now_ms
                ),
                "match_id": None,
            }

        # Action is 'request' or 'accept'.
        ensure_no_active_match(tx, viewer_player_id, now_ms)

        if opp_unavailable:
            raise ApiError(
                "OPPONENT_UNAVAILABLE",
                f"{opponent['nickname_snapshot']} is already in another match.",
                status_code=409,
            )

        if row is not None and row["status"] == "pending":
            # Requester clicking Rematch again stays pending idempotently.
            if row["requester_player_id"] == viewer_player_id:
                if action == "accept":
                    raise ApiError("INVALID_ACTION", "Waiting for opponent to accept.", status_code=409)
                return {
                    "rematch": _serialize_rematch(
                        tx, match, viewer_player_id, opponent, row, opp_unavailable, now_ms
                    ),
                    "match_id": None,
                }

            # Opponent responded (via 'accept' or clicking 'Rematch') -> mutual consent!
            requester_player = _load_player(tx, row["requester_player_id"])
            release_waiting_activities(tx, requester_player["id"], now_ms)
            release_waiting_activities(tx, viewer_player["id"], now_ms)
            new_match_id = create_match(
                tx,
                topic_id=match["topic_id"],
                mode="friend",
                players=[requester_player, viewer_player],
                question_bank=question_bank,
                now_ms=now_ms,
                room_code=None,
            )
            tx.execute(
                """
                UPDATE rematch_requests
                SET status = 'accepted', new_match_id = ?, updated_at_ms = ?
                WHERE previous_match_id = ?
                """,
                (new_match_id, now_ms, match_id),
            )
            updated = tx.execute(
                "SELECT * FROM rematch_requests WHERE previous_match_id = ?",
                (match_id,),
            ).fetchone()
            return {
                "rematch": _serialize_rematch(
                    tx, match, viewer_player_id, opponent, updated, False, now_ms
                ),
                "match_id": new_match_id,
            }

        if action == "accept":
            raise ApiError("REMATCH_NOT_PENDING", "No pending rematch request to accept.", status_code=409)

        # Create or replace with a fresh pending rematch request.
        expires_at_ms = now_ms + REMATCH_TTL_MS
        tx.execute(
            """
            INSERT INTO rematch_requests (
                previous_match_id, topic_id, requester_player_id, opponent_player_id,
                status, new_match_id, created_at_ms, updated_at_ms, expires_at_ms
            )
            VALUES (?, ?, ?, ?, 'pending', NULL, ?, ?, ?)
            ON CONFLICT(previous_match_id) DO UPDATE SET
                requester_player_id = excluded.requester_player_id,
                opponent_player_id = excluded.opponent_player_id,
                status = 'pending',
                new_match_id = NULL,
                created_at_ms = excluded.created_at_ms,
                updated_at_ms = excluded.updated_at_ms,
                expires_at_ms = excluded.expires_at_ms
            """,
            (
                match_id,
                match["topic_id"],
                viewer_player_id,
                opponent["player_id"],
                now_ms,
                now_ms,
                expires_at_ms,
            ),
        )
        created = tx.execute(
            "SELECT * FROM rematch_requests WHERE previous_match_id = ?",
            (match_id,),
        ).fetchone()
        return {
            "rematch": _serialize_rematch(
                tx, match, viewer_player_id, opponent, created, False, now_ms
            ),
            "match_id": None,
        }

    return run_in_write_tx(conn, _tx)
