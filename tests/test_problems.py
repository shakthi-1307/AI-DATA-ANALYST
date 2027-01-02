import pytest

from backend.datasets import create_dataset
from backend.prepare import describe
from backend.problems import distance, spelling_key


def problems(text):
    dataset = create_dataset("a.csv", text.encode(), "me")
    return {problem["id"]: problem for problem in describe(dataset)["problems"]}


def spellings(values):
    """Return {suggested name: [values]} for a column with these values."""
    found = problems("city,n\n" + "".join(f'"{v}",{i}\n' for i, v in enumerate(values)))
    groups = found.get("spelling:city", {"groups": []})["groups"]
    return {group["to"]: sorted(v["value"] for v in group["values"]) for group in groups}


def test_different_ways_of_writing():
    values = ["New York"] * 5 + ["new york", "NEW-YORK", "New  York"] + ["Goa"] * 5
    assert spellings(values) == {"New York": ["NEW-YORK", "New  York", "New York", "new york"]}


@pytest.mark.parametrize(
    "values",
    [
        ["A+", "A-", "A", "B+"] * 3,
        ["C", "C++", "C#"] * 3,
        ["1.5 kg", "15 kg"] * 3,
        ["2024-25", "2023-24", "202425"] * 3,
        ["Product A", "Product B", "Product C"] * 9,
        ["Model 10", "Model 11"] * 9,
        ["North", "South", "East", "West"] * 9,
        ["Paid"] * 40 + ["Unpaid"] * 3,
        ["Approved"] * 40 + ["Unapproved"] * 3,
        ["Male"] * 40 + ["Female"] * 3,
        ["Import"] * 40 + ["Export"] * 3,
        ["Mumbai"] * 9 + ["Goa"] * 9,
        ["சென்னை", "சென்னி", "மதுரை", "மதுரி"] * 9,
        ["कमल", "कमला", "कमली"] * 9,
    ],
)
def test_different_things_are_not_merged(values):
    assert spellings(values) == {}


def test_two_names_for_one_city():
    assert spellings(["Bangalore"] * 5 + ["Bengaluru"] * 2 + ["Pune"] * 3) == {
        "Bangalore": ["Bangalore", "Bengaluru"]
    }
    assert spellings(["Bangalore"] * 5 + ["Pune"] * 3) == {}


def test_short_answers():
    found = spellings(["Y"] * 9 + ["yes"] * 2 + ["N"] * 4 + ["No"] * 2)
    assert found == {"yes": ["Y", "yes"], "No": ["N", "No"]}
    # In a column with other values, "M" is not "male"
    assert spellings(["S", "M", "L", "Male"] * 5) == {}


def test_typing_errors():
    values = ["Bangalore"] * 30 + ["Bangalor", "Banglaore"] + ["Mangalore"] * 30
    assert spellings(values) == {"Bangalore": ["Bangalor", "Bangalore", "Banglaore"]}


def test_a_common_second_name_is_not_a_typing_error():
    assert spellings(["Marta"] * 30 + ["Marie"] * 30 + ["Maria"] * 30) == {}


def test_accents():
    assert spelling_key("Café") == spelling_key("CAFE")
    assert spelling_key("சென்னை") != spelling_key("சென்னி")


@pytest.mark.parametrize(
    "a, b, expected", [("abc", "abc", 0), ("abc", "acb", 1), ("abc", "ab", 1), ("abc", "xyz", 3)]
)
def test_distance(a, b, expected):
    assert distance(a, b, 3) == expected


def test_unusual_numbers():
    normal = "".join(f"{n % 9 + 10}\n" for n in range(60))
    assert problems("v\n" + normal + "9000\n")["outliers:v"]["examples"] == [9000]
    assert "outliers:v" not in problems("v\n" + normal)
    # Uneven data, such as incomes, is not wrong
    uneven = "".join(f"{1.2**n:.2f}\n" for n in range(60))
    assert "outliers:v" not in problems("v\n" + uneven)


def test_impossible_ages():
    found = problems("age,x\n30,a\n500,b\n-4,c\n41,d\n" + "35,e\n" * 60)
    assert found["outliers:age"]["count"] == 2
    assert found["outliers:age"]["examples"] == [500, -4]


def test_empty_column_can_only_be_removed():
    found = problems("a,b\n1,\n2,\n")
    assert found["missing:b"]["actions"] == ["drop"]
    assert found["missing:b"]["title"] == "“b” is empty in every row"


def test_the_only_column_cannot_be_removed():
    assert "drop" not in problems("a\n1\nx\n\"\"\ny\n" + "z\n" * 3).get("missing:a", {"actions": []})["actions"]


def test_clean_file_has_no_problems():
    assert problems("city,n\nPune,1\nGoa,2\n") == {}
