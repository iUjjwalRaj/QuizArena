# QuizArena Cloudflare Workers Deployment Guide

This document describes the live Cloudflare Workers deployment of **QuizArena** across both custom domains:

- `https://quiz.ujjwalraj.online`
- `https://quiz.feminismindia.com`

---

## 1. Architecture Overview

1. **Workers Static Assets (`./frontend`):**
   - Configured in `wrangler.jsonc` under `"assets"` (`binding: "ASSETS"`, `not_found_handling: "single-page-application"`, `run_worker_first: ["/api/*"]`).
   - Only `frontend/` is exposed publicly. `frontend/.assetsignore` excludes OS files such as `.DS_Store`.
   - Server files (`backend/`, `backend/data/questions.json`, `backend/schema.sql`, `tests/`, `docs/`, `instance/`) are never placed in `./frontend`.

2. **Python Worker & Flask WSGI (`src/worker.py`):**
   - `Default(WorkerEntrypoint)` routes `/api` and `/api/*` directly to the shared Durable Object stub (`idFromName("quizarena-production")`) and delegates all other paths to `self.env.ASSETS.fetch(request)`.
   - Unknown `/api/*` paths always hit Flask and return `404` JSON (`{"error": {"code": "NOT_FOUND", ...}}`) with `Cache-Control: no-store`, never `index.html`.
   - `scripts/sync_worker_backend.py` copies `backend/` into gitignored `src/backend/` during Wrangler's `[custom build]` step so Wrangler bundles `backend/` modules cleanly without scanning `.venv/`, `.venv-workers/`, `tests/`, `docs/`, or `instance/`.

3. **Shared SQLite-Backed Durable Object (`QUIZ_STATE` / `QuizArenaState`):**
   - Both `quiz.ujjwalraj.online` and `quiz.feminismindia.com` route to the **exact same Worker (`quizarena`)** and the **exact same SQLite-backed Durable Object instance (`quizarena-production`)**.
   - `QuizArenaState.__init__` initializes `DurableObjectSQLiteConnection(ctx.storage)`, runs `ensure_schema` (idempotent `CREATE TABLE IF NOT EXISTS` + `schema_migrations` version `1`), and instantiates Flask with `cleanup_on_start=False` and `serve_frontend=False`.
   - All multi-statement mutations (`routes.py`, `game.py`, `matchmaking.py`) run synchronously inside `run_in_write_tx` (`ctx.storage.transactionSync` in Cloudflare Workers; `BEGIN IMMEDIATE` locally). Raw `BEGIN` / `COMMIT` / `ROLLBACK` / `PRAGMA journal_mode` are rejected by `DurableObjectSQLiteConnection`.

4. **Runtime Lifecycle & Data Initialization:**
   - Blanket startup cancellation (`cleanup_unfinished_on_startup`) does **not** run when the Worker or Durable Object reconstructs. Active matches recover seamlessly from persisted SQLite state and round/presence deadlines; genuinely expired rounds/queues transition on the next request using the normal deadline sweep.
   - Cloud storage started with a fresh Durable Object SQLite database (`schema_migrations` version `1`). The local development database `instance/quizarena.sqlite3` was kept completely untouched outside Git and was not imported.

---

## 2. Deployed Configuration

- **Cloudflare Account ID:** `78af2983d2c02eff365d2a5c1e1c98a8`
- **Worker Name:** `quizarena`
- **Verified Production Version ID:** `e2af65eb-c23e-4c76-a638-0d1158b86d7d`
- **Durable Object Binding:** `QUIZ_STATE` -> class `QuizArenaState` (`migrations` tag `v1`, `new_sqlite_classes: ["QuizArenaState"]`), stable ID name `quizarena-production`
- **Custom Domains (`wrangler.jsonc` `routes`):**
  - `quiz.ujjwalraj.online` (`custom_domain: true`)
  - `quiz.feminismindia.com` (`custom_domain: true`)
- **Compatibility:** `compatibility_date = "2026-08-01"`, `compatibility_flags = ["python_workers"]`
- **Dependencies & Lockfiles:** `pyproject.toml`, `pylock.toml`, `uv.lock` (`flask==3.1.3`, `workers-runtime-sdk>=1.9.7`, dev `workers-py>=1.17.10`)

---

## 3. Two-Domain Cookie & Origin Behavior

- Frontend API calls use relative `/api/...` URLs; room invite links use `window.location.origin`.
- Sessions set `qa_session` with `HttpOnly`, `SameSite=Lax`, `Path=/`, `Secure` (enabled whenever `request.is_secure`, `X-Forwarded-Proto: https`, or `QUIZARENA_HTTPS=1`), and **no `Domain=` attribute**.
- Because `ujjwalraj.online` and `feminismindia.com` are distinct registrable domains, browser cookies are separate per domain, while backend matchmaking, friend rooms, active matches, and category rankings share the same single Durable Object state.
- State-changing requests (`POST`, `PATCH`, `PUT`, `DELETE`) require `X-QuizArena-Request: 1` and validate `Origin` / `Referer` host against the actual request `Host`. Cross-origin mutations between the two domains (or any third-party site) are rejected with `403 ORIGIN_MISMATCH`.
- All `/api/*` responses (including 404/405 errors) return `Cache-Control: no-store`.

---

## 4. Development, Dry-Run & Deployment Commands

### Local Python / SQLite Development

```bash
uv sync
.venv/bin/python run.py
```

### Local Cloudflare Workers Simulation (`workerd`)

> **macOS iCloud Desktop note:** If the repo lives inside an iCloud-synced `~/Desktop` folder, run `uv run pywrangler` from a non-iCloud staging copy (e.g. `/tmp/quizarena-deploy` excluding `instance/`, `.git/`, and `.venv*`) so `.venv-workers/`, `python_modules/`, and `.wrangler/` do not trigger iCloud FileProvider stalls.

```bash
uv run pywrangler whoami
uv run pywrangler sync
uv run pywrangler dev --port 8788 --ip 127.0.0.1
```

### Production Dry-Run & Deploy

```bash
uv run pywrangler deploy --dry-run --outdir .wrangler/deploy-preview
uv run pywrangler deploy
```

> Note: `pywrangler` requires `pyproject.toml` + `pylock.toml` and refuses to run if a root `requirements.txt` file is present.

---

## 5. Verification Summary

- **Unit, Selection & DO Lifecycle Tests:** `30 passed` (`.venv/bin/python -m pytest -v`), covering `DurableObjectSQLiteConnection`, rejection of raw transaction SQL, `transactionSync` exception rollback, additive `SCHEMA_VERSION = 2` v1->v2 migration preserving existing matches/rankings, `2,400` question integrity, 50-match 0-repeat selection, oldest-first recycling, and `tier_promoted` boundary accuracy.
- **Audio & Browser Lifecycle Verification (`tests/test_audio_lifecycle.py` & `tests/e2e_browser.py`):** Verified all **12/12** production audio cues (`menu`, `battle`, `win`, `loss`, `draw`, `match_found`, `countdown`, `answer_select`, `correct`, `wrong`, `time_up`, `tier_promotion`), including genuine server-reveal `sfx_wrong` and 15-second round expiry `sfx_time_up`, Music/SFX volume sliders and toggles, zero downloads while muted, `.mp3` fallback when `.ogg` fails, reduced-motion compatibility, tab visibility suppression, and reload recovery.
- **Public Cross-Domain Two-Browser Verification (`tests/verify_deployed.py`):**
  - Context A (`https://quiz.ujjwalraj.online`, desktop `1440x900`) & Context B (`https://quiz.feminismindia.com`, phone `390x844`) verified all 9 checks: `/api/health` (`question_count: 2400`), `/api/does-not-exist` 404 JSON, SPA deep links, private `backend/data/*.json` non-exposure, live `audio/ogg` + `audio/mpeg` static audio serving and 12/12 ready decoded cues, separate host-only `Secure; HttpOnly; SameSite=Lax` cookies, `403 ORIGIN_MISMATCH`, cross-domain friend room (`HW6QW7`), full 7-round duel with duplicate-retry idempotency, zero early answer leaks, and live `sfx_wrong` reveal trigger, identical rankings on both domains, mutual rematch with zero repeated prompts from Match 1, reload recovery, voluntary leave forfeit, cross-domain random queue pairing, mobile layout (`0px` horizontal overflow), mute settings, zero console/5xx errors, and **live redeployment persistence** (`969.20 KiB` gzipped Worker, `1365 ms` startup, Version `ed6a0494-2987-49f2-982e-1dc9d8c778af` deployed mid-match while active round & prior rankings recovered cleanly).

---

## 6. Capacity Limits, Schema Migrations & Rollback Caveats

- **Single Durable Object Limit:** All stateful API traffic funnels through one `quizarena-production` SQLite Durable Object (`~5 GB` total Free-tier account DO SQLite storage). This is an intentional single-coordinator design for a small demo so queues, friend rooms, and leaderboards share one transactional boundary; scaling to high concurrent traffic would require sharding matches/rooms per ID and decoupling global rankings.
- **Schema Migration Procedure:** Future schema changes must be **additive** (new tables, new nullable columns, or backward-compatible indexes) guarded by `SCHEMA_VERSION` increments inside `backend/db.py` and executed inside `ensure_schema` via `schema_migrations`.
- **Rollback Limitation:** Running `npx wrangler rollback <version-id>` reverts the Python Worker code bundle, **NOT** the SQLite database inside `quizarena-production`. Never ship destructive `DROP TABLE` / column-removal migrations alongside code that a rollback target still reads; deploy additive schema migrations first and destructive cleanup only after a version is permanent.
- **Audio Asset Bundle:** All **12/12** cues (`menu-theme`, `battle-theme`, `victory`, `defeat`, `draw`, `match-found`, `countdown`, `answer-select`, `correct-answer`, `incorrect-answer`, `time-expired`, `tier-promotion` in both `.ogg` and `.mp3`) are deployed in Workers Static Assets while raw `.wav` masters in `QuizArena-Audio-Masters/` remain excluded; see `docs/AUDIO_PRODUCTION_REPORT.md`.
