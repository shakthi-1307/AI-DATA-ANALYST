"""Decides whether a piece of SQL is safe to run."""

import sqlglot
from sqlglot import exp

FORBIDDEN = (
    exp.Insert,
    exp.Update,
    exp.Delete,
    exp.Create,
    exp.Drop,
    exp.Alter,
    exp.Command,
    exp.Merge,
    exp.Transaction,
    exp.Commit,
    exp.Rollback,
    exp.Set,
    exp.Use,
    exp.Copy,
)

# Functions that may be used like a table: SELECT * FROM range(5)
SAFE_TABLE_FUNCTIONS = {"range", "generate_series", "unnest"}


def validate_sql(
    sql: str,
    dialect: str = "postgres",
    allowed_tables: set[str] | None = None,
):
    """Return (is_valid, message). Only one plain SELECT statement passes.

    With allowed_tables, the query may read those tables and nothing else.
    """
    try:
        statements = sqlglot.parse(sql, read=dialect)

        # A trailing semicolon or comment is parsed as an empty statement
        statements = [
            item
            for item in statements
            if item is not None and not isinstance(item, exp.Semicolon)
        ]

        if len(statements) != 1:
            return False, "Only one SQL statement is allowed."

        expression = statements[0]

        if not isinstance(
            expression, (exp.Select, exp.Union, exp.Intersect, exp.Except)
        ):
            return False, "Only SELECT queries are allowed."

        if any(expression.find_all(*FORBIDDEN)):
            return False, "Unsafe SQL operation detected."

        if any(expression.find_all(exp.Into)):
            return False, "SELECT INTO is not allowed."

        if allowed_tables is not None:
            return _check_tables(expression, allowed_tables)

        return True, "SQL validation successful."

    except Exception as error:
        return False, f"Invalid SQL : {error}"


def _check_tables(expression, allowed_tables: set[str]):
    allowed = {name.lower() for name in allowed_tables}
    allowed |= {cte.alias_or_name.lower() for cte in expression.find_all(exp.CTE)}

    for table in expression.find_all(exp.Table):
        source = table.this

        if isinstance(source, exp.Identifier):
            if table.db or table.catalog or source.name.lower() not in allowed:
                return False, (
                    f"Table '{table.sql()}' is not available. "
                    f"Use only: {', '.join(sorted(allowed_tables))}."
                )
            continue

        name = source.name if isinstance(source, exp.Anonymous) else source.sql_name()

        if name.lower() not in SAFE_TABLE_FUNCTIONS:
            return False, f"The table function '{name}' is not allowed."

    return True, "SQL validation successful."
