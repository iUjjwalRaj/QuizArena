# QuizArena API & State-Machine Contract

All API routes are served from the same origin under `/api/`.

## 1. Security, Session & CSRF

- **Session Cookie:** `qa_session` (`HttpOnly`, `SameSite=Lax`, `Path=/`, `Max-Age=2592000` [30 days], `Secure` enabled when `QUIZARENA_HTTPS=1`). Token is `secrets.token_urlsafe(32)`; only its SHA-256 hex digest is stored in `sessions.token_hash`.
- **CSRF Protection:** All state-changing API requests (`POST`, `PATCH`, `PUT`, `DELETE`) must include header `X-QuizArena-Request: 1` and, when `Origin` or `Referer` is present, its host must match the request host.
- **Error Envelope:**
  ```json
  {
    "error": {
      "code": "ERROR_CODE",
      "message": "Human-readable explanation.",
      "details": {}
    }
  }
  ```

## 2. Game Constants & State Machine

- `QUESTIONS_PER_MATCH = 7`
- `COUNTDOWN_MS = 3000`
- `QUESTION_DURATION_MS = 15000`
- `REVEAL_DURATION_MS = 1500`
- `POLL_INTERVAL_MS = 750`
- `QUEUE_HEARTBEAT_TTL_MS = 10000`
- `ROOM_TTL_MS = 600000` (10 minutes)
- `MATCH_RECONNECT_GRACE_MS = 20000` (20 seconds)
- `PRACTICE_IDLE_TTL_MS = 120000` (2 minutes)

### Match Phases (`status`)
1. `countdown`: 3,000 ms before Round 1 starts.
2. `question_active`: Round `1..7`, 15,000 ms deadline. Accepts one answer per player. Advances immediately to `reveal` when all participants answer (`revealed_at_ms = max(received_at_ms)`), or at `deadline_ms`.
3. `reveal`: 1,500 ms shared review of the current round. Advances to `question_active(round + 1)` or `finished` after round 7.
4. `finished`: Terminal. Either normal completion (`end_reason = "completed"`), or forfeit (`end_reason = "forfeit"` or `"leave"`).
5. `canceled`: Terminal. Zero XP awarded (`end_reason = "both_absent"`, `"server_restart"`, or `"canceled"`).

### Anti-Leak Rule
During `question_active` of round `R`:
- Each participant's `score` reflects **only** `round_number < R`.
- `correct_option`, `explanation`, `is_correct`, `points_awarded`, and the opponent's `selected_option` are **withheld** (`null` / omitted).
- Only `my_answer_locked` (`boolean`), `my_selected_option` (player's own choice), and `opponent_answered` (`boolean`) are returned.

## 3. Endpoints

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/health` | Health check (`status`, `server_time_ms`, `question_count`) |
| `GET` | `/api/session` | Restore current guest session, active activity (`active_match_id`, `active_room_code`, `active_queue_topic`), and category stats |
| `POST` | `/api/session/setup` | Create guest player & set `qa_session` cookie (`nickname`, `avatar_id`) |
| `PATCH` | `/api/session/profile` | Update `nickname` and/or `avatar_id` for current guest |
| `GET` | `/api/topics` | List all 6 topics with current player's XP, tier, and progress |
| `GET` | `/api/rankings/<topic_id>` | Leaderboard for one topic (`completed_matches > 0` only) |
| `POST` | `/api/queue/join` | Join random queue for `topic_id`; atomically releases prior waiting activity and pairs if an opponent is waiting |
| `GET` | `/api/queue/status` | Heartbeat + check if paired or still searching |
| `POST` | `/api/queue/cancel` | Atomically cancel waiting ticket; if already paired, returns `{status: "matched", match_id}` |
| `POST` | `/api/rooms` | Create a friend room for `topic_id`; returns 6-char `code` and `invite_path` |
| `POST` | `/api/rooms/<code>/join` | Join existing friend room (`ROOM_NOT_FOUND`, `ROOM_EXPIRED`, `ROOM_FULL`, `ROOM_SELF_JOIN`, `ROOM_ALREADY_STARTED`) |
| `GET` | `/api/rooms/<code>` | Poll room state (`code`, `topic`, `host`, `guest`, `status`, `match_id`, `expires_at_ms`) |
| `POST` | `/api/rooms/<code>/ready` | Toggle `ready` (`boolean`); starts match atomically when both slots present and ready |
| `POST` | `/api/rooms/<code>/leave` | Leave waiting room (guest leaves slot; host cancels room) |
| `POST` | `/api/practice` | Start a 7-question unranked solo practice match (`topic_id`) |
| `GET` | `/api/matches/<match_id>` | Poll authoritative match state (advances elapsed phases/presence first) |
| `POST` | `/api/matches/<match_id>/answer` | Submit `{round_number, selected_option, request_id}` |
| `POST` | `/api/matches/<match_id>/leave` | Voluntarily forfeit/leave an active match |
| `GET` | `/api/matches/<match_id>/results` | Retrieve finalized match results, opponent tier progress, and 7-question answer review |
| `GET` | `/api/matches/<match_id>/rematch` | Poll live mutual two-player rematch consent status |
| `POST` | `/api/matches/<match_id>/rematch` | Send rematch action (`request`, `accept`, `decline`, `cancel`) |
