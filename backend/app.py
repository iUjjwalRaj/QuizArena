"""Flask application factory for QuizArena."""

from __future__ import annotations

from pathlib import Path
import time
from typing import Callable

from flask import Flask

from backend.db import close_db, connect_db, init_db
from backend.game import cleanup_unfinished_on_startup
from backend.questions import DEFAULT_QUESTIONS_PATH, QuestionBank
from backend.routes import api_bp, register_frontend_and_errors

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = BASE_DIR / "instance" / "quizarena.sqlite3"
DEFAULT_FRONTEND_DIR = BASE_DIR / "frontend"


def default_now_ms() -> int:
    return int(time.time() * 1000)


def create_app(
    database_path: str | Path | None = None,
    questions_path: str | Path | None = None,
    now_ms_fn: Callable[[], int] | None = None,
    cleanup_on_start: bool = True,
) -> Flask:
    """Create and configure the Flask app, SQLite schema, and question bank."""
    db_path = Path(database_path) if database_path is not None else DEFAULT_DB_PATH
    q_path = Path(questions_path) if questions_path is not None else DEFAULT_QUESTIONS_PATH
    clock = now_ms_fn or default_now_ms

    question_bank = QuestionBank.load_from_file(q_path)
    init_db(db_path)

    if cleanup_on_start:
        conn = connect_db(db_path)
        try:
            cleanup_unfinished_on_startup(conn, int(clock()))
        finally:
            conn.close()

    app = Flask(__name__, static_folder=None)
    app.config["DATABASE_PATH"] = str(db_path)
    app.config["QUESTION_BANK"] = question_bank
    app.config["NOW_MS_FN"] = clock
    app.config["JSON_SORT_KEYS"] = False

    app.teardown_appcontext(close_db)
    app.register_blueprint(api_bp)
    register_frontend_and_errors(app, DEFAULT_FRONTEND_DIR)

    return app
