import pytest

from backend import query
from backend.query import QueryError, run_query


def test_query_returns_rows(sales):
    result = run_query(
        sales["id"],
        "SELECT city, SUM(quantity * unit_price) AS total FROM uploaded_data "
        "GROUP BY city ORDER BY total DESC",
    )
    assert result["rows"] == [
        {"city": "Mumbai", "total": 27000},
        {"city": "Chennai", "total": 15000},
        {"city": "Delhi", "total": 4500},
    ]


@pytest.mark.parametrize(
    "sql",
    [
        "DROP TABLE uploaded_data",
        "DELETE FROM uploaded_data",
        "SELECT 1; SELECT 2",
        "ATTACH 'other.duckdb'",
        "SET enable_external_access = true",
        "COPY uploaded_data TO 'out.csv'",
        "PRAGMA database_list",
        "INSTALL httpfs",
        "SELECT * FROM read_csv('/etc/passwd')",
        "SELECT * FROM read_text('.env')",
        "SELECT * FROM '/etc/passwd'",
        "SELECT * FROM glob('*')",
        "SELECT * FROM duckdb_databases()",
        "SELECT * FROM information_schema.tables",
        "SELECT * FROM main.uploaded_data JOIN other ON true",
        "SELECT (SELECT content FROM read_text('.env'))",
        "WITH x AS (SELECT * FROM read_csv('a.csv')) SELECT * FROM x",
        "SELECT * FROM uploaded_data, 'secret.csv'",
        "SELECT * FROM query('SELECT 1')",
    ],
)
def test_attacks_are_refused(sales, sql):
    with pytest.raises(QueryError) as problem:
        run_query(sales["id"], sql)
    assert problem.value.stage == "sql_validation"


def test_files_are_blocked_without_the_sql_check(sales, monkeypatch):
    """Even if the SQL check missed something, DuckDB itself refuses."""
    monkeypatch.setattr(query, "validate_sql", lambda *args, **kwargs: (True, ""))
    for sql in (
        "SELECT * FROM read_text('/etc/hostname')",
        "SET enable_external_access = true",
        "DROP TABLE uploaded_data",
    ):
        with pytest.raises(QueryError) as problem:
            run_query(sales["id"], sql)
        assert problem.value.stage == "execution"


def test_slow_queries_are_stopped(sales, monkeypatch):
    monkeypatch.setattr(query, "QUERY_TIMEOUT", 0.3)
    with pytest.raises(QueryError, match="longer than"):
        run_query(
            sales["id"],
            "SELECT count(*) FROM range(10000000) a, range(1000000) b "
            "WHERE (a.range * b.range) % 7 = 3",
        )


def test_long_results_are_cut(sales):
    result = run_query(sales["id"], "SELECT range AS n FROM range(1000)")
    assert len(result["rows"]) == 500
    assert result["truncated"] is True


def test_values_fit_in_json(sales):
    row = run_query(
        sales["id"],
        "SELECT 'nan'::DOUBLE AS a, 1.5::DECIMAL(5,2) AS b, DATE '2026-01-05' AS c, "
        "TIMESTAMP '2026-01-05 10:00' AS d, 1 AS b, repeat('x', 1000) AS e",
    )["rows"][0]
    assert row["a"] is None
    assert row["b"] == 1.5
    assert row["b_2"] == 1
    assert row["c"] == "2026-01-05"
    assert row["d"] == "2026-01-05 10:00:00"
    assert len(row["e"]) == 301
