# QuizArena Implementation Plan & Checklist

## Architecture Summary

- **Single-origin Flask + Vanilla ES Modules**: `run.py` starts Flask serving `frontend/` and `/api/*` from the same origin.
- **Persistence**: SQLite (`instance/quizarena.sqlite3`) with `WAL` mode, `foreign_keys=ON`, `busy_timeout=5000`, and `BEGIN IMMEDIATE` write transactions.
- **Authoritative Server State Machine**:
  - `waiting` (queue/room) -> `countdown` (3s) -> `question_active` (15s × 7) -> `reveal` (1.5s × 7) -> `finished` (or `canceled` / forfeit).
  - Request-triggered deterministic phase advancement with injectable clock for fast unit/integration tests.
  - Zero answer-key or round-score leakage prior to `reveal`.

## Checklist

- [x] Inspect workspace and environment
- [x] Step 1: Virtual environment, pinned dependencies, `.gitignore`, initial docs (`BRIEF.md`, `PLAN.md`, `DESIGN.md`, `API.md`, `STATUS.md`)
- [x] Step 2: Backend config, SQLite schema, DB helpers, and 120-question checked bank
- [x] Step 3: Rankings, authoritative game engine, matchmaking/rooms, Flask routes, and `run.py`
- [x] Step 4: Pytest invariants, concurrency, security, and recovery tests
- [x] Step 5: Frontend design tokens, CSS, motion, core JS modules, and all 9 screens
- [x] Step 6: Live two-player browser verification, responsive/a11y checks, screenshots, refinement pass, and final handoff docs (`README.md`, `SYLLABUS_MAPPING.md`, `VERIFICATION.md`)
