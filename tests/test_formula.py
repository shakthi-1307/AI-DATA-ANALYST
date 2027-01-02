import duckdb
import pytest

from backend.formula import FormulaProblem, find_unit, finish_sql, parse_formula, plain_formula, to_sql

COLUMNS = [
    {"name": "qty", "label": "Quantity"},
    {"name": "price", "label": "Unit Price"},
    {"name": "cost", "label": "Cost"},
    {"name": "city", "label": "City"},
    {"name": "order_col", "label": "Order"},
    {"name": "sold", "label": "Sold On"},
]
UNITS = {"qty": None, "price": "₹", "cost": "₹", "city": None, "order_col": None, "sold": None}


def run(text):
    """Calculate a formula for one row."""
    sql = to_sql(parse_formula(text, COLUMNS))
    with duckdb.connect() as conn:
        conn.execute(
            "CREATE TABLE t AS SELECT 4::BIGINT AS qty, 2.5::DOUBLE AS price, 0::BIGINT AS cost, "
            "'Goa' AS city, 7::BIGINT AS order_col, DATE '2026-03-09' AS sold"
        )
        kind = str(conn.execute(f"SELECT {sql} FROM t").description[0][1])
        return conn.execute(f"SELECT {finish_sql(sql, kind)} FROM t").fetchone()[0]


@pytest.mark.parametrize(
    "text, expected",
    [
        ("qty * price", 10.0),
        ("= qty * price", 10.0),
        ("QTY*Price", 10.0),
        ("Quantity + 1", 5),
        ("(qty + 1) * 2 - 3", 7),
        ("qty / cost", None),
        ("qty % cost", None),
        ("round(price * 1.18, 2)", 2.95),
        ("price > 2", "Yes"),
        ("price > 2 and city = 'Mumbai'", "No"),
        ("case when price > 2 then 'High' else 'Low' end", "High"),
        ("city || '-' || qty", "Goa-4"),
        ("upper(city)", "GOA"),
        ("year(sold)", 2026),
        ("monthname(sold)", "March"),
        ("'Q' || quarter(sold)", "Q1"),
        ("date_diff('day', sold, sold)", 0),
        ("order_col + 0", 7),
        ("coalesce(qty, 0)", 4),
        ("qty / (cost - cost)", None),
        ("-qty", -4),
        ("qty -- a comment", 4),
        ("city || ''''", "Goa'"),
    ],
)
def test_formulas(text, expected):
    assert run(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "", " ", "=", "qty +", "(qty", "1 + 1", "'text'", "*", "nope * 2", "t.qty", "qty AS total",
        "sum(qty)", "count(*)", "avg(price) over ()", "row_number() over ()", "(select 1)",
        "qty in (select 1)", "exists(select 1)", "qty; drop table t", "qty, price", "qty from t",
        "qty where 1=1", "distinct qty", "read_text('/etc/passwd')", "read_csv('x')", "getenv('HOME')",
        "current_setting('memory_limit')", "query('select 1')", "random()", "[qty]", "{'a': qty}",
        "qty::varchar", "cast(qty as blob)", "columns('.*')", "qty limit 1", "x -> x + qty",
        "nextval('s')", "pg_sleep(5)", "repeat(city, 100000000)", "qty union select 1", "$1 + qty", "? + qty",
        "qty + " * 300 + "1", "(" * 400 + "qty" + ")" * 400, "a" * 2000,
    ],
)  # fmt: skip
def test_everything_else_is_refused(text):
    with pytest.raises(FormulaProblem) as problem:
        parse_formula(text, COLUMNS)
    assert 10 < len(str(problem.value)) < 2300


def test_helpful_messages():
    with pytest.raises(FormulaProblem, match="Did you mean price"):
        parse_formula("prise * 2", COLUMNS)
    with pytest.raises(FormulaProblem, match="one row at a time"):
        parse_formula("sum(price)", COLUMNS)


@pytest.mark.parametrize(
    "text, unit",
    [
        ("qty * price", "₹"),
        ("price - cost", "₹"),
        ("price / cost", None),
        ("price / qty", "₹"),
        ("price * cost", None),
        ("round(price * 1.18, 2)", "₹"),
        ("price + qty", None),
        ("qty * 2", None),
        ("case when qty > 1 then price else 0 end", "₹"),
    ],
)
def test_units(text, unit):
    assert find_unit(parse_formula(text, COLUMNS), UNITS) == unit


def test_shown_formula_uses_labels():
    labels = {column["name"]: column["label"] for column in COLUMNS}
    formula = parse_formula("qty * price / 2", COLUMNS)
    assert plain_formula(formula, labels) == "Quantity × Unit Price ÷ 2"


@pytest.mark.parametrize(
    "text, expected",
    [
        (
            "case when price is null then null when price < -5 then 'Low''s' "
            "when price < 9.5 then 'Mid' else 'High' end",
            "Unit Price in groups: below -5 is “Low's”, below 9.5 is “Mid”, the rest is “High”",
        ),
        (
            "case when price is null then null when qty < 5 then 'a' else 'b' end",
            "CASE WHEN Unit Price IS NULL THEN NULL WHEN Quantity < 5 THEN 'a' ELSE 'b' END",
        ),
        (
            "case when price < 5 then 'a' else 'b' end",
            "CASE WHEN Unit Price < 5 THEN 'a' ELSE 'b' END",
        ),
        ("case when price is null then 1 end", "CASE WHEN Unit Price IS NULL THEN 1 END"),
    ],
)
def test_groups_are_shown_in_plain_words(text, expected):
    labels = {column["name"]: column["label"] for column in COLUMNS}
    assert plain_formula(parse_formula(text, COLUMNS), labels) == expected
