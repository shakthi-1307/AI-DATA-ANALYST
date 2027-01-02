"""Finds things in a file that may need cleaning. It only reports, never changes.

Each problem comes with fixes to choose from. Whether a value is wrong is a
judgement: two equal rows can be a mistake or two real orders. So the user decides.
"""

import re
import unicodedata

from backend.config import TABLE_NAME
from backend.ingest import quote
from backend.profile import words_of
from backend.values import clean_value

MAX_SPELLINGS = 1000  # different values in a column that are compared
MAX_TYPO_VALUES = 300
MAX_VALUE_LENGTH = 200

# Different names for the same thing. A group counts only if the file uses two of them.
SAME_NAMES = [
    ["Bengaluru", "Bangalore"], ["Mumbai", "Bombay"], ["Chennai", "Madras"],
    ["Kolkata", "Calcutta"], ["Gurugram", "Gurgaon"], ["Mysuru", "Mysore"],
    ["Pune", "Poona"], ["Thiruvananthapuram", "Trivandrum"], ["Kochi", "Cochin"],
    ["Vadodara", "Baroda"], ["Puducherry", "Pondicherry"], ["Prayagraj", "Allahabad"],
    ["Kozhikode", "Calicut"], ["Mangaluru", "Mangalore"], ["Varanasi", "Banaras", "Benares"],
    ["Tiruchirappalli", "Trichy"], ["Visakhapatnam", "Vizag"], ["Odisha", "Orissa"],
    ["United States", "USA", "US", "U.S.", "U.S.A.", "United States of America"],
    ["United Kingdom", "UK", "U.K."], ["United Arab Emirates", "UAE", "U.A.E."],
]  # fmt: skip

# Short answers. These are used only if the column holds nothing else.
SHORT_ANSWERS = [
    [{"yes", "y", "true", "t"}, {"no", "n", "false", "f"}],
    [{"male", "m", "man"}, {"female", "f", "woman"}, {"other", "o"}],
]


def spelling_key(value: str) -> str:
    """Return the same key for "New  York", "new-york" and "NEW YORK".

    Signs at the ends and between digits stay, because A+ is not A and 1.5 is not 15.
    """
    text = unicodedata.normalize("NFKD", value.casefold())
    # Accents are dropped from Latin letters only. In Tamil and Hindi such marks are vowels.
    text = "".join(
        char for i, char in enumerate(text)
        if not (unicodedata.combining(char) and i and text[i - 1].isascii())
    )
    text = " ".join(text.split())
    return re.sub(r"(?<=[^\W\d_])[\s\-_.'’&]+(?=\w)|(?<=\d)[\s\-_]+(?=[^\W\d_])", "", text)


def distance(a: str, b: str, limit: int) -> int:
    """Count the typing errors between two words, where a swap counts as one."""
    if abs(len(a) - len(b)) > limit:
        return limit + 1

    older, previous = None, list(range(len(b) + 1))

    for i, x in enumerate(a, start=1):
        current = [i]
        for j, y in enumerate(b, start=1):
            cost = min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + (x != y))
            if older and j > 1 and x == b[j - 2] and a[i - 2] == y:
                cost = min(cost, older[j - 2] + 1)
            current.append(cost)
        if min(current) > limit:
            return limit + 1
        older, previous = previous, current

    return previous[-1]


def find_problems(conn, columns: list[dict], row_count: int, table: str = TABLE_NAME) -> list[dict]:
    """Return the problems of the original columns, the most important first."""
    own = [column for column in columns if not column.get("formula")]
    problems = []
    copies = _find_copies(conn, own, row_count, table)

    if copies:
        problems.append(copies)

    for column in own:
        found = _find_spellings(conn, column, table)
        if found:
            problems.append(found)

    for column in own:
        found = _find_outliers(conn, column, table)
        if found:
            problems.append(found)

    for column in own:
        if column["missing"]:
            problems.append(_describe_missing(column, row_count, len(own)))

    return problems


def _find_copies(conn, columns: list[dict], row_count: int, table: str) -> dict | None:
    names = ", ".join(quote(column["name"]) for column in columns)
    different = conn.execute(f"SELECT count(*) FROM (SELECT DISTINCT {names} FROM {table})").fetchone()[0]
    extra = row_count - different

    if not extra:
        return None

    has_id = any(column["role"] == "id" for column in columns)

    return {
        "id": "duplicates",
        "type": "duplicates",
        "title": "1 row is an exact copy of another row"
        if extra == 1
        else f"{extra:,} rows are exact copies of another row",
        "detail": "Copies make totals too high."
        if has_id
        else "Copies make totals too high. But this file has no ID column, so two equal rows "
        "can also be two real entries.",
        "count": extra,
    }


def _values(conn, column: dict, table: str) -> dict[str, int]:
    name = quote(column["name"])
    return dict(
        conn.execute(
            f"SELECT {name}, count(*) FROM {table} WHERE {name} IS NOT NULL "
            f"AND length({name}) <= {MAX_VALUE_LENGTH} GROUP BY 1 ORDER BY 2 DESC, 1"
        ).fetchall()
    )


def _find_spellings(conn, column: dict, table: str) -> dict | None:
    if (
        column["kind"] != "text"
        or column["role"] == "id"
        or not 2 <= column["distinct"] <= MAX_SPELLINGS
    ):
        return None

    counts = _values(conn, column, table)
    # kind of each group: how sure we are that the values mean the same
    groups = [{"kind": "case", "values": values} for values in _group(counts, spelling_key)]
    groups = _join_known_names(groups, counts)
    groups = _join_typos(groups, counts)
    found = [
        {
            "kind": group["kind"],
            "to": _best_name(group, counts),
            "values": [{"value": value, "count": counts[value]} for value in group["values"]],
        }
        for group in groups
        if len(group["values"]) > 1
    ]

    if not found:
        return None

    order = {"case": 0, "known": 1, "typo": 2}
    found.sort(key=lambda group: (order[group["kind"]], -sum(v["count"] for v in group["values"])))

    return {
        "id": f"spelling:{column['name']}",
        "type": "spelling",
        "column": column["name"],
        "label": column["label"],
        "title": f"{len(found)} value{'s' if len(found) > 1 else ''} in “{column['label']}” "
        f"{'are' if len(found) > 1 else 'is'} written in more than one way",
        "detail": "Each way of writing counts as a separate group in charts and answers.",
        "groups": found[:50],
        "count": len(found),
    }


def _group(counts: dict, key) -> list[list[str]]:
    groups: dict[str, list[str]] = {}
    for value in counts:
        groups.setdefault(key(value) or value, []).append(value)
    return list(groups.values())


def _join_known_names(groups: list[dict], counts: dict) -> list[dict]:
    lowered = {value.lower() for value in counts}
    sets = [{spelling_key(name) for name in names} for names in SAME_NAMES]

    for answers in SHORT_ANSWERS:
        if len(lowered) > 2 and lowered <= set().union(*answers):
            sets += answers

    for names in sets:
        same = [g for g in groups if spelling_key(g["values"][0]) in names]
        if len(same) > 1:
            groups = [g for g in groups if g not in same]
            groups.append(
                {"kind": "known", "values": [value for g in same for value in g["values"]]}
            )

    return groups


def _join_typos(groups: list[dict], counts: dict) -> list[dict]:
    if len(groups) > MAX_TYPO_VALUES:
        return groups

    def size(group):
        return sum(counts[value] for value in group["values"])

    ordered = sorted(groups, key=size, reverse=True)
    keys = {id(group): spelling_key(group["values"][0]) for group in ordered}
    joined = set()

    # A rare value that looks like a common one is probably a typing error
    for rare in reversed(ordered):
        word = keys[id(rare)]
        if len(word) < 5 or any(char.isdigit() for char in word):
            continue

        for common in ordered:
            other = keys[id(common)]
            if common is rare or id(common) in joined or size(rare) > max(1, 0.1 * size(common)):
                continue
            if size(common) < 3 or any(char.isdigit() for char in other) or word[0] != other[0]:
                continue
            # "Product A" and "Product B" differ in one letter, but on purpose
            if _differs_in_short_word(rare["values"][0], common["values"][0]):
                continue
            limit = 2 if min(len(word), len(other)) >= 9 else 1
            if distance(word, other, limit) <= limit:
                common["values"] = common["values"] + rare["values"]
                common["kind"] = "typo"
                joined.add(id(rare))
                break

    return [group for group in ordered if id(group) not in joined]


def _differs_in_short_word(a: str, b: str) -> bool:
    first, second = a.lower().split(), b.lower().split()
    return len(first) == len(second) and any(
        x != y and min(len(x), len(y)) <= 3 for x, y in zip(first, second)
    )


def _best_name(group: dict, counts: dict) -> str:
    """Suggest the most common way of writing, and the tidiest among equals."""

    def rank(value):
        tidy = value[:1].isupper() and not value.isupper()
        return (counts[value], len(value) > 1, tidy, value.isupper(), -len(value))

    # "Yes" is clearer than "Y", even if Y is more common
    if group["kind"] == "known" and any(len(value) == 1 for value in group["values"]):
        return max((v for v in group["values"] if len(v) > 1), key=rank, default=max(group["values"], key=rank))

    return max(group["values"], key=rank)


def _find_outliers(conn, column: dict, table: str) -> dict | None:
    if column["role"] != "measure":
        return None

    name = quote(column["name"])
    filled = conn.execute(f"SELECT count({name}) FROM {table}").fetchone()[0]
    low = high = None

    if "age" in words_of(column["name"]) and column["unit"] is None:
        low, high = 0, 120
        reason = "An age is normally between 0 and 120, so this is probably a typing error."
    elif filled >= 20:
        first, third = conn.execute(
            f"SELECT quantile_cont({name}, 0.25), quantile_cont({name}, 0.75) FROM {table}"
        ).fetchone()
        spread = float(third) - float(first)
        if spread <= 0:
            return None
        low, high = float(first) - 5 * spread, float(third) + 5 * spread
        reason = (
            "They are far away from all other values. They can still be real, such as one "
            "very large sale, so check before you change anything."
        )
    else:
        return None

    outside = f"({name} < {low!r} OR {name} > {high!r})"
    count = conn.execute(f"SELECT count(*) FROM {table} WHERE {outside}").fetchone()[0]

    # Many far-away values mean that the data is simply uneven, not wrong.
    # An impossible age stays impossible, unless most of the column looks like that.
    most = 0.5 * filled if (low, high) == (0, 120) else max(1, 0.02 * filled)

    if not count or count > most:
        return None

    examples = [
        clean_value(row[0])
        for row in conn.execute(
            f"SELECT DISTINCT {name} FROM {table} WHERE {outside} ORDER BY abs({name}) DESC LIMIT 5"
        ).fetchall()
    ]

    return {
        "id": f"outliers:{column['name']}",
        "type": "outliers",
        "column": column["name"],
        "label": column["label"],
        "unit": column["unit"],
        "title": f"{count:,} value{'s' if count > 1 else ''} in “{column['label']}” "
        f"look{'' if count > 1 else 's'} unusual",
        "detail": reason
        if count > 1
        else reason.replace("They are", "It is").replace("They can", "It can"),
        "examples": examples,
        "low": low,
        "high": high,
        "count": count,
    }


def _describe_missing(column: dict, row_count: int, column_count: int) -> dict:
    missing = column["missing"]
    everything = missing == row_count
    actions = []

    if not everything:
        if column["role"] == "measure":
            actions += ["median", "mean", "zero"]
        elif column["kind"] == "text":
            actions += ["unknown"]
        if column["role"] in {"category", "year"}:
            actions += ["common"]
        if column["kind"] in {"number", "text"}:
            actions += ["value"]
        actions += ["remove"]
    if column_count > 1:
        actions += ["drop"]

    share = 100 * missing / row_count
    shown = "all" if everything else f"{share:.0f}%" if share >= 1 else "less than 1%"

    return {
        "id": f"missing:{column['name']}",
        "type": "missing",
        "column": column["name"],
        "label": column["label"],
        "kind": column["kind"],
        "title": f"“{column['label']}” is empty in every row"
        if everything
        else f"{missing:,} value{'s are' if missing > 1 else ' is'} missing in “{column['label']}”",
        "detail": "This column adds nothing, so it can be removed."
        if everything
        else f"That is {shown} of the rows. Totals and averages already leave out empty "
        "values, so you can also keep them empty.",
        "actions": actions,
        "count": missing,
    }
