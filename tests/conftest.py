"""Pytest fixtures for QuizArena backend tests with controllable clock."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from backend.app import create_app


class FakeClock:
    """Deterministic millisecond clock for fast tests without sleeps."""

    def __init__(self, initial_ms: int = 1_700_000_000_000) -> None:
        self.now_ms = initial_ms

    def __call__(self) -> int:
        return self.now_ms

    def advance(self, delta_ms: int) -> int:
        self.now_ms += delta_ms
        return self.now_ms


class ApiClient:
    """Thin wrapper over FlaskClient that sends the required CSRF header."""

    def __init__(self, flask_client) -> None:
        self.raw = flask_client

    def get(self, path: str, **kwargs):
        return self.raw.get(path, **kwargs)

    def post(self, path: str, json_data: dict[str, Any] | None = None, **kwargs):
        headers = dict(kwargs.pop("headers", {}))
        headers.setdefault("X-QuizArena-Request", "1")
        return self.raw.post(path, json=json_data or {}, headers=headers, **kwargs)

    def patch(self, path: str, json_data: dict[str, Any] | None = None, **kwargs):
        headers = dict(kwargs.pop("headers", {}))
        headers.setdefault("X-QuizArena-Request", "1")
        return self.raw.patch(path, json=json_data or {}, headers=headers, **kwargs)


@pytest.fixture()
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture()
def db_path(tmp_path: Path) -> Path:
    return tmp_path / "test_quizarena.sqlite3"


@pytest.fixture()
def app(db_path: Path, clock: FakeClock):
    return create_app(database_path=db_path, now_ms_fn=clock)


@pytest.fixture()
def make_player(app):
    def _create(nickname: str, avatar_id: str = "compass") -> ApiClient:
        client = ApiClient(app.test_client())
        res = client.post(
            "/api/session/setup",
            {"nickname": nickname, "avatar_id": avatar_id},
        )
        assert res.status_code in (200, 201), res.get_json()
        return client

    return _create
