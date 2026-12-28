import pytest

from backend.config import SAMPLE_DIR
from backend.datasets import create_dataset
from backend.overview import format_number
from backend.query import run_query


def roles(dataset):
    return {column["name"]: column["role"] for column in dataset["columns"]}


def chart(dataset, title):
    return next(item for item in dataset["overview"]["charts"] if item["title"] == title)


def test_sales_are_worked_out_from_quantity_and_price(sales):
    assert sales["overview"]["kpis"][0]["label"] == "Total sales"
    assert sales["overview"]["kpis"][0]["value"] == 46500
    cities = chart(sales, "Total sales by city")
    assert cities["rows"][0] == {"city": "Mumbai", "value": 27000}
    assert "58% of the total" in cities["takeaway"]


def test_incomplete_last_month_is_not_called_the_highest(sales):
    months = chart(sales, "Total sales by month")
    assert months["rows"][-1]["value"] == 24000
    assert months["takeaway"].startswith("February 2026 was the highest complete month")
    assert "not complete" in months["note"]


def test_missing_months_are_shown_as_zero():
    rows = "".join(f"2026-{m:02d}-{d:02d},{d}\n" for m in (1, 2, 4, 5) for d in range(1, 29))
    dataset = create_dataset("a.csv", f"day,sales\n{rows}".encode(), "me")
    values = [row["value"] for row in chart(dataset, "Total sales by week")["rows"]]
    assert 0 in values
    assert sum(values) == 4 * sum(range(1, 29))


def test_column_roles():
    dataset = create_dataset(
        "employees.csv", (SAMPLE_DIR / "employees.csv").read_bytes(), "me"
    )
    assert roles(dataset) == {
        "employee_id": "id",
        "department": "category",
        "location": "category",
        "joining_date": "date",
        "years_of_experience": "measure",
        "annual_salary": "measure",
        "performance_score": "measure",
        "left_company": "category",
    }
    # Salaries are averaged. Their sum would mean little here.
    assert dataset["overview"]["kpis"][0]["label"] == "Average annual salary"


def test_months_are_in_calendar_order():
    dataset = create_dataset("a.csv", b"month,profit\nMar,3\nJan,-5\nFeb,10\n", "me")
    rows = chart(dataset, "Total profit by month")["rows"]
    assert [row["month"] for row in rows] == ["Jan", "Feb", "Mar"]
    # With a loss in the data, a share of the total would be misleading
    assert "%" not in chart(dataset, "Total profit by month")["takeaway"]


@pytest.mark.parametrize("name", ["store_sales.csv", "employees.csv", "marketing.csv"])
def test_every_shown_query_can_be_run_again(name):
    dataset = create_dataset(name, (SAMPLE_DIR / name).read_bytes(), "me")
    assert len(dataset["overview"]["charts"]) >= 4
    for item in dataset["overview"]["kpis"] + dataset["overview"]["charts"]:
        assert run_query(dataset["id"], item["sql"])["rows"]


@pytest.mark.parametrize(
    "content", [b"note\nhello\n", b"x\n1\n", b"a,b\n1,\n2,\n", b"d\n2026-01-01\n", b"x\n5\n5\n5\n"]
)
def test_tiny_files_do_not_fail(content):
    assert create_dataset("a.csv", content, "me")["overview"]["kpis"]


def test_number_format():
    assert format_number(1541248, "₹") == "₹15,41,248"
    assert format_number(-1500, "$") == "-$1,500"
    assert format_number(1234567) == "1,234,567"
    assert format_number(17.9, "%") == "17.90%"
