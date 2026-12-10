"""Flask application factory for QuizArena."""

from __future__ import annotations

from pathlib import Path
import time
from typing import Any, Callable

from flask import Flask

from backend.db import close_db, connect_db, init_db
from backend.game import cleanup_unfinished_on_startup
from backend.questions import DEFAULT_QUESTIONS_PATH, QuestionBank
from backend.routes import api_bp, register_api_errors, register_frontend_and_errors

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = BASE_DIR / "instance" / "quizarena.sqlite3"
DEFAULT_FRONTEND_DIR = BASE_DIR / "frontend"


def default_now_ms() -> int:
    return int(time.time() * 1000)


def create_app(
    database_path: str | Path | None = None,
    questions_path: str | Path | None = None,
    now_ms_fn: Callable[[], int] | None = None,
    cleanup_on_start: bool = False,
    db_conn_provider: Callable[[], Any] | None = None,
    serve_frontend: bool = True,
    question_bank: QuestionBank | None = None,
) -> Flask:
    """Create and configure the Flask app, storage backend, and question bank."""
    clock = now_ms_fn or default_now_ms
    if question_bank is None:
        q_path = Path(questions_path) if questions_path is not None else DEFAULT_QUESTIONS_PATH
        loaded_bank = QuestionBank.load_from_file(q_path)
    else:
        loaded_bank = question_bank

    db_path = Path(database_path) if database_path is not None else DEFAULT_DB_PATH
    if db_conn_provider is None:
        init_db(db_path)
        if cleanup_on_start:
            conn = connect_db(db_path)
            try:
                cleanup_unfinished_on_startup(conn, int(clock()))
            finally:
                conn.close()

    app = Flask(__name__, static_folder=None)
    app.config["DATABASE_PATH"] = str(db_path)
    app.config["DB_CONN_PROVIDER"] = db_conn_provider
    app.config["STORAGE_BACKEND"] = (
        "durable_object_sqlite" if db_conn_provider is not None else "sqlite"
    )
    app.config["QUESTION_BANK"] = loaded_bank
    app.config["NOW_MS_FN"] = clock
    app.config["JSON_SORT_KEYS"] = False

    app.teardown_appcontext(close_db)
    app.register_blueprint(api_bp)
    if serve_frontend:
        register_frontend_and_errors(app, DEFAULT_FRONTEND_DIR)
    else:
        register_api_errors(app)

    return app
