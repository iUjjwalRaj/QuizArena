# QuizArena

**QuizArena** is a browser-based, head-to-head topic trivia game inspired by the core QuizUp loop: pick a topic, challenge a friend with a room code or invite link (or queue for a random waiting opponent), answer seven timed questions, review every answer, and build separate XP, tiers, and rankings in each category.

---

## Key Features

- **Six Playable Topics:** Computer Science, World History, Geography, India, Japan, and Russia (120 checked questions on the server, 20 per topic).
- **Persistent Guest Identity:** Pick a nickname (2–20 characters) and built-in avatar; identity is stored via an `HttpOnly`, `SameSite=Lax` opaque session cookie mapped to SQLite. No passwords, emails, or external auth.
- **Friend Duels:** Create a 6-character room code or shareable invitation URL (`/?invite=CODE`). Both players mark Ready to start.
- **Random Matchmaking:** Topic-scoped waiting pool with 10-second heartbeat expiry and atomic pairing/cancellation.
- **Authoritative 7-Question Timed Matches:** 3-second countdown, 15 seconds per question, 1.5-second shared reveal, server-computed points (`100` base + up to `50` speed bonus), and a 7-question expandable answer review.
- **Mutual Rematch Consent & Independent Category XP:** Results screen supports real two-player rematch consent (`Rematch`, `Another Opponent`, `View Results`). Win `+30 XP`, Draw `+20 XP`, Loss `+10 XP`; Bronze (`0–99`), Silver (`100–249`), Gold (`250–499`), Platinum (`500+`). Solo practice, forfeits, and cancellations award `0 XP`.
- **Classic QuizUp 2.0 Presentation & Audio Architecture:** Recreates the classic QuizUp 2.0 `#000000` duel field, `#040707` results stage, coral `#F05557` browse header, charcoal topic/profile banners, and centralized Web Audio cue manager (`frontend/js/audio.js` + `frontend/assets/audio/manifest.json`). *Academic recreation only, not an official QuizUp service; licensed original audio files are not bundled and can be dropped into `frontend/assets/audio/`.*

---

## Setup & Run Instructions

### Prerequisites
- Python **3.11+** (verified on Python 3.13.9)

### macOS / Linux

```bash
cd /path/to/QuizArena
python3 -m venv .venv
source .venv/bin/activate
pip install .
python run.py
```

Or with `uv`:

```bash
uv sync
uv run python run.py
```

### Windows (PowerShell)

```powershell
cd C:\path\to\QuizArena
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install .
python run.py
```

Open `http://127.0.0.1:5000/` in your browser.

> **macOS iCloud Desktop note:** If `~/Desktop` is synced via iCloud Drive on macOS and Python reads inside `.venv` stall, create the virtual environment outside Desktop (e.g. `python3 -m venv ~/.venvs/quizarena && ln -s ~/.venvs/quizarena .venv`).

---

## Health Check, Initialization, and Reset

- **Health endpoint:** `GET http://127.0.0.1:5000/api/health` returns JSON with `status`, `storage`, `server_time_ms`, `poll_interval_ms`, `topic_count`, and `question_count`.
- **Idempotent database initialization (preserves existing scores):**
  ```bash
  python run.py --init-only
  ```
- **Destructive development reset (deletes and recreates SQLite DB):**
  ```bash
  python run.py --reset-db --yes
  ```

---

## Local & LAN Two-Player Demonstration

1. Start the server bound to all network interfaces:
   ```bash
   python run.py --host 0.0.0.0 --port 5000
   ```
2. `run.py` prints the machine's **LAN URL** (for example `http://192.168.1.24:5000/`).
3. **Important:** Both players must open the **same LAN URL** (`http://<host-lan-ip>:5000/`), **not** separate `localhost` addresses. An invite link uses the origin of the browser that created the room—if Player 1 opens `http://192.168.1.24:5000/`, the invite link will also point to `192.168.1.24:5000`.
4. **Testing two players on one computer:** Because ordinary tabs in the same browser share the `qa_session` cookie, use two separate browser profiles, one normal window + one Incognito/Private window, or two different browsers (e.g. Chrome + Safari/Firefox).

---

## Running Tests (Development)

Install development dependencies (`pytest`, `playwright`) or use `uv sync`:

```bash
pip install -r requirements-dev.txt
python -m pytest -v
```

Run the live two-player Playwright browser check (requires Google Chrome):

```bash
python tests/e2e_browser.py
```

Verify the live Cloudflare deployment across both custom domains:

```bash
python tests/verify_deployed.py
```

---

## Architecture & Viva Walkthrough

- `run.py` — CLI runner (`--host`, `--port`, `--init-only`, `--reset-db --yes`).
- `backend/config.py` — Centralized game rules, timing constants, tier thresholds, topics, and avatar IDs.
- `src/worker.py` & `backend/do_sqlite.py` — Cloudflare Python Worker (`Default`), SQLite-backed Durable Object (`QuizArenaState`), and `transactionSync` SQLite adapter.
- `wrangler.jsonc`, `pyproject.toml`, `pylock.toml`, `uv.lock`, `scripts/sync_worker_backend.py` — `pywrangler` packaging, Workers Static Assets, and Custom Domain triggers.
- `backend/schema.sql` & `backend/db.py` — SQLite schema (`players`, `sessions`, `queue_tickets`, `rooms`, `matches`, `match_participants`, `match_rounds`, `match_answers`, `category_stats`, `rematch_requests`, `player_question_history`, `schema_migrations`, `SCHEMA_VERSION = 2`) with `foreign_keys=ON`, `BEGIN IMMEDIATE` locally, and `transactionSync` in Durable Object mode.
- `backend/questions.py` & `backend/data/*.json` — Server-side 2,400-question bank (6 category files × 400), strict structural/difficulty validation, bounded anti-repetition + subtopic/difficulty selection, and non-leaking projections; validated by `scripts/validate_question_bank.py` (see [docs/QUESTION_BANK_REPORT.md](docs/QUESTION_BANK_REPORT.md)).
- `backend/game.py` — Authoritative match state machine (`countdown -> question_active -> reveal -> finished/canceled`), speed-bonus scoring, presence/grace sweeps, and idempotent XP finalization.
- `backend/matchmaking.py` — Topic queue pairing, heartbeat expiry, friend rooms, and atomic mode switching.
- `backend/rankings.py` — Category XP tier calculation and topic leaderboards.
- `backend/routes.py` & `backend/app.py` — JSON HTTP endpoints, SHA-256 hashed session cookies, CSRF header + origin check, and static SPA serving.
- `frontend/` — Semantic HTML5, CSS design tokens/motion (`tokens.css`, `app.css`, `motion.css`), and vanilla ES modules (`api.js`, `store.js`, `router.js`, `motion.js`, `components/`, `screens/`).

---

## Cloudflare Workers Deployment (Live)

QuizArena is also adapted for and deployed on Cloudflare Workers (Python Workers Flask WSGI + Workers Static Assets + one shared SQLite-backed Durable Object `quizarena-production`) at:

- `https://quiz.ujjwalraj.online`
- `https://quiz.feminismindia.com`

See [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) for architecture details, `pywrangler` commands, domain/cookie behavior, single-DO capacity limits, schema migration rules, and rollback limitations.

## Hosting & Timing Notes

- Flask's built-in server (`run.py`) is intended for **local and classroom LAN demonstrations only**; public internet hosting uses the Cloudflare Workers deployment documented in [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) (or another WSGI + persistent storage deployment with `QUIZARENA_HTTPS=1`).
- **Known timing limitation:** Because rounds run over HTTP polling (`750 ms`) and scoring uses server receipt time (`remaining_ms`), network latency between a client and server can slightly reduce the speed bonus on slow links.
- **Audio pack & rights status:** All **12/12** QuizArena cues (`.ogg` Opus primary + `.mp3` fallback) are `"ready"` in `frontend/assets/audio/manifest.json` (10 mastered via `scripts/process_audio_masters.py` plus 2 original synthesized SFX via `scripts/synthesize_remaining_sfx.py`). Raw `.wav` masters remain locally in `QuizArena-Audio-Masters/` (ignored by Git and Cloudflare deploy); see [docs/AUDIO_PRODUCTION_REPORT.md](docs/AUDIO_PRODUCTION_REPORT.md) for processing metrics and rights disclosure.
