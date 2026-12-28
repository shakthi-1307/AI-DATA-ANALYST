"""Works out plain comparisons in a query result, so the AI does not have to.

An AI reads a table of numbers badly: it may say that the wrong city leads.
These facts are calculated by code and given to the AI together with the rows.
"""

import math
import re
from statistics import NormalDist

from backend.overview import format_number

ADDITIVE_BLOCKERS = ("avg", "average", "mean", "rate", "ratio", "pct", "percent", "share", "per_")


def find_facts(result: dict) -> list[str]:
    """Return short, true sentences about a described result."""
    chart = result["chart"]

    if not chart:
        return []

    column = next(c for c in result["columns"] if c["name"] == chart["value"])
    rows = [row for row in result["rows"] if row[chart["value"]] is not None]
    unit = column["unit"]
    # Adding up averages or percentages would give a wrong total
    can_add = unit != "%" and not any(
        word in chart["value"].lower() for word in ADDITIVE_BLOCKERS
    )

    if len(rows) < 2:
        return []

    if not chart["series"]:
        points = [(str(row[chart["label"]]), row[chart["value"]]) for row in rows]
        facts = _compare(points, unit, "")
        if chart["type"] == "line":
            facts.append(_change(points, unit, ""))
        return facts

    groups = {}
    for row in rows:
        groups.setdefault(str(row[chart["series"]]), []).append(
            (str(row[chart["label"]]), row[chart["value"]])
        )

    facts = []

    if can_add and not result["truncated"]:
        totals = [(name, sum(value for _, value in points)) for name, points in groups.items()]
        listed = ", ".join(
            f"{name} {format_number(value, unit)}"
            for name, value in sorted(totals, key=lambda item: -item[1])
        )
        facts.append(f"Totals over all rows shown: {listed}.")
        facts += _compare(totals, unit, "Overall, ")

    label, series = chart["label"], chart["series"]
    best = max(rows, key=lambda row: row[chart["value"]])
    facts.append(
        f"The highest single value is {format_number(best[chart['value']], unit)}, "
        f"for {best[series]} in {best[label]}."
    )

    for name, points in groups.items():
        (top_label, top), (low_label, low) = (
            max(points, key=lambda item: item[1]),
            min(points, key=lambda item: item[1]),
        )
        facts.append(
            f"{name}: highest {format_number(top, unit)} in {top_label}, "
            f"lowest {format_number(low, unit)} in {low_label}."
        )

    # "Mumbai leads" and "Mumbai leads every month" are different claims
    winners = {}
    for period in sorted({str(row[label]) for row in rows}):
        inside = [row for row in rows if str(row[label]) == period]
        winner = max(inside, key=lambda row: row[chart["value"]])
        winners.setdefault(str(winner[series]), []).append(period)

    periods = sum(len(found) for found in winners.values())
    counts = ", ".join(
        f"{name} in {len(found)} of {periods}"
        for name, found in sorted(winners.items(), key=lambda item: -len(item[1]))
    )
    facts.append(f"Highest within each {label}: {counts}.")

    if chart["type"] == "line":
        facts += [_change(points, unit, f"{name}: ") for name, points in groups.items()]

    return facts


def could_be_chance(result: dict) -> bool:
    """True if the highest rate may only be luck, because its group is small.

    17 returns in 116 orders looks bad next to an average of 8%. But among 18
    groups, one is likely to look like that by luck. This runs a two-proportion
    test of the top group against all others, corrected for the number of groups.
    """
    chart, sql = result["chart"], result["sql"].lower()
    rows = result["rows"]

    # Only for rates such as "returned / all", where the group size is known
    if (
        not chart
        or chart["series"]
        or not re.search(r"\bfilter\b|\bcase\b|count_if", sql)
        or not re.search(r"(rate|pct|percent)", chart["value"].lower())
        or any(not isinstance(row.get("row_count"), int) for row in rows)
        or any(not 0 <= (row[chart["value"]] or 0) <= 100 for row in rows)
    ):
        return False

    # Shares of one total add up to 100, and are not rates
    if abs(sum(row[chart["value"]] or 0 for row in rows) - 100) < 1:
        return False

    top = max(rows, key=lambda row: row[chart["value"]] or 0)
    others = [row for row in rows if row is not top]
    size, rest = top["row_count"], sum(row["row_count"] for row in others)

    if not size or not rest:
        return True

    hits = size * (top[chart["value"]] or 0) / 100
    other_hits = sum(row["row_count"] * (row[chart["value"]] or 0) / 100 for row in others)
    average = (hits + other_hits) / (size + rest)
    spread = math.sqrt(average * (1 - average) * (1 / size + 1 / rest))

    if not spread:
        return True

    z = (hits / size - other_hits / rest) / spread
    return 2 * (1 - NormalDist().cdf(abs(z))) * len(rows) > 0.05


def _compare(points: list[tuple], unit: str | None, start: str) -> list[str]:
    ranked = sorted(points, key=lambda item: -item[1])
    (first, high), (second, next_high), (last, low) = ranked[0], ranked[1], ranked[-1]

    if high == next_high:
        return [f"{start}{first} and {second} share the highest value, {format_number(high, unit)}."]

    gap = f"{format_number(round(high - next_high, 2), unit)}"

    if next_high > 0:
        percent = 100 * (high - next_high) / next_high
        size = "a small lead" if percent < 5 else "a clear lead" if percent >= 15 else "a moderate lead"
        gap += f" or {percent:.1f}%, {size}"

    facts = [
        f"{start}{first} is the highest at {format_number(high, unit)}. "
        f"{second} is second at {format_number(next_high, unit)}. The gap is {gap}."
    ]

    if len(ranked) > 2:
        facts.append(f"{start}{last} is the lowest at {format_number(low, unit)}.")

    return facts


def _change(points: list[tuple], unit: str | None, start: str) -> str:
    ordered = sorted(points)
    (first, old), (last, new) = ordered[0], ordered[-1]
    text = f"{start}from {first} to {last} the value went from {format_number(old, unit)} to {format_number(new, unit)}"
    return f"{text}, a change of {100 * (new - old) / old:+.1f}%." if old > 0 else f"{text}."
