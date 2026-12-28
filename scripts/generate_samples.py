"""Creates the sample files in sample_data/. Run: python -m scripts.generate_samples"""

import csv
import random
from datetime import date, timedelta
from pathlib import Path

FOLDER = Path(__file__).resolve().parents[1] / "sample_data"


def write(name: str, header: list[str], rows: list[list]) -> None:
    FOLDER.mkdir(exist_ok=True)
    with (FOLDER / name).open("w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(header)
        writer.writerows(rows)
    print(f"{name}: {len(rows)} rows")


def store_sales() -> None:
    rng = random.Random(42)
    products = {
        "Electronics": [("Headphones", 2499), ("Keyboard", 1799), ("Smart watch", 5999)],
        "Home": [("Table lamp", 1299), ("Cookware set", 3499), ("Mixer", 4299)],
        "Fashion": [("Running shoes", 2999), ("Denim jacket", 2199), ("Backpack", 1599)],
        "Books": [("Notebook pack", 349), ("Cookbook", 699), ("Novel", 399)],
    }
    cities = ["Mumbai", "Bangalore", "Chennai", "Delhi", "Hyderabad", "Pune"]
    weights = [24, 22, 17, 16, 12, 9]
    # Sales rise towards the October and November festivals
    season = [0.8, 0.75, 0.85, 0.9, 0.95, 0.85, 0.9, 1.0, 1.15, 1.6, 1.5, 1.1]
    rows = []

    for month, factor in enumerate(season, start=1):
        following = date(2026 + month // 12, month % 12 + 1, 1)
        days = (following - date(2026, month, 1)).days

        for _ in range(round(200 * factor)):
            category = rng.choices(list(products), [34, 24, 28, 14])[0]
            product, price = rng.choice(products[category])
            channel = rng.choices(["Website", "App", "Store"], [38, 37, 25])[0]
            returned = rng.random() < {"Fashion": 0.17, "Electronics": 0.07}.get(category, 0.03)
            rows.append(
                [
                    date(2026, month, 1) + timedelta(days=rng.randrange(days)),
                    rng.choices(cities, weights)[0],
                    category,
                    product,
                    channel,
                    rng.choices([1, 2, 3, 4], [58, 26, 11, 5])[0],
                    f"₹{price}",
                    f"{rng.choice([0, 0, 0, 5, 10, 15])}%",
                    "Yes" if returned else "No",
                ]
            )

    rows.sort(key=lambda row: row[0])
    write(
        "store_sales.csv",
        ["Order ID", "Order Date", "City", "Category", "Product", "Channel", "Quantity",
         "Unit Price", "Discount", "Returned"],
        [[f"ORD-{i:05d}", *row] for i, row in enumerate(rows, start=1)],
    )  # fmt: skip


def employees() -> None:
    rng = random.Random(7)
    base = {"Engineering": 1400000, "Sales": 800000, "Support": 550000, "HR": 700000, "Finance": 950000}
    rows = []

    for number in range(1, 401):
        department = rng.choices(list(base), [36, 24, 22, 8, 10])[0]
        years = round(min(20, rng.expovariate(1 / 4)), 1)
        joined = date(2026, 12, 1) - timedelta(days=int(years * 365))
        score = min(5, max(1, round(rng.gauss(3.5, 0.8))))
        leaving = 0.1 + 0.12 * (score <= 2) + 0.12 * (department == "Support")
        rows.append(
            [
                f"E{number:04d}", department, rng.choice(["Chennai", "Bangalore", "Remote"]),
                joined.strftime("%d/%m/%Y"), years,
                round(base[department] * (1 + 0.06 * years) * rng.uniform(0.85, 1.2), -3).__int__(),
                score, "Yes" if rng.random() < leaving else "No",
            ]
        )  # fmt: skip

    write(
        "employees.csv",
        ["Employee ID", "Department", "Location", "Joining Date", "Years of Experience",
         "Annual Salary", "Performance Score", "Left Company"],
        rows,
    )  # fmt: skip


def marketing() -> None:
    rng = random.Random(11)
    # impressions per dollar, click rate, conversion rate
    channels = {
        "Search": (45, 0.045, 0.06), "Social": (120, 0.018, 0.025),
        "Email": (300, 0.03, 0.05), "Display": (220, 0.005, 0.012),
    }  # fmt: skip
    rows = []

    for week in range(40):
        for channel, (reach, clicks, sales) in channels.items():
            for audience in ("New", "Returning"):
                spend = round(rng.uniform(200, 1800) * (0.3 if channel == "Email" else 1), 2)
                seen = round(spend * reach * rng.uniform(0.8, 1.2))
                clicked = round(seen * clicks * rng.uniform(0.8, 1.2))
                boost = 1.5 if audience == "Returning" else 1
                bought = round(clicked * sales * boost * rng.uniform(0.7, 1.3))
                rows.append(
                    [date(2026, 1, 5) + timedelta(weeks=week), channel, audience, f"${spend:,.2f}",
                     seen, clicked, bought, f"${bought * rng.uniform(32, 48):,.2f}"]
                )  # fmt: skip

    write(
        "marketing.csv",
        ["Week", "Channel", "Audience", "Spend", "Impressions", "Clicks", "Conversions", "Revenue"],
        rows,
    )


if __name__ == "__main__":
    store_sales()
    employees()
    marketing()
