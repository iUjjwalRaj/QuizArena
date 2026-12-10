"""SQLite persistence helpers, connection lifecycle, and explicit transactions."""

from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
import sqlite3
import time
from typing import Any, Callable, Iterator, TypeVar

from flask import current_app, g

SCHEMA_PATH = Path(__file__).resolve().parent / "schema.sql"
SCHEMA_VERSION = 1

T = TypeVar("T")


def split_sql_statements(schema_sql: str) -> list[str]:
    """Split a DDL script containing line comments into individual SQL statements."""
    lines = [
        line
        for line in schema_sql.splitlines()
        if not line.lstrip().startswith("--")
    ]
    cleaned = "\n".join(lines)
    return [stmt.strip() for stmt in cleaned.split(";") if stmt.strip()]


def connect_db(db_path: str | Path) -> sqlite3.Connection:
    """Open a configured SQLite connection with foreign keys and busy timeout."""
    path_str = str(db_path)
    conn = sqlite3.connect(
        path_str,
        timeout=5.0,
        isolation_level=None,  # Explicit BEGIN / COMMIT / ROLLBACK control.
        check_same_thread=False,
    )
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA busy_timeout = 5000;")
    if path_str != ":memory:":
        conn.execute("PRAGMA journal_mode = WAL;")
    return conn


def get_db() -> Any:
    """Return the active DB connection (per-request SQLite or DO adapter)."""
    provider = current_app.config.get("DB_CONN_PROVIDER")
    if provider is not None:
        return provider()

    conn = getattr(g, "_quizarena_db", None)
    if conn is None:
        conn = connect_db(current_app.config["DATABASE_PATH"])
        g._quizarena_db = conn
    return conn


def close_db(_exc: BaseException | None = None) -> None:
    """Close the per-request SQLite connection at teardown (no-op for DO)."""
    if current_app.config.get("DB_CONN_PROVIDER") is not None:
        return
    conn = getattr(g, "_quizarena_db", None)
    if conn is not None:
        g._quizarena_db = None
        conn.close()


@contextmanager
def write_tx(conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    """Run an explicit BEGIN IMMEDIATE transaction to serialize SQLite writers."""
    if conn.in_transaction:
        yield conn
        return

    conn.execute("BEGIN IMMEDIATE;")
    try:
        yield conn
    except BaseException:
        if conn.in_transaction:
            conn.execute("ROLLBACK;")
        raise
    else:
        if conn.in_transaction:
            conn.execute("COMMIT;")


def run_in_write_tx(conn: Any, fn: Callable[[Any], T]) -> T:
    """Execute ``fn(conn)`` inside an atomic write transaction.

    Uses ``transactionSync`` on Durable Object SQLite connections and
    ``BEGIN IMMEDIATE`` on local ``sqlite3`` connections.
    """
    tx_runner = getattr(conn, "run_in_write_tx", None)
    if callable(tx_runner):
        return tx_runner(fn)
    with write_tx(conn):
        return fn(conn)


def init_db(db_path: str | Path) -> None:
    """Idempotently initialize database tables without erasing existing data."""
    path = Path(db_path)
    if str(db_path) != ":memory:":
        path.parent.mkdir(parents=True, exist_ok=True)
    schema_sql = SCHEMA_PATH.read_text(encoding="utf-8")
    conn = connect_db(db_path)
    try:
        conn.executescript(schema_sql)
        with write_tx(conn):
            conn.execute(
                "INSERT OR IGNORE INTO schema_migrations (version, applied_at_ms) VALUES (?, ?)",
                (SCHEMA_VERSION, int(time.time() * 1000)),
            )
    finally:
        conn.close()


def reset_db(db_path: str | Path) -> None:
    """Destructively remove SQLite database files and recreate an empty schema."""
    path = Path(db_path)
    if str(db_path) != ":memory:":
        for suffix in ("", "-wal", "-shm"):
            target = Path(f"{path}{suffix}")
            if target.exists():
                target.unlink()
    init_db(db_path)
