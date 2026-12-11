"""Centralized game rules, timing constants, topics, avatars, and tiers."""

from __future__ import annotations

QUESTIONS_PER_MATCH = 7
QUESTION_HISTORY_WINDOW = 450

# Timing (milliseconds)
COUNTDOWN_MS = 3000
QUESTION_DURATION_MS = 15000
REVEAL_DURATION_MS = 1500
POLL_INTERVAL_MS = 750

# Presence & expiry TTLs (milliseconds)
QUEUE_HEARTBEAT_TTL_MS = 10000
ROOM_TTL_MS = 600000  # 10 minutes
MATCH_RECONNECT_GRACE_MS = 20000  # 20 seconds
PRACTICE_IDLE_TTL_MS = 120000  # 2 minutes
REMATCH_TTL_MS = 60000  # 60 seconds

# Scoring
BASE_CORRECT_POINTS = 100
MAX_SPEED_BONUS = 50

# Category XP awards
XP_WIN = 30
XP_LOSS = 10
XP_DRAW = 20
XP_NON_COMPLETED = 0

# Session & validation
SESSION_COOKIE_NAME = "qa_session"
SESSION_TTL_SECONDS = 30 * 24 * 3600  # 30 days
NICKNAME_MIN_LEN = 2
NICKNAME_MAX_LEN = 20
ROOM_CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
ROOM_CODE_LENGTH = 6

# Tier thresholds (inclusive minimum XP)
TIERS = (
    {"id": "bronze", "name": "Bronze", "min_xp": 0, "next_xp": 100},
    {"id": "silver", "name": "Silver", "min_xp": 100, "next_xp": 250},
    {"id": "gold", "name": "Gold", "min_xp": 250, "next_xp": 500},
    {"id": "platinum", "name": "Platinum", "min_xp": 500, "next_xp": None},
)

AVATARS = (
    {"id": "compass", "label": "Compass"},
    {"id": "owl", "label": "Owl"},
    {"id": "fox", "label": "Fox"},
    {"id": "bolt", "label": "Spark"},
    {"id": "crest", "label": "Crest"},
    {"id": "lotus", "label": "Lotus"},
    {"id": "prism", "label": "Prism"},
    {"id": "wave", "label": "Wave"},
)

AVATAR_IDS = frozenset(item["id"] for item in AVATARS)

TOPICS = (
    {
        "id": "computer-science",
        "name": "Computer Science",
        "short_label": "Computer Science",
        "description": "Algorithms, data structures, systems, networking, and programming fundamentals.",
        "accent": "#2A7B88",
    },
    {
        "id": "world-history",
        "name": "World History",
        "short_label": "World History",
        "description": "Civilizations, turning points, treaties, inventions, and global historical movements.",
        "accent": "#A36A3E",
    },
    {
        "id": "geography",
        "name": "Geography",
        "short_label": "Geography",
        "description": "Continents, rivers, mountain ranges, climates, borders, and Earth landmarks.",
        "accent": "#2F7D5D",
    },
    {
        "id": "india",
        "name": "India",
        "short_label": "India",
        "description": "A balanced mix of Indian history, geography, heritage, science, and culture.",
        "accent": "#C26B3B",
    },
    {
        "id": "japan",
        "name": "Japan",
        "short_label": "Japan",
        "description": "Japanese history, islands, traditions, architecture, and cultural milestones.",
        "accent": "#B55464",
    },
    {
        "id": "russia",
        "name": "Russia",
        "short_label": "Russia",
        "description": "Russian history, vast geography, literature, spaceflight, and cultural landmarks.",
        "accent": "#4D648D",
    },
)

TOPICS_BY_ID = {topic["id"]: topic for topic in TOPICS}
TOPIC_IDS = tuple(topic["id"] for topic in TOPICS)

ACTIVE_MATCH_STATUSES = ("countdown", "question_active", "reveal")
TERMINAL_MATCH_STATUSES = ("finished", "canceled")
