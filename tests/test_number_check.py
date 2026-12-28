import pytest

from backend.number_check import check_numbers, tidy_numbers

RESULT = {
    "columns": [{"name": "city"}, {"name": "sales"}, {"name": "share"}],
    "rows": [
        {"city": "Mumbai", "sales": 2606036, "share": 24.3},
        {"city": "Model 250", "sales": 2536597.4, "share": 0.237},
    ],
}


@pytest.mark.parametrize(
    "text",
    [
        "Mumbai sold ₹26,06,036.",
        "Mumbai sold 2,606,036, or 24.3%.",
        "Mumbai sold about ₹2.6 million.",
        "Mumbai sold ₹26.1 lakh.",
        "Together they sold 5,142,633.",
        "The share was 23.7%.",
    ],
)
def test_right_numbers_are_found(text):
    result = check_numbers(text, [RESULT])
    assert result["unmatched"] == []
    assert result["matched"] >= 1


@pytest.mark.parametrize(
    "text, wrong",
    [
        ("Mumbai sold ₹99,99,999.", "₹99,99,999"),
        ("Sales will rise by 15%.", "15%"),
        ("Mumbai sold ₹2.9 million.", "₹2.9 million"),
        ("Mumbai sold 2,606,999.", "2,606,999"),
    ],
)
def test_wrong_numbers_are_caught(text, wrong):
    assert check_numbers(text, [RESULT])["unmatched"] == [wrong]


@pytest.mark.parametrize(
    "text",
    [
        "The top 10 cities in 2026.",
        "1. Mumbai\n2. Pune",
        "Data ends on 2026-03-01.",
        "Data ends on 31 December 2026.",
        "Model 250 is second.",
        "Both of the 2 cities grew.",
    ],
)
def test_words_that_are_not_figures(text):
    assert check_numbers(text, [RESULT])["unmatched"] == []


def test_numbers_from_the_question_are_allowed():
    assert check_numbers("Orders above 5,000:", [RESULT], "orders above 5000")["unmatched"] == []


@pytest.mark.parametrize(
    "text, units, expected",
    [
        ("Sales were ₹10,70,57,37.", {"₹"}, "Sales were ₹1,07,05,737."),
        ("Sales were ₹2606036.", {"₹", "%"}, "Sales were ₹26,06,036."),
        ("Pay is ₹1,761,423.", {None}, "Pay is 1,761,423."),
        ("Spend was $1,234.50 in 2026.", {"$"}, "Spend was $1,234.50 in 2026."),
        ("Code 12345, 17.9% and 3 of 10.", {None}, "Code 12345, 17.9% and 3 of 10."),
        ("From 7,07,685 to 15,41,248.", {"₹"}, "From 7,07,685 to 15,41,248."),
        ("In cities A, B, 2026, 2027", {"₹"}, "In cities A, B, 2026, 2027"),
    ],
)
def test_amounts_are_written_correctly(text, units, expected):
    assert tidy_numbers(text, units) == expected


def test_a_percentage_worked_out_from_one_row_is_accepted():
    result = {
        "columns": [{"name": "returned"}, {"name": "total"}],
        "rows": [{"returned": 126, "total": 703}],
    }
    assert check_numbers("17.9 % (126 ÷ 703 × 100)", [result])["unmatched"] == []
    assert check_numbers("18.9%", [result])["unmatched"] == ["18.9%"]
