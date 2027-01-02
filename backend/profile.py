"""Learns what each column means, using rules and SQL only (no AI)."""

import re

from backend.config import TABLE_NAME
from backend.ingest import quote
from backend.values import clean_value, column_kind

ID_WORDS = {
    "id", "ids", "uuid", "guid", "code", "sku", "zip", "zipcode", "pin", "pincode",
    "postcode", "postal", "phone", "mobile", "barcode", "isbn", "ean", "serial",
    "latitude", "longitude", "lat", "lon", "lng", "index", "sno",
}  # fmt: skip
PERSONAL_WORDS = {
    "email", "mail", "phone", "mobile", "telephone", "address", "passport", "aadhaar",
    "aadhar", "pan", "ssn", "dob", "birthdate", "password", "iban", "account",
}  # fmt: skip
PERSON_NAMES = {
    "name", "full_name", "first_name", "last_name", "surname", "customer_name",
    "employee_name", "customer", "contact_name", "patient_name", "student_name",
}  # fmt: skip
# Adding these up makes no sense, so they are averaged
AVERAGE_WORDS = {
    "price", "rate", "ratio", "percent", "percentage", "pct", "age", "score", "rating",
    "avg", "average", "mean", "median", "temperature", "temp", "gpa", "cgpa", "grade",
    "satisfaction", "experience", "tenure", "bmi", "height", "margin", "share", "index",
    "ctr", "cpc", "roi", "roas", "mrp", "speed", "humidity", "pressure", "marks",
    "salary", "ctc", "wage", "duration", "engagement", "performance", "level",
}  # fmt: skip


def words_of(name: str) -> set[str]:
    return set(name.lower().split("_"))


def is_personal(column: dict) -> bool:
    return bool(words_of(column["name"]) & PERSONAL_WORDS) or (
        column["name"] in PERSON_NAMES
    )


def profile_columns(conn, columns: list[dict]) -> tuple[int, int, list[dict]]:
    """Return the row count, the duplicate row count and a profile per column."""
    row_count = conn.execute(f"SELECT count(*) FROM {TABLE_NAME}").fetchone()[0]
    different = conn.execute(
        f"SELECT count(*) FROM (SELECT DISTINCT * FROM {TABLE_NAME})"
    ).fetchone()[0]
    types = {
        row[0]: str(row[1]) for row in conn.execute(f"DESCRIBE {TABLE_NAME}").fetchall()
    }

    return (
        row_count,
        row_count - different,
        [_profile(conn, column, types[column["name"]], row_count) for column in columns],
    )


def _profile(conn, column: dict, type_name: str, row_count: int) -> dict:
    name = quote(column["name"])
    kind = column_kind(type_name)
    filled, distinct, low, high = conn.execute(
        f"SELECT count({name}), count(DISTINCT {name}), min({name}), max({name}) "
        f"FROM {TABLE_NAME}"
    ).fetchone()
    words = words_of(column["name"])
    role = "text"
    aggregate = None

    if kind == "date":
        role = "date"
    elif kind == "number":
        whole = "INT" in type_name.upper()

        if words & ID_WORDS or (
            whole and words & {"no", "number", "num"} and distinct == filled > 10
        ):
            role = "id"
        elif whole and "year" in words and low is not None and 1900 <= low <= high <= 2200:
            role = "year"
        elif whole and distinct == 2 and (low, high) == (0, 1):
            role = "category"  # a yes/no flag
        else:
            role = "measure"
            average = words & AVERAGE_WORDS or column.get("unit") == "%"
            aggregate = "avg" if average else "sum"
    elif distinct:
        all_different = distinct == filled

        if words & ID_WORDS or (all_different and is_personal(column)):
            role = "id"
        elif all_different and filled > 50:
            role = "text"
        elif distinct <= 50 or (distinct <= 1000 and distinct <= 0.3 * filled):
            role = "category"

    profile = {
        "name": column["name"],
        "label": column["label"],
        "unit": column.get("unit"),
        "type": type_name,
        "kind": kind,
        "role": role,
        "aggregate": aggregate,
        "personal": is_personal(column),
        "formula": column.get("formula"),
        "missing": row_count - filled,
        "distinct": distinct,
        "min": clean_value(low) if kind != "text" else None,
        "max": clean_value(high) if kind != "text" else None,
        "mean": None,
        "top": [],
    }

    if kind == "number" and filled:
        profile["mean"] = clean_value(
            conn.execute(f"SELECT avg({name}) FROM {TABLE_NAME}").fetchone()[0]
        )

    if role == "category":
        profile["top"] = [
            {"value": clean_value(value), "count": count}
            for value, count in conn.execute(
                f"SELECT {name}, count(*) AS n FROM {TABLE_NAME} "
                f"WHERE {name} IS NOT NULL GROUP BY 1 ORDER BY n DESC, 1 LIMIT 20"
            ).fetchall()
        ]

    return profile


def describe_for_ai(dataset: dict) -> str:
    """Describe the columns in a few words each. Personal values are left out."""
    lines = []

    for position, column in enumerate(dataset["columns"]):
        line = f'- "{column["name"]}" {column["type"]}'

        if column["label"].lower().replace(" ", "_") != column["name"]:
            line += f" (header: {column['label'][:60]})"

        if column.get("formula"):
            line += f", calculated as {column['formula'][:120]}"

        # Very wide files would not fit, so later columns get a shorter line
        if position < 60:
            if column["unit"]:
                line += f", unit {column['unit']}"
            if column["personal"]:
                line += ", personal data (values hidden)"
            elif column["top"]:
                shown = column["top"][:12]
                values = ", ".join(str(item["value"])[:40] for item in shown)
                more = column["distinct"] - len(shown)
                line += f", values: {values}" + (f" and {more} more" if more > 0 else "")
            elif column["kind"] != "text" and column["min"] is not None:
                line += f", from {column['min']} to {column['max']}"
            elif column["distinct"]:
                line += f", {column['distinct']} different values"
            if column["missing"]:
                line += f", {column['missing']} missing"

        lines.append(line)

    return "\n".join(lines)


def readable(name: str) -> str:
    """total_sales -> Total sales"""
    text = re.sub(r"_+", " ", name).strip()
    text = re.sub(r"\b(id|roi|roas|ctr|cpc|sku|gst|avg|pct)\b", _short_word, text)
    return text[:1].upper() + text[1:]


def _short_word(match) -> str:
    return {"avg": "average", "pct": "%"}.get(match[0], match[0].upper())
