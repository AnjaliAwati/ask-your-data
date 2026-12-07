from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from app.sql_safety import (
    QueryError,
    QueryExecutionError,
    QueryTimeoutError,
    UnsafeQueryError,
    run_safe_query,
)

app = FastAPI(title="Ask Your Data")


class SqlRequest(BaseModel):
    """The JSON body we expect: {"sql": "SELECT ..."}"""
    sql: str = Field(max_length=5000)


# Each error type gets an HTTP status code and a short label for the frontend.
ERROR_INFO = {
    UnsafeQueryError: (400, "unsafe_query"),
    QueryTimeoutError: (408, "timeout"),
    QueryExecutionError: (400, "sql_error"),
}


@app.exception_handler(QueryError)
async def query_error_handler(request: Request, exc: QueryError):
    """Turn our safe-executor errors into clean JSON instead of a server crash."""
    status_code, error_type = ERROR_INFO.get(type(exc), (400, "query_error"))
    return JSONResponse(
        status_code=status_code,
        content={"error": {"type": error_type, "message": str(exc)}},
    )


@app.get("/health")
def health():
    """Simple check that the server is running."""
    return {"status": "ok"}


@app.post("/query")
def query(body: SqlRequest):
    """Run one SELECT query on the gym database and return the rows."""
    return run_safe_query(body.sql)