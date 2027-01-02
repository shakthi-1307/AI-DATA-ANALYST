"""Runs one query that a user wrote, in a process of its own.

DuckDB's memory limit does not cover everything: repeat('x', 100000000) for a few
rows takes gigabytes. Here such a query can only end this process, not the app.
The app starts it, sends the job as JSON and reads the answer as JSON.
"""

import csv
import json
import os
import sys
from threading import Timer

import duckdb

from backend.values import READ_ONLY_CONFIG, clean_value, csv_value, name_columns

MEMORY_LIMIT = 1536 * 1024 * 1024
MAX_COLUMNS = 400
MAX_ANSWER_SIZE = 4_000_000  # characters, which is plenty for 500 rows
MAX_CSV_SIZE = 100 * 1024 * 1024
LARGEST_JS_NUMBER = 2**53 - 1


class TooBig(Exception):
    pass


def limit_memory() -> None:
    try:
        import resource

        resource.setrlimit(resource.RLIMIT_AS, (MEMORY_LIMIT, MEMORY_LIMIT))
    except (ImportError, ValueError, OSError):
        pass  # Windows has no such limit. The time limit still works there.


def read_rows(cursor, columns: list[dict], max_rows: int) -> dict:
    names = [column["name"] for column in columns]
    rows, size, truncated = [], 0, False

    # One at a time, so that a few huge values are never in memory together
    while row := cursor.fetchone():
        if len(rows) == max_rows or size > MAX_ANSWER_SIZE:
            truncated = True
            break
        row = [clean_value(value) for value in row]
        size += sum(len(str(value)) for value in row)
        rows.append(row)

    # Browsers round larger whole numbers, so these are sent as text
    for position, column in enumerate(columns):
        if any(
            isinstance(row[position], int) and abs(row[position]) > LARGEST_JS_NUMBER
            for row in rows
        ):
            column["kind"] = "text"
            for row in rows:
                row[position] = None if row[position] is None else str(row[position])

    return {
        "columns": columns,
        "rows": [dict(zip(names, row)) for row in rows],
        "truncated": truncated,
    }


def write_csv(cursor, columns: list[dict], path: str) -> dict:
    count = 0

    # The mark at the start tells Excel that the file is UTF-8
    with open(path, "w", encoding="utf-8-sig", newline="", errors="replace") as file:
        writer = csv.writer(file)
        writer.writerow([csv_value(column["name"]) for column in columns])

        while rows := cursor.fetchmany(1000):
            writer.writerows([[csv_value(value) for value in row] for row in rows])
            count += len(rows)
            if file.tell() > MAX_CSV_SIZE:
                raise TooBig

    return {"rows": count}


def run(job: dict) -> dict:
    config = {**READ_ONLY_CONFIG, "temp_directory": job["temp_directory"]}

    with duckdb.connect(job["database"], read_only=True, config=config) as conn:
        timer = Timer(job["seconds"], conn.interrupt)
        timer.daemon = True
        timer.start()

        try:
            cursor = conn.execute(job["sql"])
            columns = name_columns(cursor.description)

            if len(columns) > MAX_COLUMNS:
                return {"error": "columns"}
            if job.get("csv"):
                return write_csv(cursor, columns, job["csv"])
            return read_rows(cursor, columns, job["max_rows"])
        except duckdb.InterruptException:
            return {"error": "time"}
        except (MemoryError, duckdb.OutOfMemoryException):
            return {"error": "memory"}
        except TooBig:
            return {"error": "size"}
        except duckdb.Error as error:
            return {"error": "query", "message": str(error)}
        finally:
            timer.cancel()


def main() -> None:
    job = json.loads(sys.stdin.buffer.read())
    limit_memory()
    sys.stdout.buffer.write(json.dumps(run(job)).encode())
    sys.stdout.flush()
    os._exit(0)  # no waiting for threads


if __name__ == "__main__":
    main()
