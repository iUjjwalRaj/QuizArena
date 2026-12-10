# Build QuizArena — Implementation and Design Brief

Preserved verbatim from the original project prompt for consistency across development.

## 1. Context, intent, and scope

Build **QuizArena**, an original browser-based trivia game inspired by the core experience of the discontinued QuizUp: choose a topic, compete against a friend or another waiting player, and earn separate progress and rankings in each topic.

This is for a third-semester AKTU CSE (AI & ML) student. The familiar technologies are HTML, CSS, JavaScript, C, and Python. Keep the code understandable enough to explain in a viva. The user has decided to build a concrete prototype and show it to the TA afterwards. Proceed with the small Python backend described here; do not block implementation waiting for faculty approval. Document Flask, networking, and SQLite honestly as extensions beyond the confirmed classroom topics.

The immediate target is a complete local/LAN demonstration, with real people connecting to one running server. Public internet hosting is a separate deployment step. Do not purchase services, publish the project, modify account settings, or require API keys. Provide deployment notes without claiming the app is already publicly hosted.

AI is used for development only. Gameplay uses a checked question bank and deterministic rules.

Required features:
- Six playable topics: Computer Science, World History, Geography, India, Japan, Russia.
- A persistent guest profile with a nickname and a small built-in avatar selection.
- Friend duels through a room code and invitation link.
- Random pairing with another real player waiting in the same topic.
- Seven-question timed matches, server-controlled scoring, and an answer review.
- Independent category XP, tiers, and leaderboards for every topic.
- Solo practice as an explicitly unranked option when nobody else is available.
- Responsive layouts, purposeful transitions, accessible interactions, and complete loading/error/reconnection states.

## 2. Stack and simplicity boundaries

- **Frontend:** semantic HTML5, CSS3, vanilla JavaScript ES modules.
- **Backend:** Python 3.11 or newer, Flask, small JSON HTTP endpoints.
- **Persistence:** SQLite through Python's built-in `sqlite3`; parameterized SQL and explicit transactions.
- **Live updates:** lightweight polling, normally every 750 ms while queuing, waiting in a room, or playing. Stop polling when it is unnecessary. Render the countdown smoothly between responses.
- **Testing:** focused Python tests; browser interaction via Playwright / browser automation as development-only tooling.
- Serve frontend and API from the same origin. No React/Next/Vue/TS/Tailwind/Bootstrap/Firebase/Supabase/ORM/Redis/Docker/WebSockets/JS build pipeline. No external CDN, remote font service, or external trivia API at runtime.

## 3. Authoritative rules & thresholds

- 7 questions per match, sampled without repetition from the chosen topic.
- Both players get the same questions in the same order and same option order.
- 3-second shared start countdown (`3000 ms`).
- 15 seconds per question (`15000 ms`).
- 1.5-second shared reveal interval (`1500 ms`).
- Correct answer: `100` base points + speed bonus `floor(50 * remaining_ms / 15000)` clamped to `0..50`.
- Wrong/unanswered: `0` points.
- Category XP: Winner `30`, Loser `10`, Draw `20`. Practice / Cancel / Forfeit: `0`.
- Tiers: Bronze `0-99`, Silver `100-249`, Gold `250-499`, Platinum `500+`.
- Queue heartbeat TTL: `10000 ms`, Room TTL: `600000 ms`, In-match reconnect grace: `20000 ms`.
