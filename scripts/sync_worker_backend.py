"""Sync the canonical backend package into src/backend for Wrangler Python bundling."""

from __future__ import annotations

from pathlib import Path
import shutil


def main() -> None:
    root = Path(__file__).resolve().parent.parent
    src_pkg = root / "backend"
    dst_pkg = root / "src" / "backend"

    if dst_pkg.exists():
        shutil.rmtree(dst_pkg)

    shutil.copytree(
        src_pkg,
        dst_pkg,
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo"),
    )


if __name__ == "__main__":
    main()
