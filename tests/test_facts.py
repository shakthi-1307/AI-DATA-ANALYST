import pytest

from backend.config import SAMPLE_DIR
from backend.charts import describe_result
from backend.datasets import create_dataset
from backend.dataset_agent import remove_tables, show_more_than_the_winner
from backend.facts import could_be_chance, find_facts
from backend.number_check import check_numbers
from backend.query import run_query

SALES = 'SUM("quantity" * "unit_price")'


@pytest.fixture
def store():
    return create_dataset("s.csv", (SAMPLE_DIR / "store_sales.csv").read_bytes(), "me")


def described(dataset, sql):
    return describe_result(run_query(dataset["id"], sql), dataset, sql)


def test_a_small_lead_is_called_small(store):
    result = described(
        store, f"SELECT city, {SALES} AS total_sales FROM uploaded_data GROUP BY 1 ORDER BY 2 DESC"
    )
    facts = find_facts(result)
    assert facts[0] == (
        "Mumbai is the highest at ₹26,06,036. Bangalore is second at ₹25,36,597. "
        "The gap is ₹69,439 or 2.7%, a small lead."
    )
    # A gap that our code calculated is not flagged as unknown
    text = "Mumbai leads by ₹69,439, or 2.7%."
    assert check_numbers(text, [result], facts=" ".join(facts)) == {"matched": 2, "unmatched": []}
    assert check_numbers("Mumbai leads by 9.7%.", [result], facts=" ".join(facts))["unmatched"] == ["9.7%"]


def test_the_overall_leader_is_right_when_rows_are_per_month(store):
    result = described(
        store,
        f"""SELECT CAST(date_trunc('month', order_date) AS DATE) AS month, city,
            {SALES} AS total_sales FROM uploaded_data
            WHERE city IN ('Mumbai', 'Bangalore', 'Delhi') GROUP BY 1, 2 ORDER BY 1, 2""",
    )
    facts = " ".join(find_facts(result))
    assert "Overall, Mumbai is the highest at ₹26,06,036" in facts
    assert "highest single value is ₹3,85,219, for Mumbai in 2026-10-01" in facts


def test_averages_are_never_added_up(store):
    result = described(
        store,
        "SELECT city, category, avg(unit_price) AS average_price FROM uploaded_data GROUP BY 1, 2",
    )
    assert result["chart"]["series"]
    assert "Totals" not in " ".join(find_facts(result))


@pytest.mark.parametrize(
    "sql, expected",
    [
        ("SELECT a, sum(b) FROM t GROUP BY 1 ORDER BY 2 DESC LIMIT 1", "LIMIT 10"),
        ("SELECT a, sum(b) FROM t GROUP BY 1 ORDER BY 2 DESC limit 1;", "LIMIT 10;"),
        ("SELECT a, sum(b) FROM t GROUP BY 1 ORDER BY 2 DESC LIMIT 3", "LIMIT 3"),
        ("SELECT * FROM t ORDER BY b LIMIT 1", "LIMIT 1"),
        ("SELECT sum(b) FROM t", "FROM t"),
        ("not sql (", "not sql ("),
    ],
)
def test_one_winner_becomes_a_ranking(sql, expected):
    assert show_more_than_the_winner(sql).endswith(expected)


def test_repeated_tables_are_removed():
    answer = "Sales by city:\n\n| City | Sales |\n|---|---|\n| A | 1 |\n\n- A leads."
    assert remove_tables(answer) == "Sales by city:\n\n- A leads."
    assert remove_tables("| a |\n|---|") == "| a |\n|---|"


def rates(*rows, sql="SELECT city, 100 * count(*) FILTER (x) / count(*)"):
    names = ("city", "return_rate_pct", "row_count")
    kinds = ("text", "number", "number")
    return {
        "columns": [{"name": n, "kind": k, "unit": None} for n, k in zip(names, kinds)],
        "rows": [dict(zip(names, row)) for row in rows],
        "sql": sql,
        "truncated": False,
        "chart": {"type": "bar", "label": "city", "value": "return_rate_pct", "series": None},
    }


def test_rates_in_small_groups_may_be_chance():
    small = rates(("A", 14.7, 116), ("B", 12.6, 95), *[(f"C{n}", 7.5, 150) for n in range(15)])
    assert could_be_chance(small)
    large = rates(("Fashion", 17.9, 703), ("Electronics", 6.1, 825), ("Books", 3.7, 328))
    assert not could_be_chance(large)
    # Shares of a total are not rates, so the test does not apply
    assert not could_be_chance(rates(("A", 60, 10), ("B", 40, 12)))


def test_leading_overall_is_not_leading_every_month(store):
    result = described(
        store,
        f"""SELECT CAST(date_trunc('month', order_date) AS DATE) AS month, city,
            {SALES} AS total_sales FROM uploaded_data
            WHERE city IN ('Mumbai', 'Bangalore', 'Delhi') GROUP BY 1, 2""",
    )
    fact = next(f for f in find_facts(result) if f.startswith("Highest within each month"))
    assert "Mumbai in " in fact and "Bangalore in " in fact and "of 12" in fact


def test_formula_constants_are_not_figures():
    text = "Return share = 100 × returned orders ÷ total orders."
    assert check_numbers(text, [rates(("A", 5.0, 10), ("B", 6.0, 12))])["unmatched"] == []
