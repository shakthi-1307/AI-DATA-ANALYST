"""Runs SQL on one uploaded file, with no way to change it or read other files."""

import math
from datetime import date, datetime, timedelta
from decimal import Decimal
from threading import Timer

import duckdb

from agent.sql_guard import validate_sql
from backend.config import MAX_ROWS, QUERY_TIMEOUT, TABLE_NAME, UPLOAD_DIR

MAX_CELL_LENGTH = 300


class QueryError(Exception):
    """The query was refused or failed. The message can be sent to the AI."""

    def __init__(self, message: str, stage: str):
        super().__init__(message)
        self.stage = stage


def open_dataset(dataset_id: str):
    db_path = UPLOAD_DIR / f"{dataset_id}.duckdb"

    if not db_path.exists():
        raise FileNotFoundError(dataset_id)

    return duckdb.connect(
        str(db_path),
        read_only=True,
        config={
            "enable_external_access": "false",
            "memory_limit": "512MB",
            "threads": "2",
            "lock_configuration": "true",
        },
    )


def clean_value(value):
    """Turn a database value into something JSON can hold."""
    if value is None or isinstance(value, (bool, int)):
        return value
    if isinstance(value, Decimal):
        value = float(value)
    if isinstance(value, float):
        # JSON has no NaN or infinity
        return value if math.isfinite(value) else None
    if isinstance(value, datetime):
        return value.isoformat(sep=" ", timespec="seconds")
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, timedelta):
        return str(value)

    text = str(value)
    return text if len(text) <= MAX_CELL_LENGTH else text[:MAX_CELL_LENGTH] + "…"


def shorten(value):
    """Round a number for the AI. 20.600858369098713 only wastes its attention."""
    if not isinstance(value, float):
        return value
    if value.is_integer():
        return int(value)
    return round(value, 2) if abs(value) >= 1 else float(f"{value:.3g}")


def column_kind(type_name: str) -> str:
    type_name = type_name.upper()

    if type_name.startswith(("DATE", "TIMESTAMP")):
        return "date"
    if type_name.startswith(("DECIMAL", "DOUBLE", "FLOAT", "REAL")):
        return "number"
    if type_name.endswith("INT") or type_name in {"INTEGER", "BIGNUM"}:
        return "number"
    return "text"


def run_query(dataset_id: str, sql: str, max_rows: int = MAX_ROWS) -> dict:
    """Check and run one SELECT. Returns columns, rows and a truncated flag."""
    is_valid, message = validate_sql(
        sql, dialect="duckdb", allowed_tables={TABLE_NAME}
    )

    if not is_valid:
        raise QueryError(message, "sql_validation")

    with open_dataset(dataset_id) as conn:
        # DuckDB has no timeout setting, so a timer stops slow queries
        timer = Timer(QUERY_TIMEOUT, conn.interrupt)
        timer.daemon = True
        timer.start()

        try:
            cursor = conn.execute(sql)
            described = cursor.description
            rows = cursor.fetchmany(max_rows + 1)
        except duckdb.InterruptException as error:
            raise QueryError(
                f"The query took longer than {QUERY_TIMEOUT} seconds.", "execution"
            ) from error
        except duckdb.Error as error:
            raise QueryError(str(error), "execution") from error
        finally:
            timer.cancel()

    columns, used = [], set()

    for item in described:
        name, number = item[0], 2
        while name in used:  # two result columns can share a name
            name = f"{item[0]}_{number}"
            number += 1
        used.add(name)
        columns.append({"name": name, "kind": column_kind(str(item[1]))})

    names = [column["name"] for column in columns]

    return {
        "columns": columns,
        "rows": [
            {name: clean_value(value) for name, value in zip(names, row)}
            for row in rows[:max_rows]
        ],
        "truncated": len(rows) > max_rows,
    }
