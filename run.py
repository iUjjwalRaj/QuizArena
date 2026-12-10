"""CLI entrypoint to initialize, reset (dev), or run the QuizArena server."""

from __future__ import annotations

import argparse
from pathlib import Path
import socket
import sys

from backend.app import DEFAULT_DB_PATH, create_app
from backend.db import init_db, reset_db


def _detect_lan_ip() -> str | None:
    """Best-effort detection of the machine's local LAN IPv4 address."""
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.settimeout(0.2)
        sock.connect(("8.8.8.8", 80))
        ip = sock.getsockname()[0]
        sock.close()
        return ip
    except OSError:
        return None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run or initialize QuizArena.")
    parser.add_argument(
        "--host",
        default="127.0.0.1",
        help="Host interface to bind (use 0.0.0.0 for LAN demos). Default: 127.0.0.1",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=5000,
        help="Port to listen on. Default: 5000",
    )
    parser.add_argument(
        "--db",
        default=str(DEFAULT_DB_PATH),
        help="Path to SQLite database file.",
    )
    parser.add_argument(
        "--init-only",
        action="store_true",
        help="Idempotently initialize the SQLite database without starting the server.",
    )
    parser.add_argument(
        "--reset-db",
        action="store_true",
        help="DESTRUCTIVE (dev only): delete and recreate the SQLite database.",
    )
    parser.add_argument(
        "--yes",
        action="store_true",
        help="Confirm destructive --reset-db action.",
    )
    parser.add_argument(
        "--debug",
        action="store_true",
        help="Enable Flask debug mode.",
    )
    args = parser.parse_args(argv)

    db_path = Path(args.db)

    if args.reset_db:
        if not args.yes:
            print(
                "Refusing destructive reset without --yes. "
                "Run: python run.py --reset-db --yes",
                file=sys.stderr,
            )
            return 2
        reset_db(db_path)
        print(f"Database reset and initialized at: {db_path}")
        if args.init_only:
            return 0

    if args.init_only:
        init_db(db_path)
        print(f"Database initialized (idempotent) at: {db_path}")
        return 0

    app = create_app(database_path=db_path)
    print(f"QuizArena ready ({app.config['QUESTION_BANK'].total_count} questions loaded)")
    print(f"Database: {db_path}")
    print(f"Local URL:  http://127.0.0.1:{args.port}/")
    print(f"Health:     http://127.0.0.1:{args.port}/api/health")
    if args.host == "0.0.0.0":
        lan_ip = _detect_lan_ip()
        if lan_ip:
            print(f"LAN URL:    http://{lan_ip}:{args.port}/")

    app.run(host=args.host, port=args.port, debug=args.debug, threaded=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
