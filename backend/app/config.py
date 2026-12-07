from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DB_PATH = BASE_DIR / "data" / "gym.db"

MAX_ROWS = 200               # most rows we ever return to the user
QUERY_TIMEOUT_SECONDS = 2.0  # longest a query is allowed to run