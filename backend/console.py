"""The SQL editor: runs queries that a user wrote."""

import json
import logging
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from threading import BoundedSemaphore

import duckdb

from agent.sql_guard import validate_sql
from backend import query
from backend.charts import describe_result
from backend.config import MAX_ROWS, PROJECT_ROOT, TABLE_NAME

logger = logging.getLogger(__name__)

RUN_SECONDS = 10
EXPORT_SECONDS = 30
EXTRA_SECONDS = 10  # to start the worker, and for queries that ignore the time limit
QUEUE_SECONDS = 15

# Each query can use 1.5 GB, so only a few may run at the same time
_places = BoundedSemaphore(3)

# The worker gets only what Python needs to start. Above all, no AI key.
_SAFE_SETTINGS = {
    "PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "TMPDIR", "HOME", "USERPROFILE",
    "LANG", "LC_ALL", "TZ", "LD_LIBRARY_PATH",
}  # fmt: skip


class SqlProblem(Exception):
    """The query cannot be run. The message is for the person who wrote it."""


class ServerBusy(Exception):
    pass


def run_sql(dataset: dict, sql: str) -> dict:
    """Run a query and return the first rows with a chart suggestion."""
    _check(sql)

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        result, seconds = _work(dataset, sql, folder, RUN_SECONDS)

    described = describe_result(result, dataset, sql)

    # People who write SQL look for the names that they used
    for column in described["columns"]:
        column["label"] = column["name"]

    return {**described, "seconds": seconds, "version": dataset.get("version", "")}


def export_sql(dataset: dict, sql: str, folder: str) -> Path:
    """Run a query and write every row to a CSV file in this folder."""
    _check(sql)
    path = Path(folder) / "result.csv"
    _work(dataset, sql, folder, EXPORT_SECONDS, csv=str(path))
    return path


def _check(sql: str) -> None:
    is_valid, message = validate_sql(sql, dialect="duckdb", allowed_tables={TABLE_NAME})

    if is_valid:
        return

    # DuckDB explains a typing error better than the safety check does
    try:
        with duckdb.connect() as conn:
            statements = conn.extract_statements(sql)
    except duckdb.Error as error:
        raise SqlProblem(_plain(str(error))) from error

    if not statements:
        raise SqlProblem("Write a query first.")
    if message.startswith("Invalid SQL"):
        raise SqlProblem(
            "The safety check could not read this query. Try to write it in a simpler way."
        )
    if message.startswith("Only one"):
        raise SqlProblem("Run one query at a time. Remove the others, or put -- before them.")
    if message.startswith(("Table", "The table function")):
        raise SqlProblem(message)
    raise SqlProblem(
        "Only queries that start with SELECT or WITH can run here. They read the data "
        "and cannot change it."
    )


def _plain(message: str) -> str:
    """Remove the kind of error, which only repeats what the message says."""
    return re.sub(r"^(Parser|Binder|Catalog) Error: ", "", message).strip()


def _work(dataset: dict, sql: str, folder: str, seconds: int, csv: str | None = None):
    database = query.UPLOAD_DIR / f"{query.data_key(dataset)}.duckdb"

    if not database.exists():
        raise FileNotFoundError(database.name)

    job = {
        "database": str(database),
        "temp_directory": str(Path(folder) / "duckdb"),
        "sql": sql,
        "seconds": seconds,
        "max_rows": MAX_ROWS,
        "csv": csv,
    }
    settings = {key: value for key, value in os.environ.items() if key.upper() in _SAFE_SETTINGS}

    if not _places.acquire(timeout=QUEUE_SECONDS):
        raise ServerBusy

    started = time.perf_counter()

    try:
        done = subprocess.run(
            [sys.executable, "-m", "backend.sql_worker"],
            input=json.dumps(job).encode(),
            capture_output=True,
            cwd=PROJECT_ROOT,
            env={**settings, "PYTHONUTF8": "1", "PYTHONDONTWRITEBYTECODE": "1"},
            timeout=seconds + EXTRA_SECONDS,
            check=False,
        )
    except subprocess.TimeoutExpired as error:
        raise SqlProblem(_too_slow(seconds)) from error
    finally:
        _places.release()

    try:
        answer = json.loads(done.stdout)
    except ValueError as error:
        if not database.exists():
            raise FileNotFoundError(database.name) from error
        logger.warning("SQL worker ended with code %s: %s", done.returncode, done.stderr[-300:])
        raise SqlProblem(_too_big()) from error

    kind = answer.get("error")

    if kind == "query":
        raise SqlProblem(_plain(answer["message"]))
    if kind == "time":
        raise SqlProblem(_too_slow(seconds))
    if kind == "memory":
        raise SqlProblem(_too_big())
    if kind == "columns":
        raise SqlProblem("The result has too many columns. Choose the ones you need.")
    if kind == "size":
        raise SqlProblem("This result is larger than 100 MB. Choose fewer rows or columns.")

    return answer, round(time.perf_counter() - started, 2)


def _too_slow(seconds: int) -> str:
    return (
        f"The query was stopped after {seconds} seconds. Read fewer rows, or check that "
        "a JOIN has a condition."
    )


def _too_big() -> str:
    return "The query needs too much memory. Read fewer rows or columns."
