"""Cloudflare Python Worker entrypoint and shared SQLite Durable Object."""

from __future__ import annotations

import time
from urllib.parse import urlsplit

from workers import DurableObject, WorkerEntrypoint, wsgi

from backend.app import create_app
from backend.db import SCHEMA_PATH
from backend.do_sqlite import DurableObjectSQLiteConnection

DEFAULT_DO_NAME = "quizarena-production"


class QuizArenaState(DurableObject):
    """Single authoritative SQLite-backed Durable Object holding QuizArena state."""

    def __init__(self, ctx, env) -> None:
        super().__init__(ctx, env)
        self._conn = DurableObjectSQLiteConnection(ctx.storage)
        schema_sql = SCHEMA_PATH.read_text(encoding="utf-8")
        self._conn.ensure_schema(schema_sql, int(time.time() * 1000))
        self._app = create_app(
            db_conn_provider=lambda: self._conn,
            cleanup_on_start=False,
            serve_frontend=False,
        )

    async def fetch(self, request):
        return await wsgi.fetch(self._app, request, self.env)


class Default(WorkerEntrypoint):
    """Route /api/* to the shared Durable Object and static paths to Workers Assets."""

    async def fetch(self, request):
        url = urlsplit(request.url)
        if url.path == "/api" or url.path.startswith("/api/"):
            raw_name = getattr(self.env, "QUIZARENA_DO_NAME", None)
            do_name = raw_name.strip() if isinstance(raw_name, str) and raw_name.strip() else DEFAULT_DO_NAME
            do_id = self.env.QUIZ_STATE.idFromName(do_name)
            stub = self.env.QUIZ_STATE.get(do_id)
            return await stub.fetch(request)
        return await self.env.ASSETS.fetch(request)
