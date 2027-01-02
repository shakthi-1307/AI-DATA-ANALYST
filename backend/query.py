"""Runs SQL on one uploaded file, with no way to change it or read other files."""

from threading import Timer

import duckdb

from agent.sql_guard import validate_sql
from backend.config import MAX_ROWS, QUERY_TIMEOUT, TABLE_NAME, UPLOAD_DIR
from backend.values import READ_ONLY_CONFIG, clean_value, name_columns


class QueryError(Exception):
    """The query was refused or failed. The message can be sent to the AI."""

    def __init__(self, message: str, stage: str):
        super().__init__(message)
        self.stage = stage


def data_key(dataset: dict) -> str:
    """The name of the database file with the current data of a dataset.

    The upload itself is <id>.duckdb. Cleaned data is in <id>.<version>.duckdb.
    """
    version = dataset.get("version")
    return f"{dataset['id']}.{version}" if version else dataset["id"]


def open_dataset(dataset_id: str):
    db_path = UPLOAD_DIR / f"{dataset_id}.duckdb"

    if not db_path.exists():
        raise FileNotFoundError(dataset_id)

    return duckdb.connect(
        str(db_path),
        read_only=True,
        config=READ_ONLY_CONFIG,
    )


def shorten(value):
    """Round a number for the AI. 20.600858369098713 only wastes its attention."""
    if not isinstance(value, float):
        return value
    if value.is_integer():
        return int(value)
    return round(value, 2) if abs(value) >= 1 else float(f"{value:.3g}")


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

    columns = name_columns(described)
    names = [column["name"] for column in columns]

    return {
        "columns": columns,
        "rows": [
            {name: clean_value(value) for name, value in zip(names, row)}
            for row in rows[:max_rows]
        ],
        "truncated": len(rows) > max_rows,
    }
