"""Chooses a chart for a query result. The rules are plain code, not AI."""

import re

import sqlglot
from sqlglot import exp

from backend.profile import readable

TIME_NAME = re.compile(r"(^|_)(date|day|week|month|quarter|year|period|time|hour)(_|$)")
TIME_TEXT = re.compile(r"^\d{4}([-/ ]?(Q[1-4]|W?\d{1,2}))?([-/]\d{1,2})?$", re.I)
COUNT_NAME = re.compile(r"(^|_)(count|counts|n|rows|num)(_|$)")
MAX_LINES = 5


def describe_result(result: dict, dataset: dict, sql: str) -> dict:
    """Add labels, units, the SQL and a chart suggestion to a query result."""
    known = {column["name"]: column for column in dataset["columns"]}
    units = _find_units(sql, known)
    columns = []

    for column in result["columns"]:
        source = known.get(column["name"])
        columns.append(
            {
                **column,
                "label": source["label"] if source else readable(column["name"]),
                "unit": units.get(column["name"]) if column["kind"] == "number" else None,
            }
        )

    return {
        "columns": columns,
        "rows": result["rows"],
        "truncated": result["truncated"],
        "sql": sql,
        "chart": choose_chart(columns, result["rows"]),
    }


def _find_units(sql: str, known: dict) -> dict:
    """SUM(price) keeps the unit of price. A count or a ratio has no unit."""
    units = {}

    try:
        tree = sqlglot.parse_one(sql, read="duckdb")
    except sqlglot.errors.SqlglotError:
        return units

    selects = list(tree.find_all(exp.Select))

    # SELECT * keeps every column as it is, unless the query reuses the name
    if any(item.is_star for select in selects for item in select.expressions):
        made = {item.alias for select in selects for item in select.expressions if item.alias}
        units = {
            name: column["unit"]
            for name, column in known.items()
            if column["unit"] and name not in made
        }

    # Look at inner queries first, so their units reach the outer query
    for select in reversed(selects):
        for item in select.expressions:
            name = item.alias_or_name

            if name.lower().endswith(("_pct", "_percent", "_percentage")):
                units[name] = "%"
                continue

            body = item.unalias()
            found = set()

            for column in body.find_all(exp.Column):
                source = known.get(column.name)
                unit = units.get(column.name) or (source["unit"] if source else None)
                if unit:
                    found.add(unit)

            if len(found) == 1 and not body.find(
                exp.Count, exp.Div, exp.SafeDivide, exp.RowNumber, exp.Window
            ):
                units[name] = found.pop()

    return units


def choose_chart(
    columns: list[dict], rows: list[dict], measure: str | None = None
) -> dict | None:
    """Return {type, label, value, series} or None when a table is clearer."""
    if len(rows) < 2:
        return None

    def values(column):
        return [row[column["name"]] for row in rows if row[column["name"]] is not None]

    def is_time(column):
        if column["kind"] == "date":
            return True
        named = TIME_NAME.search(column["name"].lower())
        found = values(column)
        if not named or not found:
            return False
        if column["kind"] == "number":
            return all(float(value).is_integer() and 0 <= value <= 2200 for value in found)
        return all(TIME_TEXT.match(str(value)) for value in found)

    times = [column for column in columns if is_time(column)]
    texts = [column for column in columns if column["kind"] == "text" and column not in times]
    numbers = [
        column
        for column in columns
        if column["kind"] == "number"
        and column not in times
        and values(column)
        and not re.search(r"(^|_)(rank|id)$", column["name"].lower())
    ]

    if not numbers:
        return None

    # A count beside another number is only background, such as the group size
    main = [column for column in numbers if not COUNT_NAME.search(column["name"].lower())]
    value = (main or numbers)[0]["name"]

    if measure in {column["name"] for column in numbers}:
        value = measure

    if times:
        label = times[0]["name"]
        labels = [row[label] for row in rows]

        if None in labels:
            return None
        if len(set(labels)) == len(labels):
            kind = "line" if len(rows) >= 3 else "bar"
            return {"type": kind, "label": label, "value": value, "series": None}
        if len(texts) == 1:
            series = texts[0]["name"]
            pairs = {(row[label], row[series]) for row in rows}
            enough = len(set(labels)) >= 3

            if (
                enough
                and len(pairs) == len(rows)
                and 2 <= len({row[series] for row in rows}) <= MAX_LINES
            ):
                return {"type": "line", "label": label, "value": value, "series": series}
        return None

    # Two groups, such as sales by city and category
    if len(texts) == 2 and len(rows) <= 40:
        first, second = texts[0]["name"], texts[1]["name"]
        sizes = {name: len({row[name] for row in rows}) for name in (first, second)}
        label, series = (first, second) if sizes[second] <= sizes[first] else (second, first)
        pairs = {(row[label], row[series]) for row in rows}

        if len(pairs) == len(rows) and 2 <= sizes[series] <= MAX_LINES and sizes[label] <= 10:
            return {"type": "grouped", "label": label, "value": value, "series": series}

    if len(texts) == 1:
        label = texts[0]["name"]
        if len({row[label] for row in rows}) == len(rows):
            return {"type": "bar", "label": label, "value": value, "series": None}

    return None
