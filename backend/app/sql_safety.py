"""Run SQL written by the AI model, safely.

Protections that work together (defence in depth):
1. A quick text check gives friendly messages (must start with SELECT or WITH).
2. The database is opened READ-ONLY, so even a bug elsewhere cannot change data.
3. An authorizer callback lets SQLite itself refuse anything except reading.
4. SQLite refuses to run more than one statement per call.
5. A row limit and a time limit stop huge or endless queries.
"""
import re
import sqlite3
import time
from pathlib import Path

from app.config import DB_PATH, MAX_ROWS, QUERY_TIMEOUT_SECONDS


class QueryError(Exception):
    """Base class. The message is written to be safe to show to the user."""


class UnsafeQueryError(QueryError):
    """The query tried to do more than read data."""


class QueryTimeoutError(QueryError):
    """The query ran for too long and was stopped."""


class QueryExecutionError(QueryError):
    """The query was allowed but failed (for example, a wrong column name)."""


# Official SQLite authorizer action codes (the same in every Python version).
SQLITE_READ = 20       # reading a column
SQLITE_SELECT = 21     # running a SELECT
SQLITE_FUNCTION = 31   # calling a function such as COUNT() or date()
SQLITE_RECURSIVE = 33  # recursive WITH queries

ALLOWED_ACTIONS = {SQLITE_READ, SQLITE_SELECT, SQLITE_FUNCTION, SQLITE_RECURSIVE}
BLOCKED_FUNCTIONS = {"load_extension"}


def _authorizer(action, arg1, arg2, db_name, source):
    """SQLite calls this before running each part of a query. Allow reads only."""
    if action not in ALLOWED_ACTIONS:
        return sqlite3.SQLITE_DENY
    if action == SQLITE_FUNCTION and (arg2 or "").lower() in BLOCKED_FUNCTIONS:
        return sqlite3.SQLITE_DENY
    return sqlite3.SQLITE_OK


_LEADING_COMMENT = re.compile(r"^\s*(--[^\n]*\n?|/\*.*?\*/)", re.DOTALL)
_STARTS_WITH_SELECT = re.compile(r"^(select|with)\b", re.IGNORECASE)


def _strip_leading_comments(sql):
    while True:
        match = _LEADING_COMMENT.match(sql)
        if not match:
            return sql.strip()
        sql = sql[match.end():]


def check_query_text(sql):
    """Friendly first check. The real protection is the read-only connection
    and the authorizer; this just gives clear messages early."""
    if not isinstance(sql, str) or not sql.strip():
        raise UnsafeQueryError("The query is empty.")
    if not _STARTS_WITH_SELECT.match(_strip_leading_comments(sql)):
        raise UnsafeQueryError("Only SELECT queries are allowed.")
    return sql.strip()


def _open_read_only(db_path):
    """Open the database so that writing is impossible."""
    uri = Path(db_path).resolve().as_uri() + "?mode=ro"
    try:
        conn = sqlite3.connect(uri, uri=True)
    except sqlite3.OperationalError as exc:
        raise QueryExecutionError("The database could not be opened.") from exc
    conn.execute("PRAGMA query_only = ON")  # second lock against writes
    conn.set_authorizer(_authorizer)        # set last: it blocks PRAGMA
    return conn


def run_safe_query(sql, db_path=DB_PATH, max_rows=MAX_ROWS,
                   timeout_seconds=QUERY_TIMEOUT_SECONDS):
    """Validate and run one SELECT query. Returns a dictionary:
    columns, rows, row_count, truncated (True if rows were cut), elapsed_ms."""
    sql = check_query_text(sql)
    conn = _open_read_only(db_path)

    deadline = time.monotonic() + timeout_seconds
    timed_out = False

    def stop_if_too_slow():
        # SQLite calls this every few thousand steps. Returning 1 stops the query.
        nonlocal timed_out
        if time.monotonic() > deadline:
            timed_out = True
            return 1
        return 0

    conn.set_progress_handler(stop_if_too_slow, 10_000)

    started = time.monotonic()
    try:
        cursor = conn.execute(sql)
        fetched = cursor.fetchmany(max_rows + 1)  # one extra row tells us if we cut
        columns = [item[0] for item in cursor.description] if cursor.description else []
    except (sqlite3.ProgrammingError, sqlite3.Warning) as exc:
        # Older Python versions raise Warning, newer ones raise ProgrammingError.
        if "one statement" in str(exc).lower():
            raise UnsafeQueryError("Only one SQL statement is allowed.") from exc
        raise QueryExecutionError(f"The query could not be run: {exc}") from exc
    except sqlite3.DatabaseError as exc:
        message = str(exc)
        if timed_out or "interrupted" in message.lower():
            raise QueryTimeoutError(
                f"The query took longer than {timeout_seconds} seconds and was stopped."
            ) from exc
        if "not authorized" in message.lower():
            raise UnsafeQueryError(
                "That query tries to do something that is not allowed. "
                "Only reading data is permitted."
            ) from exc
        raise QueryExecutionError(f"The database rejected the query: {message}") from exc
    finally:
        conn.close()

    truncated = len(fetched) > max_rows
    rows = [list(row) for row in fetched[:max_rows]]
    return {
        "columns": columns,
        "rows": rows,
        "row_count": len(rows),
        "truncated": truncated,
        "elapsed_ms": round((time.monotonic() - started) * 1000, 1),
    }