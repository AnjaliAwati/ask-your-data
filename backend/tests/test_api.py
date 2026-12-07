import pytest
from fastapi.testclient import TestClient

from app.config import DB_PATH
from app.main import app

client = TestClient(app)

needs_db = pytest.mark.skipif(not DB_PATH.exists(), reason="gym.db not created yet")


def post_sql(sql):
    return client.post("/query", json={"sql": sql})


def test_health():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


@needs_db
def test_select_returns_rows():
    response = post_sql("SELECT COUNT(*) AS total FROM members")
    assert response.status_code == 200
    body = response.json()
    assert body["columns"] == ["total"]
    assert body["rows"] == [[120]]
    assert body["truncated"] is False


@needs_db
def test_large_result_is_truncated():
    response = post_sql("SELECT * FROM visits")
    body = response.json()
    assert response.status_code == 200
    assert body["row_count"] == 200
    assert body["truncated"] is True


@needs_db
def test_delete_is_rejected_and_data_is_safe():
    response = post_sql("DELETE FROM members")
    assert response.status_code == 400
    assert response.json()["error"]["type"] == "unsafe_query"
    assert "SELECT" in response.json()["error"]["message"]
    assert post_sql("SELECT COUNT(*) FROM members").json()["rows"] == [[120]]


@needs_db
def test_multiple_statements_rejected():
    response = post_sql("SELECT 1; DROP TABLE members")
    assert response.status_code == 400
    assert response.json()["error"]["type"] == "unsafe_query"


@needs_db
def test_wrong_column_gives_sql_error():
    response = post_sql("SELECT nope FROM members")
    assert response.status_code == 400
    error = response.json()["error"]
    assert error["type"] == "sql_error"
    assert "no such column" in error["message"]


def test_missing_sql_field_is_rejected():
    response = client.post("/query", json={})
    assert response.status_code == 422