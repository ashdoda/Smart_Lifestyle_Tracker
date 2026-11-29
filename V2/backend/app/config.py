"""Where things live and the few numbers that are not in the database.

Every scoring number (green zone start, skipped value, free-miss window, edit window ...) lives in the database's
`settings` table (database/build_v2_db.py lists the defaults). Change it there, not here.
"""
import os
from datetime import date, datetime, timedelta
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
DATABASE_DIR = Path(os.environ.get("TRACKER_DATABASE_DIR", BACKEND_DIR.parent / "database"))

# SQLite file for the app (separate from the big research database). Create it with seed_demo.py.
DB_PATH = os.environ.get("TRACKER_DB", str(BACKEND_DIR / "app.db"))

# The scoring rules are shared with the database build, so there is one copy of them.
SCORING_PATH = Path(os.environ.get("TRACKER_SCORING", DATABASE_DIR / "scoring.py"))
SCHEMA_PATH = DATABASE_DIR / "schema.sql"
QUESTIONS_PATH = DATABASE_DIR / "questions_v2.csv"
BUILD_PATH = DATABASE_DIR / "build_v2_db.py"

# The admin view flags a patient after this many days below the green zone / without a check-in.
ALERT_AFTER_DAYS_BELOW = 3
ALERT_AFTER_DAYS_MISSED = 3

# For tests and demos: pretend it is this moment (ISO, e.g. 2026-11-10T10:00:00).
NOW_OVERRIDE = os.environ.get("TRACKER_NOW")


def now() -> datetime:
    return datetime.fromisoformat(NOW_OVERRIDE) if NOW_OVERRIDE else datetime.now()


def calendar_today() -> date:
    return now().date()


def checkin_today(day_start_hour: int = 4) -> date:
    """A check-in day runs from 4 AM to 4 AM, so at 2 AM it is still 'yesterday'."""
    return (now() - timedelta(hours=day_start_hour)).date()


# seed_demo.py writes the watch data onto real dates (365 days back to 35 days ahead), so the route returns what is stored.
# Optional: TRACKER_FITNESS_REPLAY=1 makes the route instead hand any requested day (even beyond the stored window) one of the
# patient's watch days, chosen the same way every time. Useful with a database whose watch data has run out.
FITNESS_REPLAY = os.environ.get("TRACKER_FITNESS_REPLAY", "0") == "1"


# ---------------------------------------------------------------- assistant chat (see chat.py)
# The audit trail lives in its OWN SQLite file. seed_demo.py --reset deletes it together with app.db, so every demo rebuild starts clean.
AUDIT_DB_PATH = os.environ.get("TRACKER_AUDIT_DB", str(BACKEND_DIR / "audit.db"))

# There is no provider login yet, so every audit row is stamped with this placeholder (or the X-Provider-Id header if one is sent).
PROVIDER_ID_PLACEHOLDER = os.environ.get("TRACKER_PROVIDER_ID", "unassigned-provider")

# Local model server (Ollama). To test another model, add it here or send "model" with a request. Names are what the front end shows.
OLLAMA_URL = os.environ.get("TRACKER_OLLAMA_URL", "http://127.0.0.1:11434")
CHAT_MODELS = {
    "gpt-oss": {"tag": "gpt-oss:20b", "think": "low"},   # "think" is only sent for models that support it
    "qwen": {"tag": "qwen2.5:7b"},
    "phi4-mini": {"tag": "phi4-mini"},
}
if os.environ.get("TRACKER_CHAT_MODELS"):                 # JSON, e.g. {"mine": {"tag": "llama3.2:3b"}}; replaces the list above
    import json as _json
    CHAT_MODELS = _json.loads(os.environ["TRACKER_CHAT_MODELS"])
CHAT_DEFAULT_MODEL = os.environ.get("TRACKER_CHAT_MODEL", "qwen")
CHAT_TEMPERATURE = float(os.environ.get("TRACKER_CHAT_TEMPERATURE", "0.2"))   # low = steadier summaries
CHAT_MAX_TOKENS = 1024
CHAT_NUM_CTX = 8192                  # context window. Ollama's default (~4k) would silently cut off the start of a long patient prompt
CHAT_TIMEOUT_S = 170                 # a cold model can take a while to load; the front end gives up at 180 s
CHAT_KEEP_ALIVE = "30m"              # how long Ollama keeps the model in memory after a request
CHAT_WARMUP = os.environ.get("TRACKER_CHAT_WARMUP", "1") == "1"   # load the default model when the backend starts
CHAT_HISTORY_TURNS = 20              # earlier messages accepted from the browser

# The summary looks at the last 30 finished check-in days.
CHAT_WINDOW_DAYS = 30
CHAT_MIN_DAYS = 7                    # scored days needed before a trend is reported (fewer = "not enough data")
CHAT_TREND_POINTS = 5.0              # change over the window (0-100 scale) needed to call it improved / declined
