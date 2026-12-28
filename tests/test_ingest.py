import io
from datetime import date, datetime

import duckdb
import pytest
from openpyxl import Workbook

from backend.ingest import FileProblem, build_table, read_file


def load(tmp_path, content, name="file.csv", sheet=None):
    if isinstance(content, str):
        content = content.encode()
    raw = read_file(name, content, sheet)
    with duckdb.connect() as conn:
        columns, notes = build_table(conn, raw, tmp_path / "clean.csv")
        rows = conn.execute("SELECT * FROM uploaded_data").fetchall()
        types = [row[1] for row in conn.execute("DESCRIBE uploaded_data").fetchall()]
    return columns, rows, types, " ".join(notes)


def test_money_and_percent_become_numbers(tmp_path):
    columns, rows, types, _ = load(
        tmp_path, 'Price,Rate\n"₹1,20,500.50",5%\n₹300,7.5%\n(400),8%\n'
    )
    assert rows == [(120500.5, 5.0), (300.0, 7.5), (-400.0, 8.0)]
    assert [column["unit"] for column in columns] == ["₹", "%"]
    assert types == ["DOUBLE", "DOUBLE"]


def test_codes_stay_text(tmp_path):
    _, rows, types, _ = load(tmp_path, "id,zip,phone\nE0001,00123,+91 98\nE0002,00456,+91 99\n")
    assert rows[0] == ("E0001", "00123", "+91 98")
    assert types == ["VARCHAR"] * 3


def test_day_first_dates(tmp_path):
    _, rows, _, notes = load(tmp_path, "d\n1/2/2026\n13/2/2026\n")
    assert rows == [(date(2026, 2, 1),), (date(2026, 2, 13),)]
    assert "check this" not in notes


def test_month_first_dates(tmp_path):
    _, rows, _, _ = load(tmp_path, "d\n1/2/2026\n2/13/2026\n")
    assert rows == [(date(2026, 1, 2),), (date(2026, 2, 13),)]


def test_unclear_dates_are_reported(tmp_path):
    _, rows, _, notes = load(tmp_path, "d\n1/2/2026\n3/4/2026\n")
    assert rows[0] == (date(2026, 2, 1),)
    assert "check this" in notes


def test_dates_with_times(tmp_path):
    _, rows, _, _ = load(tmp_path, "d\n2026-01-05 10:30\n2026-01-06 11:00:15\n")
    assert rows[0] == (datetime(2026, 1, 5, 10, 30),)


def test_title_and_total_rows_are_left_out(tmp_path):
    columns, rows, _, notes = load(
        tmp_path, "Sales report,\n,\nCity,Sales\nPune,1\nGoa,2\nTotal,3\n"
    )
    assert [column["name"] for column in columns] == ["city", "sales"]
    assert rows == [("Pune", 1), ("Goa", 2)]
    assert "title row" in notes and "total row" in notes


def test_bad_values_are_reported(tmp_path):
    body = "".join(f"{n}\n" for n in range(1, 60)) + "unknown\n"
    _, rows, types, notes = load(tmp_path, "v\n" + body)
    assert types == ["BIGINT"]
    assert rows[-1] == (None,)
    assert "1 value in “v” could not be read" in notes


def test_mostly_text_stays_text(tmp_path):
    _, _, types, _ = load(tmp_path, "v\n1\n2\nhello\n")
    assert types == ["VARCHAR"]


def test_european_numbers(tmp_path):
    _, rows, _, _ = load(tmp_path, "a;b\n1.234,50;x\n3,5;y\n")
    assert rows == [(1234.5, "x"), (3.5, "y")]


def test_mixed_currencies_stay_text(tmp_path):
    _, _, types, notes = load(tmp_path, "p\n₹5\n$6\n")
    assert types == ["VARCHAR"]
    assert "mixes currencies" in notes


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig", "utf-16", "cp1252"])
def test_encodings(tmp_path, encoding):
    _, rows, _, _ = load(tmp_path, "name,n\nMüller,1\n".encode(encoding))
    assert rows == [("Müller", 1)]


def test_quotes_and_line_breaks_inside_cells(tmp_path):
    _, rows, _, _ = load(tmp_path, 'a,b\n"line 1\nline 2, ""x""",1\n')
    assert rows == [('line 1\nline 2, "x"', 1)]


def test_column_names_are_safe_and_unique(tmp_path):
    columns, _, _, _ = load(
        tmp_path, 'Order,a b,A-B,,2024,"x""; DROP TABLE t; --"\n1,2,3,4,5,z\n'
    )
    assert [column["name"] for column in columns] == [
        "order_col", "a_b", "a_b_2", "column_4", "col_2024", "x_drop_table_t",
    ]  # fmt: skip


def test_tamil_column_names(tmp_path):
    columns, rows, _, _ = load(tmp_path, "நகரம்,விற்பனை\nசென்னை,5\n")
    assert [column["name"] for column in columns] == ["நகரம்", "விற்பனை"]
    assert rows == [("சென்னை", 5)]


def make_excel(**sheets):
    workbook = Workbook()
    workbook.remove(workbook.active)
    for name, rows in sheets.items():
        worksheet = workbook.create_sheet(name)
        for row in rows:
            worksheet.append(row)
    file = io.BytesIO()
    workbook.save(file)
    return file.getvalue()


def test_excel_uses_the_largest_sheet(tmp_path):
    content = make_excel(
        Small=[["a"], [1]],
        Big=[["Day", "Amount"], [datetime(2026, 1, 2), 5.5], [datetime(2026, 1, 3), 6]],
    )
    raw = read_file("book.xlsx", content)
    assert (raw.sheet, raw.sheets) == ("Big", ["Small", "Big"])
    _, rows, _, _ = load(tmp_path, content, "book.xlsx")
    assert rows == [(date(2026, 1, 2), 5.5), (date(2026, 1, 3), 6.0)]
    assert load(tmp_path, content, "book.xlsx", "Small")[1] == [(1,)]


@pytest.mark.parametrize(
    "name, content",
    [
        ("a.csv", b""),
        ("a.csv", b"  \n"),
        ("a.csv", b"a,b\n"),
        ("a.csv", bytes(range(256)) * 10),
        ("a.pdf", b"x"),
        ("a.xls", b"x"),
        ("a.xlsx", b"not a zip"),
        ("a.csv", ",".join(f"c{n}" for n in range(300)).encode() + b"\n1\n"),
    ],
)
def test_unusable_files_are_refused(name, content):
    with pytest.raises(FileProblem):
        read_file(name, content)
