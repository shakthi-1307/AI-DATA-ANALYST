from backend.charts import choose_chart, describe_result


def columns(**kinds):
    return [{"name": name, "kind": kind} for name, kind in kinds.items()]


def test_ranking_is_a_bar_chart():
    rows = [{"city": "A", "sales": 2}, {"city": "B", "sales": 1}]
    assert choose_chart(columns(city="text", sales="number"), rows)["type"] == "bar"


def test_dates_are_a_line_chart():
    rows = [{"month": f"2026-0{n}-01", "sales": n} for n in range(1, 5)]
    assert choose_chart(columns(month="date", sales="number"), rows)["type"] == "line"


def test_dates_with_groups_get_one_line_each():
    rows = [
        {"month": f"2026-0{n}-01", "channel": channel, "sales": n}
        for n in range(1, 5)
        for channel in ("App", "Store")
    ]
    chart = choose_chart(columns(month="date", channel="text", sales="number"), rows)
    assert (chart["type"], chart["series"]) == ("line", "channel")


def test_two_groups_are_grouped_bars():
    rows = [{"city": c, "type": t, "sales": 1} for c in "ABC" for t in "XY"]
    chart = choose_chart(columns(city="text", type="text", sales="number"), rows)
    assert (chart["type"], chart["label"], chart["series"]) == ("grouped", "city", "type")


def test_no_chart_when_a_table_is_clearer():
    assert choose_chart(columns(total="number"), [{"total": 5}]) is None
    assert choose_chart(columns(a="text", b="text"), [{"a": "x", "b": "y"}] * 2) is None
    repeated = [{"city": "A", "sales": 1}, {"city": "A", "sales": 2}]
    assert choose_chart(columns(city="text", sales="number"), repeated) is None


def test_units_follow_the_money():
    dataset = {
        "columns": [
            {"name": "city", "label": "City", "unit": None},
            {"name": "price", "label": "Price", "unit": "₹"},
            {"name": "cost", "label": "Cost", "unit": "₹"},
        ]
    }
    names = {"city": "text", "total": "number", "orders": "number", "ratio": "number", "a_pct": "number"}
    sql = (
        "SELECT city, SUM(price) AS total, count(price) AS orders, "
        "SUM(price) / SUM(cost) AS ratio, 5 AS a_pct FROM uploaded_data GROUP BY 1"
    )
    result = {"columns": columns(**names), "rows": [], "truncated": False}
    units = {c["name"]: c["unit"] for c in describe_result(result, dataset, sql)["columns"]}
    assert units == {"city": None, "total": "₹", "orders": None, "ratio": None, "a_pct": "%"}


def test_group_sizes_are_not_charted():
    kinds = columns(product="text", row_count="number", return_rate_pct="number")
    rows = [
        {"product": "A", "row_count": 90, "return_rate_pct": 2.5},
        {"product": "B", "row_count": 80, "return_rate_pct": 9.5},
    ]
    assert choose_chart(kinds, rows)["value"] == "return_rate_pct"
    assert choose_chart(kinds, rows, "row_count")["value"] == "row_count"
    assert choose_chart(columns(city="text", order_count="number"), [
        {"city": "A", "order_count": 2}, {"city": "B", "order_count": 1}
    ])["value"] == "order_count"
