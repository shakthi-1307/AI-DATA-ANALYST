"""Finds sentences that use a real number for a wrong claim.

"Bangalore peaked at ₹2,71,906" passes a number check when that amount is in the
table, although Bangalore's real peak is higher. This check reads what is said
about each name and compares it with the highest and lowest values in the data.
"""

import re

from backend.number_check import NUMBER, SCALES
from backend.overview import format_number

HIGH = re.compile(r"\b(peak(?:s|ed)?|highest|largest|biggest|maximum|record)\b", re.I)
LOW = re.compile(r"\b(lowest|smallest|minimum|weakest)\b", re.I)
LEADS = re.compile(
    r"^\W*(?:s\b)?\W*(?:\w+\W+){0,3}?(?:leads|is\s+(?:the\s+)?(?:highest|leader|largest|top)"
    r"|(?:has|had|records?|shows?)\s+the\s+(?:highest|largest|most))\b",
    re.I,
)
# These words mean that something else is compared
OTHER = re.compile(
    r"\b(second|third|next|overall|total|combined|among|average|mean|growth|increase|decrease|"
    r"rise|drop|gap|difference|not|month|each|every|in\s+\w+\s+of|"
    r"of\s+(?:the|all)\s+(?:two|three|four|five|\d+|cities|groups))\b",
    re.I,
)


def find_wrong_claims(text: str, results: list[dict]) -> list[str]:
    """Return one correction for each claim that the data contradicts."""
    if not results or not results[-1]["chart"]:
        return []

    result = results[-1]
    chart = result["chart"]
    column = next(c for c in result["columns"] if c["name"] == chart["value"])
    group = chart["series"] or (chart["label"] if chart["type"] == "bar" else None)

    if not group:
        return []

    points: dict[str, list[tuple]] = {}
    for row in result["rows"]:
        if row[chart["value"]] is not None and row[group] is not None:
            points.setdefault(str(row[group]), []).append(
                (row[chart["value"]], str(row[chart["label"]]))
            )

    if len(points) < 2:
        return []

    corrections = []

    for name, part in _parts_about(text, list(points)):
        if chart["series"]:
            wrong = _check_extreme(name, part, points[name], column["unit"])
        else:
            wrong = _check_leader(name, part, points, result, column["unit"])
        if wrong and wrong not in corrections:
            corrections.append(wrong)

    return corrections


def _parts_about(text: str, names: list[str]):
    """Split the text into (name, what is said until the next name or full stop)."""
    text = text.replace("*", "").replace("_", " ")
    pattern = re.compile(
        r"(?<!\w)(" + "|".join(re.escape(n) for n in sorted(names, key=len, reverse=True)) + r")(?!\w)",
        re.I,
    )
    originals = {name.lower(): name for name in names}

    for sentence in re.split(r"(?<!\d)[.;](?=\s|$)|(?<=\d)[.;](?=\s|$)|\n", text):
        found = list(pattern.finditer(sentence))
        for position, match in enumerate(found):
            end = found[position + 1].start() if position + 1 < len(found) else len(sentence)
            yield originals[match[1].lower()], sentence[match.end() : end]


def _check_extreme(name: str, part: str, values: list[tuple], unit) -> str | None:
    """Check "Bangalore's peak is ₹2,71,906" when a name has many values."""
    high, low = HIGH.search(part), LOW.search(part)

    if bool(high) == bool(low) or re.search(r"\bof\s+(?:the|all)\s+(?:two|three|four|five)\b", part, re.I):
        return None

    said = [
        float(match[1].replace(",", "")) * SCALES.get((match[2] or "").lower(), 1)
        for match in NUMBER.finditer(part)
    ]
    claimed = [
        value for value, _ in values if any(abs(value - number) <= 0.5 for number in said)
    ]

    if len(claimed) != 1:
        return None

    right, where = max(values) if high else min(values)

    if claimed[0] == right:
        return None

    word = "highest" if high else "lowest"
    return (
        f"The {word} value for {name} is {format_number(right, unit)}, in {where}. "
        f"It is not {format_number(claimed[0], unit)}."
    )


def _check_leader(name: str, part: str, points: dict, result: dict, unit) -> str | None:
    """Check "Mumbai has the highest sales" when every name has one value."""
    numbers = [
        c for c in result["columns"] if c["kind"] == "number" and "count" not in c["name"].lower()
    ]
    start = LEADS.match(part)

    # With two measures it is not clear which one the sentence is about
    if len(numbers) != 1 or not start or OTHER.search(part[: start.end() + 12].replace("total", "")):
        return None

    leader = max(points, key=lambda key: points[key][0][0])

    if points[name][0][0] == points[leader][0][0]:
        return None

    return (
        f"The highest is {leader} at {format_number(points[leader][0][0], unit)}, "
        f"not {name} at {format_number(points[name][0][0], unit)}."
    )
