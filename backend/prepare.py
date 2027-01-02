"""Cleans a file and adds columns, without ever changing the original.

The first database file of an upload is never written to again. Every change is
a step in a list. To build the current data, all steps run again on the original.
So any step can be undone, and the result never depends on how it was reached.
"""

import logging
import math
import re
import uuid
from contextlib import contextmanager
from threading import Lock, Timer
from typing import Annotated, Literal

import duckdb
from pydantic import BaseModel, Field, field_validator

from backend.config import MAX_COLUMNS, TABLE_NAME
from backend.datasets import (
    clean_notes,
    data_path,
    ensure_space,
    load_dataset,
    refresh,
    remove_file,
    save_details,
)
from backend.formula import (
    FormulaProblem,
    find_unit,
    finish_sql,
    parse_formula,
    plain_formula,
    to_sql,
    used_columns,
)
from backend.ingest import _text as text_literal
from backend.ingest import make_columns, quote, reserved_words
from backend.overview import soft
from backend.problems import MAX_VALUE_LENGTH, find_problems
from backend.query import data_key, open_dataset
from backend.values import clean_value, column_kind

logger = logging.getLogger(__name__)

MAX_STEPS = 50
TIME_LIMIT = 60  # seconds for all steps together
SAMPLE = 5


class PrepareProblem(ValueError):
    """The change is not possible. The message is shown to the user."""


class OutOfDate(Exception):
    """The data was changed in another tab since the user last saw it."""


# ------------------------------------------------------------------
# The kinds of change
# ------------------------------------------------------------------

Name = Annotated[str, Field(min_length=1, max_length=200)]
CellText = Annotated[str, Field(min_length=1, max_length=MAX_VALUE_LENGTH)]


class RemoveCopies(BaseModel):
    type: Literal["duplicates"]


class SpellingGroup(BaseModel):
    to: CellText
    values: Annotated[list[CellText], Field(min_length=1, max_length=1000)]

    @field_validator("to")
    @classmethod
    def not_blank(cls, value: str) -> str:
        value = " ".join(value.split())
        if not value:
            raise ValueError("empty name")
        return value


class FixSpelling(BaseModel):
    type: Literal["spelling"]
    column: Name
    groups: Annotated[list[SpellingGroup], Field(min_length=1, max_length=50)]


class FixMissing(BaseModel):
    type: Literal["missing"]
    column: Name
    action: Literal["median", "mean", "zero", "unknown", "common", "value", "remove", "drop"]
    value: Annotated[str, Field(max_length=MAX_VALUE_LENGTH)] = ""


class FixOutliers(BaseModel):
    type: Literal["outliers"]
    column: Name
    low: Annotated[float, Field(allow_inf_nan=False)]
    high: Annotated[float, Field(allow_inf_nan=False)]
    action: Literal["empty", "remove"]


class AddColumn(BaseModel):
    type: Literal["column"]
    label: Annotated[str, Field(min_length=1, max_length=80)]
    formula: Annotated[str, Field(min_length=1, max_length=1000)]


Step = Annotated[
    RemoveCopies | FixSpelling | FixMissing | FixOutliers | AddColumn,
    Field(discriminator="type"),
]


# ------------------------------------------------------------------
# Running the steps
# ------------------------------------------------------------------


class _Work:
    """The table while the steps run. _row keeps the rows in their first order."""

    def __init__(self, conn, columns: list[dict]):
        self.conn = conn
        self.columns = [dict(column) for column in columns]
        self.number = 0
        conn.execute(
            f"CREATE TEMP TABLE state_0 AS SELECT rowid AS _row, * FROM source.{TABLE_NAME}"
        )

    @property
    def table(self) -> str:
        return f"state_{self.number}"

    def replace(self, select: str) -> None:
        old = self.table
        self.conn.execute(f"CREATE TEMP TABLE state_{self.number + 1} AS {select}")
        self.number += 1
        self.conn.execute(f"DROP TABLE {old}")

    def one(self, sql: str):
        return self.conn.execute(sql).fetchone()[0]

    def rows(self) -> int:
        return self.one(f"SELECT count(*) FROM {self.table}")

    def find(self, name: str) -> dict:
        for column in self.columns:
            if column["name"] == name:
                return column
        raise PrepareProblem(f"The column “{name}” is not in the data any more.")

    def type_of(self, name: str) -> str:
        for row in self.conn.execute(f"DESCRIBE {self.table}").fetchall():
            if row[0] == name:
                return str(row[1])
        raise PrepareProblem(f"The column “{name}” is not in the data any more.")


def _run(work: _Work, step: dict) -> tuple[str, int]:
    """Do one step. Returns a sentence about it and how much it changed."""
    kind = step["type"]
    before = work.rows()

    if kind == "duplicates":
        names = ", ".join(quote(column["name"]) for column in work.columns)
        work.replace(
            f"SELECT * FROM {work.table} QUALIFY "
            f"row_number() OVER (PARTITION BY {names} ORDER BY _row) = 1"
        )
        return _removed(before - work.rows(), "that were exact copies")

    if kind == "column":
        return _add_column(work, step)

    column = work.find(step["column"])
    name, label = quote(column["name"]), column["label"]

    if kind == "spelling":
        return _fix_spelling(work, step, name, label)

    if kind == "outliers":
        if column_kind(work.type_of(column["name"])) != "number":
            raise PrepareProblem(f"“{label}” does not hold numbers.")
        outside = f"({name} < {step['low']!r} OR {name} > {step['high']!r})"
        count = work.one(f"SELECT count(*) FROM {work.table} WHERE {outside}")
        if step["action"] == "remove":
            # A row with an empty value is not outside, so it stays
            work.replace(f"SELECT * FROM {work.table} WHERE {outside} IS NOT TRUE")
            _keep_some_rows(work)
            return _removed(count, f"with an unusual value in “{label}”")
        work.replace(
            f"SELECT * REPLACE (CASE WHEN {outside} THEN NULL ELSE {name} END AS {name}) "
            f"FROM {work.table}"
        )
        return f"Emptied {_count(count, 'unusual value')} in “{label}”", count

    return _fix_missing(work, step, column)


def _keep_some_rows(work: _Work) -> None:
    if not work.rows():
        raise PrepareProblem("This would remove every row, so it was not done.")


def _count(number: int, word: str) -> str:
    return f"{number:,} {word}{'' if number == 1 else 's'}"


def _removed(number: int, which: str) -> tuple[str, int]:
    if number == 1:
        which = which.replace("that were exact copies", "that was an exact copy")
    return f"Removed {_count(number, 'row')} {which}", number


def _fix_spelling(work: _Work, step: dict, name: str, label: str) -> tuple[str, int]:
    if column_kind(work.type_of(step["column"])) != "text":
        raise PrepareProblem(f"“{label}” does not hold text.")

    pairs, seen = [], set()

    for group in step["groups"]:
        for value in group["values"]:
            if value in seen:
                raise PrepareProblem(f"“{value}” is in two groups. Keep it in one.")
            seen.add(value)
            if value != group["to"]:
                pairs.append((value, group["to"]))

    if not pairs:
        return f"Changed 0 values in “{label}”", 0

    values = ", ".join(f"({text_literal(old)}, {text_literal(new)})" for old, new in pairs)
    count = work.one(
        f"SELECT count(*) FROM {work.table} WHERE {name} IN "
        f"(SELECT old FROM (VALUES {values}) AS names(old, new))"
    )
    # All names change at the same time, so A -> B and B -> C cannot chain
    work.replace(
        f"SELECT state.* REPLACE (coalesce(names.new, state.{name}) AS {name}) "
        f"FROM {work.table} AS state LEFT JOIN (VALUES {values}) AS names(old, new) "
        f"ON state.{name} = names.old"
    )
    targets = list(dict.fromkeys(new for _, new in pairs))
    shown = ", ".join(f"“{target}”" for target in targets[:3])
    more = f" and {len(targets) - 3} more" if len(targets) > 3 else ""
    return f"Changed {_count(count, 'value')} in “{label}” to {shown}{more}", count


def _fix_missing(work: _Work, step: dict, column: dict) -> tuple[str, int]:
    name, label, action = quote(column["name"]), column["label"], step["action"]
    type_name = work.type_of(column["name"])
    kind = column_kind(type_name)
    whole = kind == "number" and "INT" in type_name.upper()
    missing = work.one(f"SELECT count(*) - count({name}) FROM {work.table}")

    if action == "drop":
        if len(work.columns) == 1:
            raise PrepareProblem("This is the only column, so it cannot be removed.")
        work.columns = [item for item in work.columns if item["name"] != column["name"]]
        work.replace(f"SELECT * EXCLUDE ({name}) FROM {work.table}")
        return f"Removed the column “{label}”", work.rows()

    if action == "remove":
        work.replace(f"SELECT * FROM {work.table} WHERE {name} IS NOT NULL")
        _keep_some_rows(work)
        return _removed(missing, f"with no value in “{label}”")

    if action in {"median", "mean", "zero"} and kind != "number":
        raise PrepareProblem(f"“{label}” does not hold numbers.")

    if action in {"median", "mean"}:
        value = work.one(f"SELECT {action}({name}) FROM {work.table}")
        if value is None or not math.isfinite(float(value)):
            raise PrepareProblem(f"“{label}” has no numbers to work with.")
        value = float(value)
        # A column of whole numbers stays one, so 2.5 becomes 3
        value = math.floor(value + 0.5) if whole else round(value, 6)
        how = f" with the {'middle value' if action == 'median' else 'average'}, {value:,}"
    elif action == "zero":
        value, how = 0, " with 0"
    elif action == "common":
        found = work.conn.execute(
            f"SELECT {name} FROM {work.table} WHERE {name} IS NOT NULL "
            f"GROUP BY 1 ORDER BY count(*) DESC, 1 LIMIT 1"
        ).fetchone()
        if not found:
            raise PrepareProblem(f"“{label}” has no values to choose from.")
        value = found[0]
        how = f" with the most common value, “{clean_value(value)}”"
    elif action == "unknown":
        if kind != "text":
            raise PrepareProblem(f"“{label}” does not hold text.")
        value, how = "Unknown", " with “Unknown”"
    else:
        value = _own_value(step["value"], kind, whole, label)
        how = f" with {value:,}" if kind == "number" else f" with “{value}”"

    if kind == "date":
        literal = f"CAST({text_literal(str(value))} AS {type_name})"
    else:
        literal = text_literal(value) if isinstance(value, str) else repr(value)

    work.replace(
        f"SELECT * REPLACE (CAST(coalesce({name}, {literal}) AS {type_name}) AS {name}) "
        f"FROM {work.table}"
    )
    return f"Filled {_count(missing, 'empty value')} in “{label}”{how}", missing


def _own_value(text: str, kind: str, whole: bool, label: str):
    text = " ".join(text.split())

    if not text:
        raise PrepareProblem("Enter the value to use.")
    if kind == "text":
        return text
    if kind != "number":
        raise PrepareProblem(f"“{label}” cannot be filled with one value.")

    cleaned = re.sub(r"[₹$€£%,\s]", "", text)

    try:
        value = float(cleaned)
    except ValueError:
        raise PrepareProblem(f"“{text}” is not a number.") from None

    if not math.isfinite(value) or abs(value) > 1e15:
        raise PrepareProblem(f"“{text}” is not a usable number.")
    if whole and not value.is_integer():
        raise PrepareProblem(f"“{label}” holds whole numbers, so {text} does not fit.")

    return int(value) if whole else value


def _add_column(work: _Work, step: dict) -> tuple[str, int]:
    label = " ".join(step["label"].split())

    if not label:
        raise PrepareProblem("Give the new column a name.")
    if any(column["label"].lower() == label.lower() for column in work.columns):
        raise PrepareProblem(f"There is already a column called “{label}”.")
    if len(work.columns) >= MAX_COLUMNS:
        raise PrepareProblem(f"This file already has {MAX_COLUMNS} columns, which is the limit.")

    name = make_columns([label], reserved_words(work.conn))[0]["name"]
    names = {column["name"] for column in work.columns}
    base, number = name, 2
    while name in names:
        name, number = f"{base}_{number}", number + 1

    formula = parse_formula(step["formula"], work.columns)
    sql = to_sql(formula)

    try:
        type_name = str(
            work.conn.execute(f"SELECT {sql} FROM {work.table} LIMIT 0").description[0][1]
        )
        sql = finish_sql(sql, type_name)
        work.replace(f"SELECT *, {sql} AS {quote(name)} FROM {work.table}")
    except duckdb.InterruptException:
        raise
    except duckdb.OutOfRangeException as error:
        raise FormulaProblem("The result is too large to be stored as a number.") from error
    except duckdb.Error as error:
        logger.info("Formula failed: %s", str(error).splitlines()[0])
        raise FormulaProblem(
            "This formula mixes things that do not fit together, such as a text and a "
            "number. Check the type of each column in the Data tab."
        ) from error

    filled = work.one(f"SELECT count({quote(name)}) FROM {work.table}")

    if not filled:
        raise FormulaProblem("This formula gives an empty result in every row.")

    labels = {column["name"]: column["label"] for column in work.columns}
    units = {column["name"]: column["unit"] for column in work.columns}
    shown = plain_formula(formula, labels)
    is_number = column_kind(work.type_of(name)) == "number"
    work.columns.append(
        {
            "name": name,
            "label": label,
            "unit": find_unit(formula, units) if is_number else None,
            "formula": shown,
            "uses": used_columns(formula),
        }
    )
    return f"Added “{label}” = {shown}", filled


def _in_order(steps: list[dict]) -> list[dict]:
    """Clean first and calculate last, so new columns always use cleaned values."""
    return [s for s in steps if s["type"] != "column"] + [
        s for s in steps if s["type"] == "column"
    ]


@contextmanager
def _workspace(dataset: dict, target: str = ":memory:"):
    """Open a database that can read the original of this file, and nothing else."""
    conn = duckdb.connect(target, config={"memory_limit": "1GB", "threads": "2"})
    timer = Timer(TIME_LIMIT, conn.interrupt)
    timer.daemon = True

    try:
        original = text_literal(str(data_path({"id": dataset["id"]})))
        conn.execute(f"ATTACH {original} AS source (READ_ONLY)")
        conn.execute("SET enable_external_access = false")
        conn.execute("SET lock_configuration = true")
        timer.start()
        yield conn
    except duckdb.InterruptException as error:
        raise PrepareProblem("This change took too long for a file of this size.") from error
    except duckdb.OutOfMemoryException as error:
        raise PrepareProblem("This file is too large for this change.") from error
    finally:
        timer.cancel()
        conn.close()


def _replay(work: _Work, steps: list[dict]) -> list[dict]:
    """Run the steps and return them with a fresh summary for each."""
    done = []

    for step in _in_order(steps):
        try:
            summary, changed = _run(work, step)
        except (PrepareProblem, FormulaProblem) as problem:
            if step["type"] == "column" and step.get("id"):
                raise PrepareProblem(
                    f"“{step['label']}” would stop working. Remove “{step['label']}” first. ({problem})"
                ) from problem
            raise
        done.append({**step, "summary": summary, "changed": changed})

    return done


# ------------------------------------------------------------------
# What the app calls
# ------------------------------------------------------------------

_locks: dict[str, Lock] = {}
_locks_guard = Lock()


@contextmanager
def _only_one(dataset_id: str):
    with _locks_guard:
        lock = _locks.setdefault(dataset_id, Lock())
        if len(_locks) > 5000:
            for key in [k for k, value in _locks.items() if not value.locked() and k != dataset_id]:
                del _locks[key]
    with lock:
        yield


def base_columns(dataset: dict) -> list[dict]:
    """The columns as they were uploaded."""
    return dataset.get("base_columns") or [
        {key: column[key] for key in ("name", "label", "unit")} for column in dataset["columns"]
    ]


def describe(dataset: dict) -> dict:
    """Return the problems that are left, and the steps so far."""
    with open_dataset(data_key(dataset)) as conn:
        problems = find_problems(conn, dataset["columns"], dataset["row_count"])

    return {
        "version": dataset["version"],
        "problems": problems,
        "steps": [
            {key: step[key] for key in ("id", "type", "summary")} for step in dataset["steps"]
        ],
    }


def list_values(dataset: dict, name: str) -> list[dict]:
    """Return the values of a text column, for merging them by hand."""
    column = next((c for c in dataset["columns"] if c["name"] == name), None)

    if not column or column["kind"] != "text" or column.get("formula"):
        raise PrepareProblem("Choose a text column of this file.")

    with open_dataset(data_key(dataset)) as conn:
        return [
            {"value": value, "count": count}
            for value, count in conn.execute(
                f"SELECT {quote(name)}, count(*) FROM {TABLE_NAME} WHERE {quote(name)} IS NOT NULL "
                f"AND length({quote(name)}) <= {MAX_VALUE_LENGTH} GROUP BY 1 "
                f"ORDER BY lower({quote(name)}), 1 LIMIT 1000"
            ).fetchall()
        ]


def preview(dataset: dict, step: Step) -> dict:
    """Try a step in memory and show what it would change."""
    new = step.model_dump()
    measures = {
        column["name"]: column["aggregate"]
        for column in dataset["columns"]
        if column["role"] == "measure"
    }

    with _workspace(dataset) as conn:
        work = _Work(conn, base_columns(dataset))
        cleaning = [s for s in dataset["steps"] if s["type"] != "column"]
        added = [s for s in dataset["steps"] if s["type"] == "column"]

        # A cleaning step runs before the calculated columns, as it will when applied
        _replay(work, cleaning + (added if new["type"] == "column" else []))
        old_table = "old_state"
        conn.execute(f"CREATE TEMP TABLE {old_table} AS SELECT * FROM {work.table}")
        rows_before = work.rows()
        summary, changed = _run(work, new)

        if not changed:
            raise PrepareProblem("This would not change anything.")

        result = {
            "summary": summary,
            "rows_before": rows_before,
            "rows_after": work.rows(),
            **_show_change(work, old_table, new, measures),
        }

        if new["type"] != "column":
            _replay(work, added)  # fails here if a calculated column would break

        return result


def _show_change(work: _Work, old: str, step: dict, measures: dict) -> dict:
    conn, new = work.conn, work.table
    shown = {"removed": None, "changed": None, "added": None, "numbers": []}

    columns = {column["name"]: column for column in work.columns}

    def read(sql: str, labels: list[str], units: list[str | None]) -> dict:
        rows = conn.execute(sql).fetchall()
        return {
            "columns": labels,
            "units": units,
            "rows": [[clean_value(cell) for cell in row] for row in rows],
        }

    if step["type"] == "column":
        column = work.columns[-1]
        names = [*column["uses"][:4], column["name"]]
        target = quote(column["name"])
        shown["added"] = read(
            f"SELECT {', '.join(map(quote, names))} FROM {new} "
            f"ORDER BY {target} IS NULL, _row LIMIT {SAMPLE}",
            [columns[name]["label"] for name in names],
            [columns[name]["unit"] for name in names],
        )
        shown["empty"] = work.one(f"SELECT count(*) - count({target}) FROM {new}")
        return shown

    if step.get("action") == "drop":
        return shown

    if work.rows() < work.one(f"SELECT count(*) FROM {old}"):
        names = [column["name"] for column in work.columns]
        shown["removed"] = read(
            f"SELECT {', '.join(map(quote, names))} FROM {old} WHERE _row NOT IN "
            f"(SELECT _row FROM {new}) ORDER BY _row LIMIT {SAMPLE}",
            [column["label"] for column in work.columns],
            [column["unit"] for column in work.columns],
        )
    else:
        name = quote(step["column"])
        unit = columns[step["column"]]["unit"]
        # The most frequent changes, each with how often it happens
        shown["changed"] = read(
            f"SELECT o.{name}, n.{name}, count(*) FROM {old} o JOIN {new} n USING (_row) "
            f"WHERE o.{name} IS DISTINCT FROM n.{name} GROUP BY 1, 2 ORDER BY 3 DESC, 1 LIMIT 12",
            ["Before", "After", "Rows"],
            [unit, unit, None],
        )

    # The effect on the numbers that people look at
    for column in work.columns:
        if column["name"] not in measures or len(shown["numbers"]) >= 4:
            continue
        if step.get("column") not in {None, column["name"]} and shown["removed"] is None:
            continue
        name = quote(column["name"])
        kinds = ["sum", "avg"] if measures[column["name"]] == "sum" else ["avg"]
        for kind in kinds:
            before, after = (
                clean_value(_plain(work.one(f"SELECT {kind}({name}) FROM {table}")))
                for table in (old, new)
            )
            shown["numbers"].append(
                {
                    "label": f"{'Total' if kind == 'sum' else 'Average'} {soft(column['label'])}",
                    "unit": column["unit"],
                    "before": before,
                    "after": after,
                }
            )

    return shown


def _plain(value):
    return float(value) if value is not None and not isinstance(value, int) else value


def apply_step(dataset_id: str, owner: str, version: str, step: Step) -> dict:
    new = {**step.model_dump(), "id": uuid.uuid4().hex[:8]}

    def change(steps):
        if len(steps) >= MAX_STEPS:
            raise PrepareProblem(f"A file can have {MAX_STEPS} changes. Undo one first.")
        return [*steps, new]

    return _rebuild(dataset_id, owner, version, change, new["id"])


def undo_step(dataset_id: str, owner: str, version: str, step_id: str) -> dict:
    def change(steps):
        left = [step for step in steps if step["id"] != step_id]
        if len(left) == len(steps):
            raise OutOfDate
        return left

    return _rebuild(dataset_id, owner, version, change)


def undo_all(dataset_id: str, owner: str, version: str) -> dict:
    return _rebuild(dataset_id, owner, version, lambda steps: [])


def _rebuild(dataset_id: str, owner: str, version: str, change, new_id: str | None = None) -> dict:
    """Build the data again with a changed list of steps, then switch to it."""
    with _only_one(dataset_id):
        dataset = load_dataset(dataset_id, owner)

        if dataset is None:
            raise FileNotFoundError(dataset_id)
        if dataset["version"] != version:
            raise OutOfDate

        steps = change(dataset["steps"])
        columns = base_columns(dataset)
        old_file = data_path(dataset)
        # The new data goes to a new file. Questions that are running keep the old one.
        next_version = uuid.uuid4().hex[:8] if steps else ""
        updated = {**dataset, "version": next_version, "base_columns": columns}
        new_file = data_path(updated)
        ensure_space(old_file.stat().st_size)

        try:
            if steps:
                with _workspace(dataset, str(new_file)) as conn:
                    work = _Work(conn, columns)
                    steps = _replay(work, _without_id(steps, new_id))
                    added = next((s for s in steps if s.get("new")), None)

                    if added and not added["changed"]:
                        raise PrepareProblem("This would not change anything.")

                    names = ", ".join(quote(column["name"]) for column in work.columns)
                    conn.execute(
                        f"CREATE TABLE {TABLE_NAME} AS SELECT {names} FROM {work.table} ORDER BY _row"
                    )
                    columns = work.columns

            updated["steps"] = [_finished(step) for step in steps]
            updated["notes"] = clean_notes(dataset["notes"])
            updated["ideas"] = None  # they were based on the old data
            refresh(updated, columns)
            save_details(updated)
        except BaseException:
            if steps:
                remove_file(new_file)
            raise

        if dataset["version"]:
            remove_file(old_file)

        return updated


def _without_id(steps: list[dict], new_id: str | None) -> list[dict]:
    """Mark the new step, so that its own error is shown as it is."""
    return [
        {**{k: v for k, v in step.items() if k != "id"}, "new": True, "key": step["id"]}
        if step["id"] == new_id
        else step
        for step in steps
    ]


def _finished(step: dict) -> dict:
    step = dict(step)
    if step.pop("new", False):
        step["id"] = step.pop("key")
    return step


def save_ideas(dataset: dict, ideas: dict) -> bool:
    """Keep ideas with the file, unless the file was changed or deleted meanwhile."""
    with _only_one(dataset["id"]):
        current = load_dataset(dataset["id"], dataset["owner"])
        if current is None or current["version"] != dataset["version"]:
            return False
        save_details({**current, "ideas": ideas})
        return True
