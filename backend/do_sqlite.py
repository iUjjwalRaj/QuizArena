"""Durable Object SQLite adapter compatible with QuizArena backend queries."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any, Callable, Iterable, TypeVar

from backend.db import SCHEMA_VERSION, split_sql_statements

T = TypeVar("T")

_DML_PREFIXES = ("INSERT", "UPDATE", "DELETE", "REPLACE")
_FORBIDDEN_SQL_PREFIXES = (
    "BEGIN",
    "COMMIT",
    "ROLLBACK",
    "SAVEPOINT",
    "RELEASE",
    "END TRANSACTION",
)


def _to_py(value: Any) -> Any:
    """Convert Pyodide JS proxies lazily while leaving native Python values intact."""
    return value.to_py() if hasattr(value, "to_py") else value


def _strip_leading_sql_comments(sql: str) -> str:
    lines: list[str] = []
    started = False
    for line in sql.splitlines():
        stripped = line.strip()
        if not started and (not stripped or stripped.startswith("--")):
            continue
        started = True
        lines.append(line)
    return "\n".join(lines).strip()


def _first_keyword(sql: str) -> str:
    cleaned = _strip_leading_sql_comments(sql)
    if not cleaned:
        return ""
    return cleaned.split(None, 1)[0].upper().rstrip(";")


class DictRow:
    """sqlite3.Row-like row supporting both string column lookup and integer indexing."""

    __slots__ = ("_columns", "_index", "_values")

    def __init__(self, columns: tuple[str, ...], values: Sequence[Any]) -> None:
        self._columns = columns
        self._index = {col: idx for idx, col in enumerate(columns)}
        self._values = tuple(values)

    def __getitem__(self, key: str | int | slice) -> Any:
        if isinstance(key, str):
            try:
                return self._values[self._index[key]]
            except KeyError as exc:
                raise KeyError(f"No item with that key: {key!r}") from exc
        return self._values[key]

    def __len__(self) -> int:
        return len(self._values)

    def __iter__(self):
        return iter(self._values)

    def keys(self) -> tuple[str, ...]:
        return self._columns

    def get(self, key: str, default: Any = None) -> Any:
        idx = self._index.get(key)
        return self._values[idx] if idx is not None else default

    def __repr__(self) -> str:
        pairs = ", ".join(f"{col}={val!r}" for col, val in zip(self._columns, self._values))
        return f"DictRow({pairs})"


class DurableObjectCursor:
    """Eagerly materialized cursor returned by ``DurableObjectSQLiteConnection.execute``."""

    def __init__(self, rows: list[DictRow], rowcount: int) -> None:
        self._rows = rows
        self._pos = 0
        self.rowcount = rowcount

    def fetchone(self) -> DictRow | None:
        if self._pos >= len(self._rows):
            return None
        row = self._rows[self._pos]
        self._pos += 1
        return row

    def fetchall(self) -> list[DictRow]:
        if self._pos == 0:
            self._pos = len(self._rows)
            return list(self._rows)
        rem = self._rows[self._pos :]
        self._pos = len(self._rows)
        return rem

    def __iter__(self):
        return iter(self.fetchall())


class DurableObjectSQLiteConnection:
    """Adapter around Cloudflare Durable Object ``ctx.storage`` + ``storage.sql``."""

    def __init__(self, storage: Any) -> None:
        self._storage = storage
        self._sql = storage.sql
        self._tx_depth = 0
        self.in_transaction = False

    def execute(self, sql: str, params: Iterable[Any] = ()) -> DurableObjectCursor:
        cleaned = _strip_leading_sql_comments(sql)
        upper_cleaned = cleaned.upper()
        first_kw = _first_keyword(cleaned)

        if any(
            upper_cleaned == prefix
            or upper_cleaned.startswith(prefix + " ")
            or upper_cleaned.startswith(prefix + ";")
            for prefix in _FORBIDDEN_SQL_PREFIXES
        ):
            raise RuntimeError(
                "Raw transaction-control SQL cannot be sent through Durable Object sql.exec(); "
                "use run_in_write_tx()."
            )

        if upper_cleaned.startswith("PRAGMA JOURNAL_MODE"):
            raise RuntimeError("PRAGMA journal_mode is not valid on Durable Object SQLite.")

        bound = list(params) if params is not None else []
        stmt = self._sql.exec(sql, *bound)

        columns_raw = _to_py(stmt.columnNames)
        columns = tuple(str(col) for col in columns_raw) if columns_raw else ()

        rows: list[DictRow] = []
        if columns:
            raw_rows = _to_py(stmt.raw().toArray())
            for raw_row in raw_rows:
                py_row = _to_py(raw_row)
                rows.append(DictRow(columns, py_row))

        rowcount = -1
        if first_kw in _DML_PREFIXES and not rows:
            # rowsWritten counts B-tree/index mutations; short-circuit 0 and use SQLite changes().
            rows_written = getattr(stmt, "rowsWritten", None)
            if rows_written == 0:
                rowcount = 0
            else:
                changes_stmt = self._sql.exec("SELECT changes() AS c")
                changes_rows = _to_py(changes_stmt.raw().toArray())
                if changes_rows:
                    first_row = _to_py(changes_rows[0])
                    rowcount = int(first_row[0])
                else:
                    rowcount = 0

        return DurableObjectCursor(rows=rows, rowcount=rowcount)

    def run_in_write_tx(self, fn: Callable[[DurableObjectSQLiteConnection], T]) -> T:
        """Run ``fn(self)`` inside ``storage.transactionSync`` (re-entrant at depth > 0)."""
        if self._tx_depth > 0:
            self._tx_depth += 1
            try:
                return fn(self)
            finally:
                self._tx_depth -= 1

        def _tx_callback() -> T:
            self._tx_depth += 1
            self.in_transaction = True
            try:
                return fn(self)
            finally:
                self._tx_depth -= 1
                self.in_transaction = self._tx_depth > 0

        return self._storage.transactionSync(_tx_callback)

    def ensure_schema(self, schema_sql: str, now_ms: int) -> None:
        """Idempotently initialize tables, foreign keys, and schema version."""
        self.execute("PRAGMA foreign_keys = ON")

        def _init_tx(conn: DurableObjectSQLiteConnection) -> None:
            for statement in split_sql_statements(schema_sql):
                conn.execute(statement)
            conn.execute(
                "INSERT OR IGNORE INTO schema_migrations (version, applied_at_ms) VALUES (?, ?)",
                (SCHEMA_VERSION, int(now_ms)),
            )

        self.run_in_write_tx(_init_tx)

    def close(self) -> None:
        return None
