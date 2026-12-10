# AKTU 3rd Semester CSE (AI & ML) — Syllabus Mapping & Demo Script

> **Honest Scope Note:** This document maps QuizArena's components to confirmed classroom foundations (HTML, CSS, JavaScript, Python, and C-style fundamentals) while clearly labeling Flask, HTTP APIs, networking, and SQLite persistence as **self-learned project extensions**. No faculty approval is claimed; this prototype is built to demonstrate to a TA/faculty mentor.

---

## 1. Classroom Foundations vs. Project Extensions

| Component in QuizArena | Confirmed Classroom Foundation | Project Extension Beyond Classroom |
|---|---|---|
| **UI Structure & Styling** (`frontend/index.html`, `frontend/css/*.css`) | Semantic HTML5 elements, CSS Flexbox/Grid, responsive media queries, accessibility attributes | CSS custom property tokens, Web Animations / CSS keyframes, `prefers-reduced-motion` |
| **Client Logic** (`frontend/js/*.js`) | JavaScript DOM manipulation, events, functions, arrays/objects, timers | ES Modules (`import`/`export`), History API client router, `fetch()` with `AbortController`, `requestAnimationFrame` |
| **Core Game Algorithms** (`backend/game.py`, `backend/questions.py`, `backend/rankings.py`) | Python functions, dictionaries, lists, loops, conditionals, integer arithmetic (`math.floor`), JSON parsing | Deterministic state machine, server-anchored timestamps, idempotent scoring invariants, injectable clock testing |
| **Web Server & Networking** (`backend/app.py`, `backend/routes.py`, `run.py`) | Basic request/response concept | Flask HTTP routing, JSON REST endpoints, `HttpOnly`/`SameSite` session cookies, CSRF header + `Origin` validation, LAN socket binding |
| **Database Persistence** (`backend/db.py`, `backend/schema.sql`) | File vs. structured data concepts | Embedded SQLite via `sqlite3`, relational foreign keys, indexes, `WAL` mode, `BEGIN IMMEDIATE` transactions |
| **Automated Testing** (`tests/*.py`) | Writing test cases and boundary checks | `pytest` integration tests with fake clock + Playwright browser automation |

---

## 2. Two-Player Live Demo Script (2–3 Minutes)

1. **Start the server** on the demo laptop:
   ```bash
   python run.py --host 0.0.0.0 --port 5000
   ```
   Show the terminal output (`120 questions loaded`, Local URL, LAN URL, `/api/health`).
2. **Verify health:** Open `http://127.0.0.1:5000/api/health` in a quick tab (shows `"status": "ok"`, `"question_count": 120`).
3. **Player 1 (Laptop browser):**
   - Open the **LAN URL** (e.g. `http://192.168.1.24:5000/`).
   - Enter nickname `Aarav`, select an avatar, click **Continue**.
   - Explain: *"No password is stored; the server issues a random `HttpOnly` guest cookie mapped to a SQLite player row."*
   - Select **Computer Science** -> **Friend challenge** -> **Create friend room**.
   - Show the 6-character code and **Copy invite link** button.
4. **Player 2 (Phone on same Wi-Fi, or second browser profile/Incognito window):**
   - Open the invite link or visit the LAN URL and enter the 6-character code.
   - Enter nickname `Diya`, click **Continue** — observe she lands directly in the waiting room.
5. **Play the 7-Question Duel:**
   - Both players click **I'm ready** -> 3-second shared countdown -> Question 1.
   - Point out:
     - Both devices show the exact same question, option order, and shared timer.
     - Selecting an answer locks it on the server (`Answer locked`) without revealing correctness until both players answer or 15s expires.
     - Both players see the green/red reveal, explanation, and live score update (`100` + up to `50` speed bonus).
6. **Results & Rankings:**
   - On Results, point out Win/Loss scores, Category XP (`+30 XP` winner / `+10 XP` loser), Bronze/Silver tier bar, and expandable **Answer review** rows with source citations.
   - Open **Rankings -> Computer Science** to show both players persisted in SQLite.
   - Optionally refresh the page or inspect **Explore** to show `"Bronze · 30 XP"` in Computer Science while all other 5 topics remain `"New topic"`.

---

## 3. Concise Viva Q&A

- **Q: Why is scoring calculated on the server instead of JavaScript?**
  **A:** If the browser computed points or received the correct answer before reveal, any user could inspect DevTools network payloads or modify JS to cheat. Our server withholds `correct_option`, `explanation`, and current-round score increases until the `reveal` phase.
- **Q: How do you prevent two players from getting different questions or double-submitting an answer?**
  **A:** When a match starts, the server samples 7 unique questions once and stores them with their shuffled `options_order` in `match_rounds`. `match_answers` has a composite `PRIMARY KEY (match_id, round_number, player_id)` inside a `BEGIN IMMEDIATE` SQLite transaction, so duplicate retries are idempotent and different second answers return `409 Conflict`.
- **Q: Why use 750 ms polling instead of WebSockets?**
  **A:** HTTP polling keeps the backend a simple synchronous Flask + SQLite app without async socket state or extra dependencies, while `requestAnimationFrame` keeps the visual countdown bar smooth at 60 fps between polls.
- **Q: What happens if a player refreshes or loses Wi-Fi mid-match?**
  **A:** Because match state, deadlines, and locked answers live in SQLite, refreshing restores the exact round and locked answer. If a player disconnects for more than the 20-second reconnect grace window, the server marks the match a forfeit with `0 XP`.
