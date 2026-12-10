"""Category XP, tier thresholds, player progress, and topic leaderboards."""

from __future__ import annotations

import sqlite3
from typing import Any

from backend.config import TIERS, TOPICS, TOPICS_BY_ID
from backend.errors import ApiError


def tier_for_xp(xp: int) -> dict[str, Any]:
    """Return the tier descriptor and progress bounds for a given category XP."""
    safe_xp = max(0, int(xp))
    current = TIERS[0]
    for tier in TIERS:
        if safe_xp >= tier["min_xp"]:
            current = tier

    min_xp = current["min_xp"]
    next_xp = current["next_xp"]
    if next_xp is None:
        progress_pct = 100
        xp_to_next = 0
    else:
        span = next_xp - min_xp
        progress_pct = min(100, max(0, round(((safe_xp - min_xp) / span) * 100)))
        xp_to_next = max(0, next_xp - safe_xp)

    return {
        "id": current["id"],
        "name": current["name"],
        "xp": safe_xp,
        "min_xp": min_xp,
        "next_xp": next_xp,
        "xp_to_next": xp_to_next,
        "progress_pct": progress_pct,
    }


def _empty_topic_progress(topic: dict[str, Any]) -> dict[str, Any]:
    return {
        "topic_id": topic["id"],
        "topic_name": topic["name"],
        "short_label": topic["short_label"],
        "description": topic["description"],
        "accent": topic["accent"],
        "xp": 0,
        "wins": 0,
        "losses": 0,
        "draws": 0,
        "completed_matches": 0,
        "tier": tier_for_xp(0),
        "progress_line": "New topic",
    }


def _progress_line(xp: int, completed_matches: int) -> str:
    if completed_matches <= 0 and xp <= 0:
        return "New topic"
    tier = tier_for_xp(xp)
    return f"{tier['name']} · {xp} XP"


def get_player_category_stats(
    conn: sqlite3.Connection, player_id: str | None
) -> list[dict[str, Any]]:
    """Return ordered topic progress for every category for a player (or zeroed)."""
    rows_by_topic: dict[str, sqlite3.Row] = {}
    if player_id:
        rows = conn.execute(
            """
            SELECT topic_id, xp, wins, losses, draws, completed_matches
            FROM category_stats
            WHERE player_id = ?
            """,
            (player_id,),
        ).fetchall()
        rows_by_topic = {row["topic_id"]: row for row in rows}

    result: list[dict[str, Any]] = []
    for topic in TOPICS:
        entry = _empty_topic_progress(topic)
        row = rows_by_topic.get(topic["id"])
        if row is not None:
            xp = int(row["xp"])
            completed = int(row["completed_matches"])
            entry["xp"] = xp
            entry["wins"] = int(row["wins"])
            entry["losses"] = int(row["losses"])
            entry["draws"] = int(row["draws"])
            entry["completed_matches"] = completed
            entry["tier"] = tier_for_xp(xp)
            entry["progress_line"] = _progress_line(xp, completed)
        result.append(entry)
    return result


def get_topic_with_progress(
    conn: sqlite3.Connection, topic_id: str, player_id: str | None
) -> dict[str, Any]:
    """Return single topic metadata and progress."""
    if topic_id not in TOPICS_BY_ID:
        raise ApiError("INVALID_TOPIC", "Unknown topic.", status_code=404)
    for item in get_player_category_stats(conn, player_id):
        if item["topic_id"] == topic_id:
            return item
    raise ApiError("INVALID_TOPIC", "Unknown topic.", status_code=404)


def get_topic_leaderboard(
    conn: sqlite3.Connection,
    topic_id: str,
    current_player_id: str | None = None,
    limit: int = 50,
) -> dict[str, Any]:
    """Return real player rankings for one topic (only completed duels)."""
    topic = TOPICS_BY_ID.get(topic_id)
    if topic is None:
        raise ApiError("INVALID_TOPIC", "Unknown topic.", status_code=404)

    rows = conn.execute(
        """
        SELECT
            cs.player_id,
            p.nickname,
            p.avatar_id,
            cs.xp,
            cs.wins,
            cs.losses,
            cs.draws,
            cs.completed_matches,
            cs.first_completed_at_ms
        FROM category_stats cs
        JOIN players p ON p.id = cs.player_id
        WHERE cs.topic_id = ? AND cs.completed_matches > 0
        ORDER BY
            cs.xp DESC,
            cs.wins DESC,
            COALESCE(cs.first_completed_at_ms, 0) ASC,
            cs.player_id ASC
        LIMIT ?
        """,
        (topic_id, limit),
    ).fetchall()

    entries: list[dict[str, Any]] = []
    current_player_entry: dict[str, Any] | None = None

    for idx, row in enumerate(rows, start=1):
        xp = int(row["xp"])
        tier = tier_for_xp(xp)
        is_me = current_player_id is not None and row["player_id"] == current_player_id
        item = {
            "position": idx,
            "player_id": row["player_id"],
            "nickname": row["nickname"],
            "avatar_id": row["avatar_id"],
            "xp": xp,
            "tier": tier,
            "wins": int(row["wins"]),
            "losses": int(row["losses"]),
            "draws": int(row["draws"]),
            "completed_matches": int(row["completed_matches"]),
            "is_current_player": is_me,
        }
        entries.append(item)
        if is_me:
            current_player_entry = item

    # If the current player is ranked outside `limit`, compute their exact rank.
    if current_player_id and current_player_entry is None:
        me = conn.execute(
            """
            SELECT
                cs.player_id,
                p.nickname,
                p.avatar_id,
                cs.xp,
                cs.wins,
                cs.losses,
                cs.draws,
                cs.completed_matches,
                cs.first_completed_at_ms
            FROM category_stats cs
            JOIN players p ON p.id = cs.player_id
            WHERE cs.topic_id = ? AND cs.player_id = ? AND cs.completed_matches > 0
            """,
            (topic_id, current_player_id),
        ).fetchone()
        if me is not None:
            ahead = conn.execute(
                """
                SELECT COUNT(*) AS cnt
                FROM category_stats
                WHERE topic_id = ? AND completed_matches > 0
                  AND (
                    xp > ?
                    OR (xp = ? AND wins > ?)
                    OR (xp = ? AND wins = ? AND COALESCE(first_completed_at_ms, 0) < COALESCE(?, 0))
                    OR (xp = ? AND wins = ? AND COALESCE(first_completed_at_ms, 0) = COALESCE(?, 0) AND player_id < ?)
                  )
                """,
                (
                    topic_id,
                    me["xp"],
                    me["xp"],
                    me["wins"],
                    me["xp"],
                    me["wins"],
                    me["first_completed_at_ms"],
                    me["xp"],
                    me["wins"],
                    me["first_completed_at_ms"],
                    me["player_id"],
                ),
            ).fetchone()
            xp = int(me["xp"])
            current_player_entry = {
                "position": int(ahead["cnt"]) + 1,
                "player_id": me["player_id"],
                "nickname": me["nickname"],
                "avatar_id": me["avatar_id"],
                "xp": xp,
                "tier": tier_for_xp(xp),
                "wins": int(me["wins"]),
                "losses": int(me["losses"]),
                "draws": int(me["draws"]),
                "completed_matches": int(me["completed_matches"]),
                "is_current_player": True,
            }

    return {
        "topic": {
            "id": topic["id"],
            "name": topic["name"],
            "description": topic["description"],
            "accent": topic["accent"],
        },
        "entries": entries,
        "current_player": current_player_entry,
    }
