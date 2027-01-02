"""Builds the first dashboard for a file, using rules and SQL only (no AI).

Nothing here can invent a number: every figure comes from a query, and the
query is returned with it so that the user can check it.
"""

from datetime import date, timedelta

from backend.charts import describe_result
from backend.config import TABLE_NAME
from backend.ingest import quote
from backend.number_check import group_digits
from backend.profile import words_of
from backend.query import data_key, run_query

# Better measures come first
MEASURE_ORDER = [
    {"revenue", "sales", "turnover", "gmv"},
    {"amount", "total", "income", "value"},
    {"profit", "spend", "cost", "budget", "expense", "expenses"},
    {"conversions", "orders", "leads", "salary", "ctc"},
    {"quantity", "qty", "units", "clicks", "impressions", "score", "rating", "marks"},
]
QUANTITY = {"quantity", "qty", "units"}
PRICE = {"price", "rate", "mrp"}
TOTALS = {"revenue", "sales", "amount", "total", "turnover", "gmv"}
GROUP_WORDS = {
    "category", "product", "region", "city", "segment", "department", "channel", "state",
    "country", "type", "brand", "store", "campaign", "status", "team", "branch",
}  # fmt: skip
TOP = 10


def find_measures(columns: list[dict]) -> list[dict]:
    """List what can be added up or averaged, the most useful first."""
    measures = [
        {
            "label": column["label"],
            "sql": quote(column["name"]),
            "alias": column["name"],
            "words": words_of(column["name"]),
            "aggregate": column["aggregate"],
            "unit": column["unit"],
            "formula": None,
            "note": column.get("formula"),
        }
        for column in columns
        if column["role"] == "measure" and column["distinct"] > 1
    ]

    def rank(measure):
        for position, words in enumerate(MEASURE_ORDER):
            if measure["words"] & words:
                return position
        return len(MEASURE_ORDER) + (measure["aggregate"] == "avg")

    measures.sort(key=rank)

    # Files often have quantity and price, but no column for sales
    numbers = [column for column in columns if column["role"] == "measure"]
    quantity = [c for c in numbers if words_of(c["name"]) & QUANTITY and not c["unit"]]
    price = [c for c in numbers if words_of(c["name"]) & PRICE and c["unit"] != "%"]
    has_total = any(words_of(c["name"]) & TOTALS for c in numbers)

    if quantity and price and not has_total:
        quantity, price = quantity[0], price[0]
        measures.insert(
            0,
            {
                "label": "Sales",
                "sql": f"{quote(quantity['name'])} * {quote(price['name'])}",
                "alias": "sales",
                "words": {"sales"},
                "aggregate": "sum",
                "unit": price["unit"],
                "formula": f"{quantity['label']} × {price['label']}",
            },
        )

    return measures


def find_groups(columns: list[dict]) -> list[dict]:
    """List the columns worth comparing by, the most useful first."""
    groups = [
        column
        for column in columns
        if column["role"] in {"category", "year"}
        and column["distinct"] >= 2
        and not column["personal"]
    ]

    def rank(column):
        named = bool(words_of(column["name"]) & GROUP_WORDS)
        return (not named, not 3 <= column["distinct"] <= 25, column["distinct"] > 50)

    return sorted(groups, key=rank)


def soft(label: str) -> str:
    """Write a label inside a sentence: Unit Price -> unit price, GST stays GST."""
    return " ".join(
        word.lower() if word[1:].islower() or len(word) == 1 else word
        for word in label.split()
    )


def _total(measure: dict) -> tuple[str, str]:
    """Return the SQL and the title of a measure, such as SUM(...) and Total sales."""
    word = "Total" if measure["aggregate"] == "sum" else "Average"
    label = soft(measure["label"])

    if words_of(label.replace(" ", "_")) & {"total", "average", "avg"}:
        title = label[:1].upper() + label[1:]
    else:
        title = f"{word} {label}"

    return f"{measure['aggregate']}({measure['sql']})", title


def format_number(value, unit: str | None = None) -> str:
    if value is None:
        return "no value"
    if 0 < abs(value) < 0.1:
        return f"{value:.3g}{unit or ''}" if unit == "%" else f"{unit or ''}{value:.3g}"
    if abs(value) >= 1000 or float(value).is_integer():
        text = group_digits(round(value), indian=unit == "₹")
    else:
        text = f"{value:,.2f}"
    if unit == "%":
        return f"{text}%"
    return f"-{unit}{text[1:]}" if unit and value < 0 else f"{unit or ''}{text}"


class _Builder:
    def __init__(self, dataset: dict):
        self.dataset = dataset
        self.key = data_key(dataset)
        self.charts = []

    def query(self, sql: str) -> dict:
        return run_query(self.key, sql)

    def add(self, title, sql, chart, takeaway=None, note=None, result=None, unit=None):
        result = result or self.query(sql)

        if len(result["rows"]) < 2:
            return

        block = describe_result(result, self.dataset, sql)
        block["chart"] = {"series": None, **chart}

        for column in block["columns"]:
            if column["name"] == chart["value"]:
                column["unit"] = unit
                column["label"] = title.rsplit(" by ", 1)[0].rsplit(" per ", 1)[0]

        self.charts.append(
            {
                "id": f"chart-{len(self.charts) + 1}",
                "title": title,
                "takeaway": takeaway,
                "note": note,
                **block,
            }
        )


def build_overview(dataset: dict) -> dict:
    columns = dataset["columns"]
    measures = find_measures(columns)
    groups = find_groups(columns)
    dates = [c for c in columns if c["role"] == "date" and c["distinct"] >= 3]
    builder = _Builder(dataset)

    kpis = _build_kpis(builder, measures, groups, columns)
    main = measures[0] if measures else None

    if dates:
        _add_trend(builder, dates[0], main)

    for group in groups[:3]:
        _add_ranking(builder, group, main)

    if len(measures) > 1 and groups:
        _add_ranking(builder, groups[0], measures[1])

    if main and not main["formula"] and dataset["row_count"] >= 30:
        _add_spread(builder, main)

    return {
        "kpis": kpis,
        "charts": builder.charts[:6],
        "questions": _suggest_questions(measures, groups, dates),
    }


def _build_kpis(builder, measures, groups, columns) -> list[dict]:
    kpis = [
        {
            "label": "Rows",
            "value": builder.dataset["row_count"],
            "unit": None,
            "note": f"{len(columns)} columns",
            "sql": f"SELECT count(*) AS row_count\nFROM {TABLE_NAME}",
        }
    ]

    for measure in measures[:3]:
        total, title = _total(measure)
        sql = f"SELECT {total} AS value\nFROM {TABLE_NAME}"
        value = builder.query(sql)["rows"][0]["value"]

        if value is not None:
            kpis.insert(
                len(kpis) - 1,
                {
                    "label": title,
                    "value": value,
                    "unit": measure["unit"],
                    "note": measure["formula"] or measure.get("note"),
                    "sql": sql,
                },
            )

    if len(kpis) < 4 and groups:
        kpis.append(
            {
                "label": f"Different values in {soft(groups[0]['label'])}",
                "value": groups[0]["distinct"],
                "unit": None,
                "note": None,
                "sql": f"SELECT count(DISTINCT {quote(groups[0]['name'])}) AS value\n"
                f"FROM {TABLE_NAME}",
            }
        )

    return kpis


def _next_period(start: date, grain: str) -> date:
    if grain == "day":
        return start + timedelta(days=1)
    if grain == "week":
        return start + timedelta(days=7)
    months = {"month": 1, "quarter": 3, "year": 12}[grain]
    month = start.month - 1 + months
    return date(start.year + month // 12, month % 12 + 1, 1)


def _add_trend(builder, column: dict, measure: dict | None):
    first = date.fromisoformat(column["min"][:10])
    last = date.fromisoformat(column["max"][:10])
    days = (last - first).days
    name = quote(column["name"])
    limits = {"day": 45, "week": 180, "month": 365 * 4, "quarter": 365 * 12, "year": 10**9}
    grain = None

    # Use the finest step that is not too long and does not leave most steps empty
    for option, limit in limits.items():
        if days > limit:
            continue

        steps, used = builder.query(
            f"SELECT date_diff('{option}', min({name}), max({name})) + 1 AS steps, "
            f"count(DISTINCT date_trunc('{option}', {name})) AS used FROM {TABLE_NAME}"
        )["rows"][0].values()

        if used < 3 and grain:
            break

        grain = option

        if used >= 0.6 * steps:
            break

    total, title = _total(measure) if measure else ("count(*)", "Number of rows")
    average = bool(measure) and measure["aggregate"] == "avg"
    counted = ",\n       count(*) AS row_count" if average else ""
    sql = (
        f"SELECT CAST(date_trunc('{grain}', {name}) AS DATE) AS {grain}_start,\n"
        f"       {total} AS value{counted}\n"
        f"FROM {TABLE_NAME}\nWHERE {name} IS NOT NULL\nGROUP BY 1\nORDER BY 1"
    )
    result = builder.query(sql)
    found = {row[f"{grain}_start"]: row for row in result["rows"]}

    if len(found) < 2:
        return

    # A period without rows is a real zero for a sum, and a gap for an average
    empty = {"value": None, "row_count": 0} if average else {"value": 0}
    rows, current, end = [], date.fromisoformat(min(found)), date.fromisoformat(max(found))

    while current <= end:
        key = current.isoformat()
        rows.append(found.get(key) or {f"{grain}_start": key, **empty})
        current = _next_period(current, grain)

    result["rows"] = rows

    # Data that stops mid-period would look like a sudden drop
    note = None
    complete = rows

    if grain != "day" and not average and last < _next_period(end, grain) - timedelta(days=1):
        note = f"The last {grain} is not complete. The data ends on {last:%d %b %Y}."
        complete = rows[:-1]

    filled = [row for row in complete if _is_solid(row)]
    takeaway = None

    if filled and len({row["value"] for row in filled}) > 1:
        best = max(filled, key=lambda row: row["value"])
        start = date.fromisoformat(best[f"{grain}_start"])
        when = {
            "day": f"{start:%d %b %Y}",
            "week": f"The week of {start:%d %b %Y}",
            "month": f"{start:%B %Y}",
            "quarter": f"Q{(start.month + 2) // 3} {start.year}",
            "year": f"{start.year}",
        }[grain]
        unit = measure["unit"] if measure else None
        rank = f"highest complete {grain}" if note else "highest"
        takeaway = f"{when} was the {rank}, at {format_number(best['value'], unit)}."

    builder.add(
        f"{title} by {grain}" + (f" of {soft(column['label'])}" if average else ""),
        sql,
        {"type": "line", "label": f"{grain}_start", "value": "value", "grain": grain},
        takeaway,
        note,
        result,
        measure["unit"] if measure else None,
    )


def _is_solid(row: dict) -> bool:
    """An average of a few rows says little, so it is never called out."""
    return row["value"] is not None and row.get("row_count", 5) >= 5


MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
WEEKDAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


def _calendar_position(value, names: list[str]) -> int | None:
    text = str(value).lower()
    full = {"jan": "january", "feb": "february", "mar": "march", "apr": "april",
            "jun": "june", "jul": "july", "aug": "august", "sep": "september",
            "oct": "october", "nov": "november", "dec": "december", "mon": "monday",
            "tue": "tuesday", "wed": "wednesday", "thu": "thursday", "fri": "friday",
            "sat": "saturday", "sun": "sunday"}  # fmt: skip
    for position, name in enumerate(names):
        if text in {name, full.get(name, name)}:
            return position
    return None


def _add_ranking(builder, group: dict, measure: dict | None):
    if measure and measure["alias"] == group["name"]:
        return

    name = quote(group["name"])
    total, title = _total(measure) if measure else ("count(*)", "Number of rows")
    unit = measure["unit"] if measure else None
    average = bool(measure) and measure["aggregate"] == "avg"
    counted = ",\n       count(*) AS row_count" if average else ""
    limit = 12 if group["distinct"] <= 12 else TOP
    sql = (
        f"SELECT {name},\n       {total} AS value{counted}\nFROM {TABLE_NAME}\n"
        f"WHERE {name} IS NOT NULL\nGROUP BY 1\nHAVING {total} IS NOT NULL\n"
        f"ORDER BY value DESC, 1\nLIMIT {limit}"
    )
    result = builder.query(sql)
    rows = list(result["rows"])

    # Show January to December in order, not by size
    for names in (MONTHS, WEEKDAYS):
        if all(_calendar_position(row[group["name"]], names) is not None for row in rows):
            result["rows"] = sorted(
                rows, key=lambda row: _calendar_position(row[group["name"]], names)
            )

    if len(rows) < 2:
        return

    leader = rows[0]
    takeaway = None

    if leader["value"] != rows[1]["value"] and _is_solid(leader):
        shown = format_number(leader["value"], unit)
        takeaway = f"{leader[group['name']]} is the highest, at {shown}."

        if not measure or measure["aggregate"] == "sum":
            whole = builder.query(
                f"SELECT {total} AS value, "
                f"count(*) FILTER ({measure['sql'] if measure else '1'} < 0) AS below "
                f"FROM {TABLE_NAME}"
            )["rows"][0]
            # A share only makes sense when no value is negative
            if whole["value"] and not whole["below"]:
                share = 100 * leader["value"] / whole["value"]
                takeaway = (
                    f"{leader[group['name']]} is the highest, at {shown}. "
                    f"That is {share:.0f}% of the total."
                )

    note = f"Top {limit} of {group['distinct']:,}." if group["distinct"] > limit else None
    builder.add(
        f"{title} by {soft(group['label'])}",
        sql,
        {"type": "bar", "label": group["name"], "value": "value"},
        takeaway,
        note,
        result,
        unit,
    )


def _add_spread(builder, measure: dict):
    """Show how values are spread out, in about 10 equal and round steps."""
    value = measure["sql"]
    low, high = builder.query(
        f"SELECT quantile_cont({value}, 0.01) AS low, quantile_cont({value}, 0.99) AS high "
        f"FROM {TABLE_NAME}"
    )["rows"][0].values()

    if low is None or high <= low:
        return

    rough = (high - low) / 10
    size = 10 ** (len(str(int(rough))) - 1) if rough >= 1 else 0.0001

    if rough < 1:
        while size * 10 <= rough:
            size *= 10

    step = next(size * n for n in (1, 2, 2.5, 5, 10) if size * n >= rough)
    step = round(step, 6)

    if step < 1 and measure["words"] & {"quantity", "qty", "units"}:
        return

    start, stop = step * (low // step), step * (high // step)
    sql = (
        f"SELECT least(greatest(floor({value} / {step:g}) * {step:g}, {start:g}), {stop:g}) "
        f"AS from_value,\n       count(*) AS value\nFROM {TABLE_NAME}\n"
        f"WHERE {value} IS NOT NULL\nGROUP BY 1\nORDER BY 1"
    )
    result = builder.query(sql)
    found = {round(row["from_value"], 6): row["value"] for row in result["rows"]}
    rows, steps = [], round((stop - start) / step)

    for number in range(steps + 1):
        edge = round(start + number * step, 6)
        rows.append({"from_value": edge, "value": found.get(edge, 0)})

    # Rounding must never lose rows. If the steps do not line up, show no chart.
    if sum(row["value"] for row in rows) != sum(found.values()) or len(rows) < 4:
        return

    result["rows"] = rows
    best = max(rows, key=lambda row: row["value"])
    unit = measure["unit"]
    builder.add(
        f"Number of rows by {soft(measure['label'])}",
        sql,
        {
            "type": "histogram",
            "label": "from_value",
            "value": "value",
            "step": step,
            "label_unit": unit,
        },
        f"The most common range is {format_number(best['from_value'], unit)} to "
        f"{format_number(best['from_value'] + step, unit)}.",
        "Extreme values are counted in the first and last bars.",
        result,
    )


def _suggest_questions(measures, groups, dates) -> list[str]:
    totals = []

    for measure in measures[:2]:
        title = _total(measure)[1]
        totals.append(title[:1].lower() + title[1:])

    names = [soft(group["label"]) for group in groups]
    questions = []

    if names:
        questions.append(
            f"Which {names[0]} has the highest {totals[0]}?"
            if totals
            else f"Which {names[0]} appears most often?"
        )
    if dates:
        questions.append(
            f"How did the {totals[0]} change by month?"
            if totals
            else "How many rows are there per month?"
        )
    if len(names) > 1 and totals:
        questions.append(f"Show the {totals[0]} by {names[0]} and {names[1]}")
    if len(totals) > 1 and names:
        # Prefer a group that no other question uses, but not a plain yes or no
        others = [soft(group["label"]) for group in groups[2:] if group["distinct"] > 2]
        questions.append(f"Show the {totals[1]} by {(others or names)[0]}")
    if len(questions) < 3:
        questions.append("Which rows look unusual compared with the rest?")

    return questions[:4]
