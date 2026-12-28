import os

import pytest

from scripts.db_mcp_server import validate_query_schema, validate_sql

VALID = [
    "SELECT * FROM products",
    "SELECT * FROM products;",
    """
    SELECT p.category, SUM(oi.quantity)
    FROM products p
    JOIN order_items oi ON p.product_id = oi.product_id
    GROUP BY p.category
    """,
    "WITH a AS (SELECT 1 AS x) SELECT * FROM a",
    "SELECT 1 UNION SELECT 2",
]
INVALID = [
    "DELETE FROM products",
    "UPDATE products SET price = 100",
    "SELECT * FROM products; DROP TABLE products;",
    "SELECT * INTO new_table FROM products",
    "SELECT FROM WHERE",
    "WITH d AS (DELETE FROM products RETURNING *) SELECT * FROM d",
    "",
]


@pytest.mark.parametrize("sql", VALID)
def test_safe_queries_pass(sql):
    assert validate_sql(sql)[0] is True


@pytest.mark.parametrize("sql", INVALID)
def test_unsafe_queries_are_refused(sql):
    assert validate_sql(sql)[0] is False


@pytest.mark.skipif(
    not os.getenv("RUN_POSTGRES_TESTS"),
    reason="Set RUN_POSTGRES_TESTS=1 to test against the PostgreSQL database",
)
@pytest.mark.parametrize(
    "sql, expected",
    [
        ("SELECT product_name FROM products", True),
        ("SELECT nonexistent_column FROM products", False),
        ("SELECT * FROM nonexistent_table", False),
    ],
)
def test_schema_validation(sql, expected):
    assert validate_query_schema(sql)[0] is expected
