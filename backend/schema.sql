-- QuizArena SQLite schema
-- Enforced with PRAGMA foreign_keys = ON per connection.

CREATE TABLE IF NOT EXISTS players (
    id TEXT PRIMARY KEY,
    nickname TEXT NOT NULL,
    avatar_id TEXT NOT NULL,
    created_at_ms INTEGER NOT NULL,
    updated_at_ms INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,
    player_id TEXT NOT NULL REFERENCES players(id) ON DELETE CASCADE,
    created_at_ms INTEGER NOT NULL,
    expires_at_ms INTEGER NOT NULL,
    last_seen_ms INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_sessions_player_id ON sessions(player_id);

CREATE TABLE IF NOT EXISTS queue_tickets (
    id TEXT PRIMARY KEY,
    player_id TEXT NOT NULL UNIQUE REFERENCES players(id) ON DELETE CASCADE,
    topic_id TEXT NOT NULL,
    created_at_ms INTEGER NOT NULL,
    last_heartbeat_ms INTEGER NOT NULL,
    expires_at_ms INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_queue_topic_created ON queue_tickets(topic_id, created_at_ms);

CREATE TABLE IF NOT EXISTS rooms (
    code TEXT PRIMARY KEY,
    topic_id TEXT NOT NULL,
    host_player_id TEXT NOT NULL REFERENCES players(id) ON DELETE CASCADE,
    guest_player_id TEXT REFERENCES players(id) ON DELETE SET NULL,
    host_ready INTEGER NOT NULL DEFAULT 0 CHECK (host_ready IN (0, 1)),
    guest_ready INTEGER NOT NULL DEFAULT 0 CHECK (guest_ready IN (0, 1)),
    status TEXT NOT NULL CHECK (status IN ('waiting', 'started', 'canceled', 'expired')),
    match_id TEXT,
    created_at_ms INTEGER NOT NULL,
    updated_at_ms INTEGER NOT NULL,
    expires_at_ms INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_rooms_status_expires ON rooms(status, expires_at_ms);
CREATE INDEX IF NOT EXISTS idx_rooms_host ON rooms(host_player_id);
CREATE INDEX IF NOT EXISTS idx_rooms_guest ON rooms(guest_player_id);

CREATE TABLE IF NOT EXISTS matches (
    id TEXT PRIMARY KEY,
    topic_id TEXT NOT NULL,
    mode TEXT NOT NULL CHECK (mode IN ('random', 'friend', 'practice')),
    room_code TEXT,
    status TEXT NOT NULL CHECK (status IN ('countdown', 'question_active', 'reveal', 'finished', 'canceled')),
    end_reason TEXT,
    winner_player_id TEXT REFERENCES players(id) ON DELETE SET NULL,
    current_round INTEGER NOT NULL DEFAULT 1,
    phase_started_at_ms INTEGER NOT NULL,
    phase_deadline_ms INTEGER NOT NULL,
    state_version INTEGER NOT NULL DEFAULT 1,
    xp_awarded INTEGER NOT NULL DEFAULT 0 CHECK (xp_awarded IN (0, 1)),
    created_at_ms INTEGER NOT NULL,
    finished_at_ms INTEGER
);

CREATE INDEX IF NOT EXISTS idx_matches_status ON matches(status);

CREATE TABLE IF NOT EXISTS match_participants (
    match_id TEXT NOT NULL REFERENCES matches(id) ON DELETE CASCADE,
    player_id TEXT NOT NULL REFERENCES players(id) ON DELETE CASCADE,
    slot INTEGER NOT NULL CHECK (slot IN (1, 2)),
    nickname_snapshot TEXT NOT NULL,
    avatar_snapshot TEXT NOT NULL,
    score INTEGER NOT NULL DEFAULT 0,
    connected INTEGER NOT NULL DEFAULT 1 CHECK (connected IN (0, 1)),
    left_at_ms INTEGER,
    last_seen_ms INTEGER NOT NULL,
    xp_earned INTEGER NOT NULL DEFAULT 0,
    result TEXT,
    PRIMARY KEY (match_id, player_id),
    UNIQUE (match_id, slot)
);

CREATE INDEX IF NOT EXISTS idx_match_participants_player ON match_participants(player_id, match_id);

CREATE TABLE IF NOT EXISTS match_rounds (
    match_id TEXT NOT NULL REFERENCES matches(id) ON DELETE CASCADE,
    round_number INTEGER NOT NULL CHECK (round_number >= 1 AND round_number <= 7),
    question_id TEXT NOT NULL,
    options_order_json TEXT NOT NULL,
    started_at_ms INTEGER,
    deadline_ms INTEGER,
    revealed_at_ms INTEGER,
    PRIMARY KEY (match_id, round_number)
);

CREATE TABLE IF NOT EXISTS match_answers (
    match_id TEXT NOT NULL REFERENCES matches(id) ON DELETE CASCADE,
    round_number INTEGER NOT NULL CHECK (round_number >= 1 AND round_number <= 7),
    player_id TEXT NOT NULL REFERENCES players(id) ON DELETE CASCADE,
    selected_option INTEGER NOT NULL CHECK (selected_option >= 0 AND selected_option <= 3),
    request_id TEXT,
    received_at_ms INTEGER NOT NULL,
    is_correct INTEGER NOT NULL CHECK (is_correct IN (0, 1)),
    points_awarded INTEGER NOT NULL CHECK (points_awarded >= 0),
    PRIMARY KEY (match_id, round_number, player_id)
);

CREATE TABLE IF NOT EXISTS category_stats (
    player_id TEXT NOT NULL REFERENCES players(id) ON DELETE CASCADE,
    topic_id TEXT NOT NULL,
    xp INTEGER NOT NULL DEFAULT 0,
    wins INTEGER NOT NULL DEFAULT 0,
    losses INTEGER NOT NULL DEFAULT 0,
    draws INTEGER NOT NULL DEFAULT 0,
    completed_matches INTEGER NOT NULL DEFAULT 0,
    first_completed_at_ms INTEGER,
    updated_at_ms INTEGER NOT NULL,
    PRIMARY KEY (player_id, topic_id)
);

CREATE INDEX IF NOT EXISTS idx_category_stats_rank
    ON category_stats(topic_id, xp DESC, wins DESC, first_completed_at_ms ASC, player_id ASC);

CREATE TABLE IF NOT EXISTS rematch_requests (
    previous_match_id TEXT PRIMARY KEY REFERENCES matches(id) ON DELETE CASCADE,
    topic_id TEXT NOT NULL,
    requester_player_id TEXT NOT NULL REFERENCES players(id) ON DELETE CASCADE,
    opponent_player_id TEXT NOT NULL REFERENCES players(id) ON DELETE CASCADE,
    status TEXT NOT NULL CHECK (status IN ('pending', 'accepted', 'declined', 'canceled', 'expired')),
    new_match_id TEXT REFERENCES matches(id) ON DELETE SET NULL,
    created_at_ms INTEGER NOT NULL,
    updated_at_ms INTEGER NOT NULL,
    expires_at_ms INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_rematch_new_match ON rematch_requests(new_match_id);

CREATE TABLE IF NOT EXISTS player_question_history (
    player_id TEXT NOT NULL REFERENCES players(id) ON DELETE CASCADE,
    topic_id TEXT NOT NULL,
    question_id TEXT NOT NULL,
    times_seen INTEGER NOT NULL DEFAULT 1,
    last_seen_ms INTEGER NOT NULL,
    PRIMARY KEY (player_id, topic_id, question_id)
);

CREATE INDEX IF NOT EXISTS idx_pqh_player_topic_recent
    ON player_question_history(player_id, topic_id, last_seen_ms DESC);

CREATE TABLE IF NOT EXISTS schema_migrations (
    version INTEGER PRIMARY KEY,
    applied_at_ms INTEGER NOT NULL
);
