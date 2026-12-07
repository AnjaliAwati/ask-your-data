import sqlite3

import pytest

from app.config import DB_PATH
from app.sql_safety import (
    QueryExecutionError,
    QueryTimeoutError,
    UnsafeQueryError,
    _open_read_only,
    run_safe_query,
)


@pytest.fixture
def small_db(tmp_path):
    """A tiny throwaway database with 500 rows, so tests never touch gym.db."""
    path = tmp_path / "small.db"
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE members (member_id INTEGER PRIMARY KEY, name TEXT)")
    conn.executemany(
        "INSERT INTO members (name) VALUES (?)", [(f"person{i}",) for i in range(500)]
    )
    conn.commit()
    conn.close()
    return path


def count_rows(path):
    conn = sqlite3.connect(path)
    count = conn.execute("SELECT COUNT(*) FROM members").fetchone()[0]
    conn.close()
    return count


# ---- Things that should work ----

def test_simple_select(small_db):
    result = run_safe_query("SELECT name FROM members WHERE member_id = 1", db_path=small_db)
    assert result["columns"] == ["name"]
    assert result["rows"] == [["person0"]]
    assert result["truncated"] is False


def test_select_with_cte(small_db):
    sql = "WITH few AS (SELECT * FROM members WHERE member_id <= 3) SELECT COUNT(*) FROM few"
    assert run_safe_query(sql, db_path=small_db)["rows"] == [[3]]


def test_trailing_semicolon_and_leading_comment(small_db):
    sql = "-- count everyone\nSELECT COUNT(*) FROM members;"
    assert run_safe_query(sql, db_path=small_db)["rows"] == [[500]]


# ---- Things that must be blocked ----

@pytest.mark.parametrize("sql", [
    "INSERT INTO members (name) VALUES ('x')",
    "UPDATE members SET name = 'x'",
    "DELETE FROM members",
    "DROP TABLE members",
    "ALTER TABLE members ADD COLUMN extra TEXT",
    "CREATE TABLE other (a INTEGER)",
    "PRAGMA table_info(members)",
    "ATTACH DATABASE ':memory:' AS other",
    "",
    "   ",
])
def test_non_select_is_blocked(small_db, sql):
    with pytest.raises(UnsafeQueryError):
        run_safe_query(sql, db_path=small_db)
    assert count_rows(small_db) == 500


def test_multiple_statements_blocked(small_db):
    with pytest.raises(UnsafeQueryError):
        run_safe_query("SELECT 1; DROP TABLE members", db_path=small_db)
    assert count_rows(small_db) == 500


def test_write_hidden_inside_with_is_blocked(small_db):
    # Starts with WITH so it passes the text check; the authorizer must stop it.
    with pytest.raises(UnsafeQueryError):
        run_safe_query("WITH x AS (SELECT 1) DELETE FROM members", db_path=small_db)
    assert count_rows(small_db) == 500


def test_load_extension_function_blocked(small_db):
    with pytest.raises(UnsafeQueryError):
        run_safe_query("SELECT load_extension('anything')", db_path=small_db)


def test_connection_itself_is_read_only(small_db):
    # Remove the authorizer on purpose: the read-only connection must still refuse.
    conn = _open_read_only(small_db)
    conn.set_authorizer(None)
    with pytest.raises(sqlite3.OperationalError):
        conn.execute("INSERT INTO members (name) VALUES ('x')")
    conn.close()
    assert count_rows(small_db) == 500


# ---- Limits and errors ----

def test_row_limit_cuts_results(small_db):
    result = run_safe_query("SELECT * FROM members", db_path=small_db, max_rows=10)
    assert result["row_count"] == 10
    assert result["truncated"] is True


def test_row_limit_not_reached(small_db):
    result = run_safe_query("SELECT * FROM members", db_path=small_db, max_rows=1000)
    assert result["row_count"] == 500
    assert result["truncated"] is False


def test_timeout_stops_endless_query(small_db):
    endless = (
        "WITH RECURSIVE c(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM c WHERE x < 1000000000) "
        "SELECT COUNT(*) FROM c"
    )
    with pytest.raises(QueryTimeoutError):
        run_safe_query(endless, db_path=small_db, timeout_seconds=0.5)


def test_wrong_column_gives_clear_error(small_db):
    with pytest.raises(QueryExecutionError) as error:
        run_safe_query("SELECT nope FROM members", db_path=small_db)
    assert "no such column" in str(error.value)


def test_missing_database_is_not_created(tmp_path):
    missing = tmp_path / "missing.db"
    with pytest.raises(QueryExecutionError):
        run_safe_query("SELECT 1", db_path=missing)
    assert not missing.exists()


# ---- The real gym database (run scripts/seed_db.py first) ----

@pytest.mark.skipif(not DB_PATH.exists(), reason="gym.db not created yet")
def test_real_database_member_count():
    assert run_safe_query("SELECT COUNT(*) FROM members")["rows"] == [[120]]