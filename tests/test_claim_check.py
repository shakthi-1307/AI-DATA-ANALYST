import pytest

from backend.claim_check import find_wrong_claims

MONTHS = {
    "columns": [
        {"name": "month", "kind": "date", "unit": None},
        {"name": "city", "kind": "text", "unit": None},
        {"name": "sales", "kind": "number", "unit": "₹"},
    ],
    "rows": [
        {"month": month, "city": city, "sales": sales}
        for city, values in {
            "Mumbai": [207727, 385219, 283791],
            "Bangalore": [271906, 345213, 306486],
            "Delhi": [68623, 252916, 159147],
        }.items()
        for month, sales in zip(("2026-09-01", "2026-10-01", "2026-12-01"), values)
    ],
    "chart": {"type": "line", "label": "month", "value": "sales", "series": "city"},
}
RANKING = {
    "columns": [
        {"name": "city", "kind": "text", "unit": None},
        {"name": "sales", "kind": "number", "unit": "₹"},
    ],
    "rows": [
        {"city": "Mumbai", "sales": 2606036},
        {"city": "Bangalore", "sales": 2536597},
        {"city": "Pune", "sales": 883198},
    ],
    "chart": {"type": "bar", "label": "city", "value": "sales", "series": None},
}


def test_the_mistake_that_the_real_ai_made():
    text = (
        "- **Mumbai’s peak month is Oct 2026 with ₹3,85,219, while Bangalore’s peak is "
        "Sep 2026 with ₹2,71,906.**\n- **Delhi ends the year at ₹1,59,147, the lowest of the three.**"
    )
    assert find_wrong_claims(text, [MONTHS]) == [
        "The highest value for Bangalore is ₹3,45,213, in 2026-10-01. It is not ₹2,71,906."
    ]


@pytest.mark.parametrize(
    "text",
    [
        "Bangalore peaked at ₹3,45,213 in October.",
        "Delhi was lowest at ₹68,623 and highest at ₹2,52,916.",
        "Mumbai had ₹2,83,791 in December.",
        "All cities peaked in October.",
    ],
)
def test_right_claims_about_months_pass(text):
    assert find_wrong_claims(text, [MONTHS]) == []


@pytest.mark.parametrize(
    "text",
    [
        "Mumbai has the highest total sales, ₹26,06,036.",
        "Bangalore is the second highest at ₹25,36,597.",
        "Bangalore follows, and Pune is the lowest.",
        "Bangalore is not the highest.",
        "Behind Mumbai, Bangalore is next.",
        "Pune has the highest growth.",
    ],
)
def test_right_claims_about_a_ranking_pass(text):
    assert find_wrong_claims(text, [RANKING]) == []


@pytest.mark.parametrize(
    "text", ["Bangalore leads with ₹25,36,597.", "Pune has the highest sales.", "Pune is the highest."]
)
def test_wrong_leaders_are_found(text):
    assert find_wrong_claims(text, [RANKING])[0].startswith("The highest is Mumbai at ₹26,06,036")


def test_nothing_to_check():
    assert find_wrong_claims("Mumbai leads.", []) == []
    assert find_wrong_claims("Mumbai leads.", [{**RANKING, "chart": None}]) == []
