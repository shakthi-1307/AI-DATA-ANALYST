"""Turns database values into something JSON or a CSV file can hold.

The SQL worker imports this file, so it must stay small and free of settings.
"""

import math
import re
from datetime import date, datetime, timedelta
from decimal import Decimal

MAX_CELL_LENGTH = 300

# DuckDB may read one database file and nothing else
READ_ONLY_CONFIG = {
    "enable_external_access": "false",
    "memory_limit": "512MB",
    "max_temp_directory_size": "1GB",
    "threads": "2",
    "lock_configuration": "true",
}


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


def csv_value(value):
    """Keep Excel from running a text cell as a formula."""
    is_formula = isinstance(value, str) and re.match(r"[=@\t\r]|[+-](?![\d. ])", value)
    return f"'{value}" if is_formula else value


def column_kind(type_name: str) -> str:
    type_name = type_name.upper()

    if type_name.endswith("[]"):
        return "text"
    if type_name.startswith(("DATE", "TIMESTAMP")):
        return "date"
    if type_name.startswith(("DECIMAL", "DOUBLE", "FLOAT", "REAL")):
        return "number"
    if type_name.endswith("INT") or type_name in {"INTEGER", "BIGNUM"}:
        return "number"
    return "text"


def name_columns(description) -> list[dict]:
    """Return {name, kind} for every result column, with no name used twice."""
    columns, used = [], set()

    for item in description:
        name, number = item[0], 2
        while name in used:
            name = f"{item[0]}_{number}"
            number += 1
        used.add(name)
        columns.append({"name": name, "kind": column_kind(str(item[1]))})

    return columns
