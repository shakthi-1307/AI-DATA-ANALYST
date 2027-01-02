"""Turns an uploaded CSV or Excel file into one clean, typed DuckDB table.

Real files are messy: title rows above the header, "₹1,20,500" stored as text,
day-first dates, total rows at the bottom. This module handles those cases and
records every change as a note, so the user can see what was done.
"""

import csv
import io
import re
import unicodedata
import zipfile
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime, time
from pathlib import Path

from openpyxl import load_workbook

from backend.config import MAX_COLUMNS, TABLE_NAME

csv.field_size_limit(1_000_000)

CSV_TYPES = {".csv", ".tsv", ".txt"}
EXCEL_TYPES = {".xlsx", ".xlsm"}
MAX_UNZIPPED_SIZE = 300 * 1024 * 1024

# A column is converted when at least this share of its values fit the new type
MIN_MATCH = 0.95


class FileProblem(ValueError):
    """The file cannot be used. The message is shown to the user."""


@dataclass
class RawTable:
    header: list[str]
    rows: list[list[str]]
    notes: list[str] = field(default_factory=list)
    sheets: list[str] = field(default_factory=list)
    sheet: str | None = None


# ------------------------------------------------------------------
# Reading the file
# ------------------------------------------------------------------


def read_file(filename: str, content: bytes, sheet: str | None = None) -> RawTable:
    extension = Path(filename).suffix.lower()

    if extension == ".xls":
        raise FileProblem(
            "This is an old Excel format. Save it as .xlsx or .csv and upload it again."
        )

    if extension not in CSV_TYPES | EXCEL_TYPES:
        raise FileProblem("Upload a .csv, .tsv or .xlsx file.")

    if not content.strip():
        raise FileProblem("This file is empty.")

    if extension in EXCEL_TYPES:
        return _read_excel(content, sheet)

    return _find_table(_read_csv(content))


def _decode(content: bytes) -> str:
    if content.startswith((b"\xff\xfe", b"\xfe\xff")):
        text = content.decode("utf-16", errors="replace")
    else:
        try:
            text = content.decode("utf-8-sig")
        except UnicodeDecodeError:
            # Excel on Windows often saves CSV files as cp1252
            text = content.decode("cp1252", errors="replace")

    if "\x00" in text:
        raise FileProblem("This does not look like a text file. Upload a real CSV file.")

    return text


def _read_csv(content: bytes) -> list[list[str]]:
    text = _decode(content)
    sample = text[:200_000]
    best_delimiter, best_score = ",", (0.0, 0)

    for delimiter in ",;\t|":
        rows = []

        for row in csv.reader(io.StringIO(sample, newline=""), delimiter=delimiter):
            if any(cell.strip() for cell in row):
                rows.append(len(row))
            if len(rows) == 100:
                break

        if not rows:
            continue

        width, count = Counter(rows).most_common(1)[0]

        # The right separator splits most rows into the same number of columns
        score = (count / len(rows), width) if width > 1 else (0.0, 0)

        if score > best_score:
            best_delimiter, best_score = delimiter, score

    try:
        return [
            [cell.strip() for cell in row]
            for row in csv.reader(
                io.StringIO(text, newline=""), delimiter=best_delimiter
            )
        ]
    except csv.Error as error:
        raise FileProblem("This file could not be read as a CSV.") from error


def _excel_cell(value) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if isinstance(value, float) and value.is_integer() and abs(value) < 1e15:
        return str(int(value))
    if isinstance(value, datetime):
        return (
            value.date().isoformat()
            if value.time() == time(0)
            else value.isoformat(sep=" ", timespec="seconds")
        )
    if isinstance(value, date):
        return value.isoformat()
    return str(value).strip()


def _read_excel(content: bytes, sheet: str | None) -> RawTable:
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            if sum(item.file_size for item in archive.infolist()) > MAX_UNZIPPED_SIZE:
                raise FileProblem("This Excel file is too large once it is opened.")

        workbook = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    except FileProblem:
        raise
    except Exception as error:
        raise FileProblem(
            "This Excel file could not be opened. If it has a password, remove it first."
        ) from error

    try:
        sheets = {}

        for worksheet in workbook.worksheets:
            rows = [
                [_excel_cell(value) for value in row]
                for row in worksheet.iter_rows(values_only=True)
            ]
            if sum(1 for row in rows if any(row)) >= 2:
                sheets[worksheet.title] = rows
    except Exception as error:
        raise FileProblem("This Excel file could not be read.") from error
    finally:
        workbook.close()

    if not sheets:
        raise FileProblem("No sheet in this file has a header and data rows.")

    if sheet is not None and sheet not in sheets:
        raise FileProblem("That sheet is not in this file.")

    # Without a choice, use the sheet with the most data
    chosen = sheet or max(
        sheets, key=lambda name: sum(1 for row in sheets[name] if any(row))
    )
    table = _find_table(sheets[chosen])
    table.sheets = list(sheets)
    table.sheet = chosen

    return table


# ------------------------------------------------------------------
# Finding the table inside the file
# ------------------------------------------------------------------


def _is_value(text: str) -> bool:
    """True for text that looks like data, not like a column name."""
    return bool(re.fullmatch(r"[-+₹$€£(]*\d[\d,.\-/: %)]*", text))


def _find_table(rows: list[list[str]]) -> RawTable:
    notes = []
    rows = [row for row in rows if any(row)]

    if not rows:
        raise FileProblem("This file is empty.")

    filled = [sum(1 for cell in row if cell) for row in rows[:200]]
    usual = Counter(filled).most_common(1)[0][0]

    # The header is the first row that is about as full as the usual row
    start = next(
        (i for i, count in enumerate(filled[:25]) if count >= max(1, 0.6 * usual)), 0
    )

    if start:
        notes.append(f"Skipped {start} title row{'s' if start > 1 else ''} above the table.")

    header, body = rows[start], rows[start + 1 :]

    if all(_is_value(cell) for cell in header if cell):
        body = rows[start:]
        header = [""] * len(header)
        notes.append("The file has no column names, so columns are numbered.")

    # The table is as wide as its header, or wider if many rows are wider
    width = len(header)
    while width and not header[width - 1] and not any(
        len(row) >= width and row[width - 1] for row in body
    ):
        width -= 1

    wider = [len(row) for row in body if any(row[width:])]
    if body and len(wider) > 0.5 * len(body):
        width = Counter(wider).most_common(1)[0][0]
        wider = [size for size in wider if size > width]

    if wider:
        notes.append(
            f"{len(wider):,} row{'s' if len(wider) > 1 else ''} had more values than "
            "columns. The extra values were left out."
        )

    if width > MAX_COLUMNS:
        raise FileProblem(f"This file has {width} columns. The limit is {MAX_COLUMNS}.")

    header = (header + [""] * width)[:width]
    body = [(row + [""] * width)[:width] for row in body]

    # Spreadsheets often end with a "Total" row, which would double every sum
    removed = 0
    while body and removed < 3:
        first = next((cell for cell in body[-1] if cell), "").lower().rstrip(":")
        if first not in {"total", "totals", "grand total", "subtotal", "sub total"}:
            break
        body.pop()
        removed += 1

    if removed:
        notes.append("Left out the total row at the bottom, so sums are not doubled.")

    # Drop columns with no name and no values
    keep = [i for i in range(width) if header[i] or any(row[i] for row in body)]
    header = [header[i] for i in keep]
    body = [[row[i] for i in keep] for row in body]

    if not body:
        raise FileProblem("This file has column names but no data rows.")

    return RawTable(header=header, rows=body, notes=notes)


# ------------------------------------------------------------------
# Naming the columns
# ------------------------------------------------------------------


def _is_word(char: str) -> bool:
    # Category M holds vowel signs, which Tamil and Hindi words need
    return char.isalnum() or unicodedata.category(char).startswith("M")


def make_columns(header: list[str], reserved: set[str]) -> list[dict]:
    """Give each column a SQL-safe name, and keep the original as its label."""
    columns, used = [], set()

    for position, text in enumerate(header, start=1):
        label = re.sub(r"\s+", " ", text).strip()[:80] or f"Column {position}"
        name = "".join(char if _is_word(char) else " " for char in label.lower())
        name = "_".join(name.split())[:60] or f"column_{position}"

        if name[0].isdigit():
            name = f"col_{name}"
        if name in reserved:
            name = f"{name}_col"

        base, number = name, 2
        while name in used:
            name = f"{base}_{number}"
            number += 1

        used.add(name)
        columns.append({"name": name, "label": label})

    return columns


# ------------------------------------------------------------------
# Working out the column types
# ------------------------------------------------------------------

CURRENCY_WORDS = r"Rs\.?|INR|USD|EUR|GBP"
CURRENCY = rf"(?:₹|\$|€|£|{CURRENCY_WORDS})"
NUMBER = (
    rf"(?i)[-+]?\(?\s*{CURRENCY}?\s*[-+]?"
    r"(?:(?:\d{1,3}(?:,\d{2,3})*,\d{3}|\d+)(?:\.\d*)?|\.\d+)(?:e[-+]?\d+)?"
    rf"\s*%?\s*{CURRENCY}?\)?"
)
EURO_NUMBER = (
    rf"(?i)-?\s*{CURRENCY}?\s*(?:\d{{1,3}}(?:\.\d{{3}})+|\d+)(?:,\d+)?\s*%?\s*{CURRENCY}?"
)
EMPTY_WORDS = "('', 'na', 'n/a', '#n/a', 'null', 'none', 'nan', '-', '--', '#div/0!', '#value!', '#ref!')"
CURRENCY_SYMBOLS = {
    "₹": "₹", "rs": "₹", "inr": "₹",
    "$": "$", "usd": "$",
    "€": "€", "eur": "€",
    "£": "£", "gbp": "£",
}  # fmt: skip

DAY_FIRST = ["%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%d/%m/%y", "%d-%m-%y"]
MONTH_FIRST = ["%m/%d/%Y", "%m-%d-%Y", "%m.%d.%Y", "%m/%d/%y", "%m-%d-%y"]
OTHER_DATES = [
    "%Y/%m/%d", "%Y.%m.%d", "%Y-%m", "%Y/%m",
    "%d %b %Y", "%d %B %Y", "%d-%b-%Y", "%d-%b-%y", "%d-%B-%Y", "%d %b, %Y",
    "%b %d, %Y", "%B %d, %Y", "%b %d %Y", "%B %d %Y",
    "%b %Y", "%B %Y", "%b-%Y", "%b-%y",
]  # fmt: skip
TIME_ENDINGS = ["", " %H:%M", " %H:%M:%S", " %I:%M %p", " %I:%M:%S %p"]


def quote(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _text(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def _parse_date(column: str, date_format: str) -> str:
    formats = ", ".join(_text(date_format + ending) for ending in TIME_ENDINGS)
    parsed = f"try_strptime({column}, [{formats}])"
    # %Y also accepts "26" as the year 26, so check that the year makes sense
    return f"CASE WHEN year({parsed}) BETWEEN 1900 AND 2200 THEN {parsed} END"


def _iso_date(column: str) -> str:
    parsed = f"TRY_CAST({column} AS TIMESTAMP)"
    return (
        f"CASE WHEN regexp_matches({column}, '^\\d{{4}}-\\d{{1,2}}-\\d{{1,2}}') "
        f"AND year({parsed}) BETWEEN 1900 AND 2200 THEN {parsed} END"
    )


def _detect_number(conn, column: str, label: str, filled: int):
    """Return (sql, unit, notes) if the column holds numbers, else None."""
    has_value = f"lower({column}) NOT IN {EMPTY_WORDS}"
    is_number = f"regexp_full_match({column}, {_text(NUMBER)})"
    is_euro = f"regexp_full_match({column}, {_text(EURO_NUMBER)})"

    numbers, euros, codes, percents = conn.execute(
        f"""SELECT count(*) FILTER ({is_number}), count(*) FILTER ({is_euro}),
                   count(*) FILTER (regexp_full_match({column}, '0\\d+')),
                   count(*) FILTER (contains({column}, '%'))
            FROM raw WHERE {has_value}"""
    ).fetchone()

    # 00123 is a code such as a ZIP code. As a number it would lose its zeros.
    if codes:
        return None

    euro_style = numbers < MIN_MATCH * filled <= euros
    matches = euros if euro_style else numbers
    test = is_euro if euro_style else is_number

    if matches < MIN_MATCH * filled:
        return None

    symbols = {
        CURRENCY_SYMBOLS[symbol.rstrip(".")]
        for (symbol,) in conn.execute(
            f"""SELECT DISTINCT lower(regexp_extract({column}, {_text("(?i)" + CURRENCY)}))
                FROM raw WHERE {has_value} AND {test}"""
        ).fetchall()
        if symbol
    }

    if len(symbols) > 1:
        return None, None, [
            f"“{label}” mixes currencies ({', '.join(sorted(symbols))}), so it was kept as text."
        ]

    cleaned = f"regexp_replace({column}, {_text('(?i)' + CURRENCY_WORDS)}, '', 'g')"

    if euro_style:
        cleaned = f"replace(replace({cleaned}, '.', ''), ',', '.')"

    cleaned = f"regexp_replace({cleaned}, '[^0-9.eE+-]', '', 'g')"
    whole = conn.execute(
        f"""SELECT bool_and(regexp_full_match({cleaned}, '[-+]?\\d{{1,18}}'))
            FROM raw WHERE {has_value} AND {test}"""
    ).fetchone()[0]
    kind = "BIGINT" if whole else "DOUBLE"
    sign = f"CASE WHEN starts_with({column}, '(') THEN -1 ELSE 1 END"
    sql = f"CASE WHEN {test} THEN {sign} * TRY_CAST({cleaned} AS {kind}) END"
    unit = next(iter(symbols), None) or ("%" if percents == matches else None)

    return f"CAST({sql} AS {kind})", unit, []


def _detect_date(conn, column: str, label: str, filled: int):
    """Return (sql, notes) if the column holds dates, else None."""
    has_value = f"lower({column}) NOT IN {EMPTY_WORDS}"

    # A quick look first: most text columns are clearly not dates
    looks_right = conn.execute(
        f"""SELECT avg(CAST(regexp_matches({column}, '\\d') AND length({column})
                   BETWEEN 6 AND 35 AS INT))
            FROM (SELECT {column} FROM raw WHERE {has_value} LIMIT 500)"""
    ).fetchone()[0]

    if not looks_right or looks_right < MIN_MATCH:
        return None

    options = [("iso", _iso_date(column))]
    options += [
        (item, _parse_date(column, item))
        for item in DAY_FIRST + MONTH_FIRST + OTHER_DATES
    ]

    def count(choices, source):
        found = conn.execute(
            "SELECT " + ", ".join(f"count({sql})" for _, sql in choices)
            + f" FROM {source} WHERE {has_value}"
        ).fetchone()
        return {name: matches for (name, _), matches in zip(choices, found)}

    # Try every format on a few rows, then only the promising ones on all rows
    first = count(options, "(SELECT * FROM raw LIMIT 2000)")
    options = [item for item in options if first[item[0]]]

    if not options:
        return None

    scores = count(options, "raw")
    best = max(scores, key=scores.get)  # the first of equal scores wins

    if scores[best] < MIN_MATCH * filled:
        return None

    notes = []

    twin = MONTH_FIRST[DAY_FIRST.index(best)] if best in DAY_FIRST else None

    if twin and scores.get(twin) == scores[best]:
        notes.append(
            f"Dates in “{label}” were read as day/month/year. "
            "Every value would also fit month/day/year, so check this."
        )

    parsed = dict(options)[best]
    only_dates = conn.execute(
        f"SELECT bool_and({parsed} = date_trunc('day', {parsed})) FROM raw"
    ).fetchone()[0]

    return f"CAST({parsed} AS {'DATE' if only_dates else 'TIMESTAMP'})", notes


def reserved_words(conn) -> set[str]:
    """Words such as "order" that cannot be a column name without quotes."""
    return {
        row[0]
        for row in conn.execute(
            "SELECT keyword_name FROM duckdb_keywords() "
            "WHERE keyword_category IN ('reserved', 'column_name')"
        ).fetchall()
    }


def build_table(conn, raw: RawTable, csv_path: Path) -> tuple[list[dict], list[str]]:
    """Create the typed table in DuckDB. Returns its columns and the notes."""
    columns = make_columns(raw.header, reserved_words(conn))
    notes = list(raw.notes)

    with csv_path.open("w", encoding="utf-8", newline="") as file:
        csv.writer(file, quoting=csv.QUOTE_ALL).writerows(raw.rows)

    names = [f"c{i}" for i in range(len(columns))]
    fields = ", ".join(f"'{name}': 'VARCHAR'" for name in names)
    conn.execute(
        f"""CREATE TEMP TABLE raw AS SELECT * FROM read_csv(
                {_text(str(csv_path))}, columns = {{{fields}}}, header = false,
                auto_detect = false, delim = ',', quote = '"', escape = '"',
                new_line = '\\r\\n', max_line_size = 20000000, parallel = false)"""
    )
    selected = []

    for column, name in zip(columns, names):
        filled = conn.execute(
            f"SELECT count(*) FROM raw WHERE lower({name}) NOT IN {EMPTY_WORDS}"
        ).fetchone()[0]
        sql, column["unit"] = f"nullif({name}, '')", None

        if filled:
            number = _detect_number(conn, name, column["label"], filled)
            found = None

            if number:
                number_sql, column["unit"], extra = number
                notes += extra
                found = number_sql
            else:
                dates = _detect_date(conn, name, column["label"], filled)
                if dates:
                    found, extra = dates
                    notes += extra

            if found:
                sql = found
                lost = filled - conn.execute(f"SELECT count({sql}) FROM raw").fetchone()[0]
                if lost:
                    notes.append(
                        f"{lost:,} value{'s' if lost > 1 else ''} in “{column['label']}” "
                        "could not be read and count as missing."
                    )

        selected.append(f"{sql} AS {quote(column['name'])}")

    conn.execute(f"CREATE TABLE {TABLE_NAME} AS SELECT {', '.join(selected)} FROM raw")
    conn.execute("DROP TABLE raw")

    return columns, notes
