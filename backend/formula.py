"""Turns a user's formula, such as quantity * unit_price, into safe SQL.

A formula is only a calculation on the columns of one row. Everything else,
such as reading another table or a file, is refused because only the parts
listed here are allowed.
"""

import difflib

import sqlglot
from sqlglot import exp

from backend.ingest import quote

ALLOWED = (
    exp.Column, exp.Identifier, exp.Literal, exp.Boolean, exp.Null, exp.Paren, exp.Var,
    exp.Add, exp.Sub, exp.Mul, exp.Div, exp.Mod, exp.Neg,
    exp.EQ, exp.NEQ, exp.GT, exp.GTE, exp.LT, exp.LTE, exp.Is, exp.In, exp.Between,
    exp.And, exp.Or, exp.Not, exp.Like, exp.ILike, exp.Case, exp.If,
    exp.Round, exp.Abs, exp.Floor, exp.Ceil, exp.Least, exp.Greatest, exp.Coalesce,
    exp.Nullif, exp.Upper, exp.Lower, exp.Trim, exp.Length, exp.Concat, exp.DPipe,
    exp.Year, exp.Quarter, exp.Month, exp.Week, exp.Day, exp.Dayname, exp.Monthname,
    exp.DateDiff, exp.TimestampTrunc, exp.DateTrunc,
)  # fmt: skip
MAX_LENGTH = 1000
MAX_PARTS = 200


class FormulaProblem(ValueError):
    """The formula cannot be used. The message is shown to the user."""


def parse_formula(text: str, columns: list[dict]) -> exp.Expression:
    """Check a formula and return it with exact, quoted column names."""
    text = text.strip().removeprefix("=").strip()

    if not text:
        raise FormulaProblem("Write a formula first.")
    if len(text) > MAX_LENGTH:
        raise FormulaProblem("This formula is too long.")

    try:
        statements = sqlglot.parse(f"SELECT {text}", read="duckdb")
    except (sqlglot.errors.SqlglotError, RecursionError) as error:
        raise FormulaProblem(
            "This formula is not complete. Check the brackets, quotes and signs."
        ) from error

    select = statements[0] if len(statements) == 1 else None

    if (
        not isinstance(select, exp.Select)
        or len(select.expressions) != 1
        or any(value for key, value in select.args.items() if key != "expressions")
    ):
        raise FormulaProblem("Write one calculation only, such as quantity * unit_price.")

    formula = select.expressions[0]

    if isinstance(formula, exp.Alias):
        raise FormulaProblem("Leave out “AS name”. The name has its own field.")

    parts = list(formula.walk())

    if len(parts) > MAX_PARTS:
        raise FormulaProblem("This formula is too long.")

    for part in parts:
        if not isinstance(part, ALLOWED):
            if isinstance(part, exp.AggFunc):
                raise FormulaProblem(
                    f"{part.sql_name()} works on many rows. A new column is calculated "
                    "for one row at a time. Ask a question to get totals and averages."
                )
            name = part.name if isinstance(part, exp.Anonymous) else part.sql_name() if isinstance(part, exp.Func) else ""
            raise FormulaProblem(
                f"“{name}” cannot be used in a formula." if name
                else "Only calculations on the columns of this file are possible."
            )

    by_name = {column["name"].lower(): column["name"] for column in columns}
    by_name |= {column["label"].lower(): column["name"] for column in columns if column["label"].lower() not in by_name}

    for column in formula.find_all(exp.Column):
        name = column.name

        if column.table or name.lower() not in by_name:
            close = difflib.get_close_matches(name.lower(), by_name, n=1)
            hint = f" Did you mean {by_name[close[0]]}?" if close else ""
            tip = " Put text in single quotes, like 'Mumbai'." if not close else ""
            raise FormulaProblem(f"There is no column called “{column.sql()}”.{hint}{tip}")

        column.set("this", exp.to_identifier(by_name[name.lower()], quoted=True))

    if not formula.find(exp.Column):
        raise FormulaProblem("Use at least one column, so the result differs per row.")

    return formula


def used_columns(formula: exp.Expression) -> list[str]:
    return list(dict.fromkeys(column.name for column in formula.find_all(exp.Column)))


def to_sql(formula: exp.Expression) -> str:
    """Write the formula as SQL in which a division by zero gives an empty value."""

    def protect(node):
        if isinstance(node, (exp.Div, exp.Mod)):
            divisor = exp.Nullif(this=exp.Paren(this=node.expression), expression=exp.Literal.number(0))
            return type(node)(this=node.this, expression=divisor, **{
                key: value for key, value in node.args.items() if key not in {"this", "expression"}
            })
        return node

    return formula.copy().transform(protect).sql(dialect="duckdb", comments=False)


def finish_sql(sql: str, type_name: str) -> str:
    """Give the result a type that the rest of the app understands."""
    kind = type_name.upper()

    if kind == "BOOLEAN":
        return f"CASE WHEN ({sql}) THEN 'Yes' WHEN NOT ({sql}) THEN 'No' END"
    if kind.startswith(("DECIMAL", "DOUBLE", "FLOAT", "HUGEINT", "UHUGEINT", "BIGNUM")):
        number = f"CAST(({sql}) AS DOUBLE)"
        return f"CASE WHEN isfinite({number}) THEN {number} END"
    if kind.endswith("INT") or kind == "INTEGER":
        return f"CAST(({sql}) AS BIGINT)"
    if kind == "VARCHAR":
        return f"nullif(trim({sql}), '')"
    if kind in {"DATE", "TIMESTAMP"}:
        return f"({sql})"

    raise FormulaProblem("The result of this formula is not a number, a text or a date.")


def find_unit(formula: exp.Expression, units: dict[str, str | None]) -> str | None:
    """Work out the unit: quantity × ₹ is ₹, but ₹ ÷ ₹ has none."""

    def unit_of(node):
        if isinstance(node, exp.Column):
            return units.get(node.name)
        if isinstance(node, (exp.Paren, exp.Neg, exp.Round, exp.Abs, exp.Floor, exp.Ceil, exp.Coalesce)):
            return unit_of(node.this)
        if isinstance(node, (exp.Add, exp.Sub)):
            left, right = unit_of(node.this), unit_of(node.expression)
            if left == right:
                return left
            # 5 + price keeps the unit, but price + quantity makes no sense
            if isinstance(node.this, exp.Literal):
                return right
            return left if isinstance(node.expression, exp.Literal) else None
        if isinstance(node, (exp.Mul, exp.Div)):
            left, right = unit_of(node.this), unit_of(node.expression)
            left, right = (None if unit == "%" else unit for unit in (left, right))
            if isinstance(node, exp.Div):
                return left if not right else None
            return None if left and right else left or right
        if isinstance(node, (exp.Least, exp.Greatest)):
            found = {unit_of(item) for item in [node.this, *node.expressions]}
            return found.pop() if len(found) == 1 else None
        if isinstance(node, exp.Case):
            results = [branch.args.get("true") for branch in node.args.get("ifs", [])]
            results += [node.args["default"]] if node.args.get("default") else []
            found = {unit_of(item) for item in results if not isinstance(item, (exp.Literal, exp.Null))}
            return found.pop() if len(found) == 1 else None
        return None

    return unit_of(formula)


def plain_formula(formula: exp.Expression, labels: dict[str, str]) -> str:
    """Write the formula with the column labels, to show it to people."""
    groups = _plain_groups(formula, labels)
    if groups:
        return groups

    def rename(node):
        if isinstance(node, exp.Column):
            return exp.Var(this=labels.get(node.name, node.name))
        return node

    text = formula.copy().transform(rename).sql(dialect="duckdb", comments=False)
    return text.replace(" * ", " × ").replace(" / ", " ÷ ")


def _plain_groups(formula: exp.Expression, labels: dict[str, str]) -> str | None:
    """Describe a formula that only sorts one number into named groups."""
    if not isinstance(formula, exp.Case) or formula.this:
        return None

    first, *limits = formula.args["ifs"]
    rest = formula.args.get("default")
    column = first.this.this if isinstance(first.this, exp.Is) else None
    if not (
        isinstance(column, exp.Column)
        and isinstance(first.this.expression, exp.Null)
        and isinstance(first.args["true"], exp.Null)
        and limits
        and isinstance(rest, exp.Literal)
    ):
        return None

    parts = []
    for limit in limits:
        test, name = limit.this, limit.args["true"]
        if not (isinstance(test, exp.LT) and test.this == column and isinstance(name, exp.Literal)):
            return None
        if list(test.expression.find_all(exp.Column)):
            return None
        parts.append(f"below {test.expression.sql(dialect='duckdb')} is “{name.name}”")

    label = labels.get(column.name, column.name)
    return f"{label} in groups: {', '.join(parts)}, the rest is “{rest.name}”"


__all__ = [
    "FormulaProblem", "find_unit", "finish_sql", "parse_formula", "plain_formula",
    "quote", "to_sql", "used_columns",
]  # fmt: skip
