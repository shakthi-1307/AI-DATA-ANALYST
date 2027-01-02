"""Tests cleaning through the API: preview, apply, undo and everything around it."""

import hashlib
import random
import time

import pytest
from fastapi.testclient import TestClient

from backend import datasets
from backend.limits import limiter
from backend.main import app
from backend.query import data_key, run_query

MESSY = (
    "Order Date,City,Product,Quantity,Unit Price,Note\n"
    "2026-01-05,Bangalore,Keyboard,2,₹1500,\n"
    "2026-01-09,bangalore,Mouse,,₹600,\n"
    "2026-02-02,Chennai,Monitor,1,₹12000,\n"
    "2026-02-02,Chennai,Monitor,1,₹12000,\n"
    "2026-02-14,Bengaluru,,3,₹1500,\n"
    ",Mumbai,Monitor,4,,\n"
    '2026-03-03,"D\'Souza ""Market""",Mouse,2,₹600,\n'
).encode()


@pytest.fixture
def client():
    limiter._times.clear()
    with TestClient(app) as test_client:
        yield test_client


class File:
    """One uploaded file, with the calls that the Prepare tab makes."""

    def __init__(self, client, content=MESSY):
        self.client = client
        self.data = client.post("/api/datasets", files={"file": ("a.csv", content)}).json()
        self.path = f"/api/datasets/{self.data['id']}"

    def preview(self, **step):
        return self.client.post(f"{self.path}/prepare/preview", json={"step": step})

    def apply(self, version=None, **step):
        version = self.data["version"] if version is None else version
        reply = self.client.post(
            f"{self.path}/prepare/apply", json={"version": version, "step": step}
        )
        if reply.status_code == 200:
            self.data = reply.json()
        return reply

    def undo(self, step_id=None):
        reply = self.client.post(
            f"{self.path}/prepare/undo", json={"version": self.data["version"], "step_id": step_id}
        )
        if reply.status_code == 200:
            self.data = reply.json()
        return reply

    @property
    def steps(self):
        return self.client.get(f"{self.path}/prepare").json()["steps"]

    def column(self, name):
        rows = self.client.get(f"{self.path}/rows?limit=200").json()
        return [row[name] for row in rows]


@pytest.fixture
def file(client):
    return File(client)


def test_copies_are_removed_and_order_is_kept(file):
    shown = file.preview(type="duplicates").json()
    assert (shown["rows_before"], shown["rows_after"]) == (7, 6)
    assert shown["removed"]["rows"][0][1] == "Chennai"
    assert shown["removed"]["units"][4] == "₹"
    assert file.apply(type="duplicates").status_code == 200
    assert file.data["row_count"] == 6
    assert file.column("product") == ["Keyboard", "Mouse", "Monitor", None, "Monitor", "Mouse"]
    assert not any("still counted" in note for note in file.data["notes"])


def test_preview_changes_nothing(file):
    before = file.client.get(file.path).json()
    file.preview(type="duplicates")
    file.preview(type="column", label="X", formula="quantity + 1")
    assert file.client.get(file.path).json() == before


def test_spelling_with_quotes_in_the_text(file):
    groups = [
        {"to": "Bangalore", "values": ["Bangalore", "bangalore", "Bengaluru"]},
        {"to": "It's \"new\"; DROP TABLE x; --", "values": ["D'Souza \"Market\""]},
    ]
    assert file.apply(type="spelling", column="city", groups=groups).status_code == 200
    assert file.column("city") == [
        "Bangalore", "Bangalore", "Chennai", "Chennai", "Bangalore", "Mumbai",
        "It's \"new\"; DROP TABLE x; --",
    ]  # fmt: skip


def test_names_can_be_swapped(file):
    groups = [{"to": "Mumbai", "values": ["Chennai"]}, {"to": "Chennai", "values": ["Mumbai"]}]
    file.apply(type="spelling", column="city", groups=groups)
    assert file.column("city")[2:6] == ["Mumbai", "Mumbai", "Bengaluru", "Chennai"]


@pytest.mark.parametrize(
    "action, value, expected",
    [("median", "", 2), ("mean", "", 2), ("zero", "", 0), ("value", "7", 7), ("value", "₹ 1,000", 1000)],
)
def test_filling_numbers(file, action, value, expected):
    assert file.apply(type="missing", column="quantity", action=action, value=value).status_code == 200
    assert file.column("quantity")[1] == expected
    assert next(c for c in file.data["columns"] if c["name"] == "quantity")["type"] == "BIGINT"


def test_filling_text(file):
    file.apply(type="missing", column="product", action="common")
    assert file.column("product")[4] == "Monitor"
    file.undo()
    file.apply(type="missing", column="product", action="value", value="Can't say")
    assert file.column("product")[4] == "Can't say"


def test_removing_rows_and_columns(file):
    file.apply(type="missing", column="order_date", action="remove")
    assert file.data["row_count"] == 6
    file.apply(type="missing", column="note", action="drop")
    assert "note" not in [column["name"] for column in file.data["columns"]]


def test_numbers_that_do_not_fit(file):
    for value in ("2.5", "abc", "", "1e999", "nan", "inf"):
        reply = file.preview(type="missing", column="quantity", action="value", value=value)
        assert reply.status_code == 400, value


def test_impossible_changes_are_explained(file):
    cases = [
        dict(type="missing", column="note", action="remove"),
        dict(type="missing", column="note", action="median"),
        dict(type="missing", column="note", action="common"),
        dict(type="missing", column="city", action="mean"),
        dict(type="missing", column="city", action="unknown"),
        dict(type="missing", column="order_date", action="value", value="2026-01-01"),
        dict(type="missing", column="nope", action="remove"),
        dict(type="outliers", column="city", low=0, high=1, action="empty"),
        dict(type="outliers", column="quantity", low=0, high=100, action="empty"),
        dict(type="spelling", column="quantity", groups=[{"to": "a", "values": ["b"]}]),
        dict(type="spelling", column="city", groups=[{"to": "a", "values": ["not there"]}]),
        dict(type="spelling", column="city", groups=[{"to": "a", "values": ["Mumbai"]}, {"to": "b", "values": ["Mumbai"]}]),
        dict(type="column", label="City", formula="quantity"),
        dict(type="column", label=" ", formula="quantity"),
        dict(type="column", label="X", formula="city * 2"),
        dict(type="column", label="X", formula="quantity / 0"),
    ]  # fmt: skip
    before = file.client.get(file.path).json()
    for case in cases:
        for reply in (file.preview(**case), file.apply(**case)):
            assert reply.status_code == 400, case
            assert reply.json()["detail"].endswith((".", ")", "?")), reply.json()
    assert file.client.get(file.path).json() == before


def test_invalid_requests_are_refused(file):
    for step in (
        {"type": "nope"},
        {"type": "spelling", "column": "city", "groups": []},
        {"type": "spelling", "column": "city", "groups": [{"to": "  ", "values": ["Mumbai"]}]},
        {"type": "outliers", "column": "quantity", "low": "x", "high": 1, "action": "empty"},
        {"type": "column", "label": "x" * 100, "formula": "quantity"},
    ):
        assert file.preview(**step).status_code == 422


def test_unusual_values(file):
    file.apply(type="outliers", column="unit_price", low=0, high=5000, action="empty")
    assert file.column("unit_price")[2:4] == [None, None]
    file.undo()
    file.apply(type="outliers", column="unit_price", low=0, high=5000, action="remove")
    # The row with an empty price is not unusual, so it stays
    assert file.data["row_count"] == 5


def test_rows_cannot_all_be_removed(file):
    file.apply(type="missing", column="quantity", action="zero")
    reply = file.apply(type="outliers", column="quantity", low=100, high=200, action="remove")
    assert reply.status_code == 400 and "every row" in reply.json()["detail"]
    assert file.data["row_count"] == 7


def test_two_changes_at_the_same_moment(file):
    """Only one of two requests for the same version may win."""
    from concurrent.futures import ThreadPoolExecutor

    version = file.data["version"]
    steps = [
        {"type": "missing", "column": "quantity", "action": "zero"},
        {"type": "duplicates"},
        {"type": "missing", "column": "product", "action": "unknown"},
        {"type": "column", "label": "X", "formula": "quantity + 1"},
    ]
    with ThreadPoolExecutor(4) as pool:
        replies = list(pool.map(lambda step: file.apply(version=version, **step).status_code, steps))
    assert sorted(replies) == [200, 409, 409, 409]
    assert len(file.steps) == 1


def test_new_columns_are_used_everywhere(file):
    reply = file.apply(type="column", label="Revenue", formula="quantity * unit_price")
    assert reply.status_code == 200
    column = file.data["columns"][-1]
    assert (column["unit"], column["role"], column["formula"]) == ("₹", "measure", "Quantity × Unit Price")
    assert file.column("revenue") == [3000, None, 12000, 12000, 4500, None, 1200]
    assert file.data["overview"]["kpis"][0]["label"] == "Total revenue"
    assert file.data["overview"]["kpis"][0]["value"] == 32700


def test_new_columns_use_cleaned_values(file):
    """A gap that is filled later also reaches a column that was added before."""
    file.apply(type="column", label="Revenue", formula="quantity * unit_price")
    file.apply(type="missing", column="quantity", action="value", value="10")
    assert file.column("revenue")[1] == 6000


def test_a_column_that_is_needed_cannot_be_removed(file):
    file.apply(type="column", label="Revenue", formula="quantity * unit_price")
    file.apply(type="column", label="Double", formula="revenue * 2")
    reply = file.undo(next(step["id"] for step in file.steps if "Revenue" in step["summary"]))
    assert reply.status_code == 400 and "Remove “Double” first" in reply.json()["detail"]
    reply = file.preview(type="missing", column="quantity", action="drop")
    assert reply.status_code == 400 and "Revenue" in reply.json()["detail"]
    assert file.column("double")[0] == 6000


def test_column_names_never_collide(file):
    for label in ("Order", "order!", "ORDER?", "Select", "123", "விலை", "_row", "state"):
        reply = file.apply(type="column", label=label, formula="quantity + 1")
        assert reply.status_code == 200, (label, reply.json())
    names = [column["name"] for column in file.data["columns"]]
    assert len(set(names)) == len(names)
    for name in names:
        assert run_query(data_key(file.data), f'SELECT "{name}" FROM uploaded_data')["rows"]


def test_undo_gives_back_exactly_the_same_file(file, upload_folder):
    first = file.client.get(file.path).json()
    original = upload_folder / f"{file.data['id']}.duckdb"
    fingerprint = hashlib.md5(original.read_bytes()).hexdigest()
    file.apply(type="duplicates")
    file.apply(type="missing", column="quantity", action="mean")
    file.apply(type="column", label="Revenue", formula="quantity * unit_price")
    assert file.undo().status_code == 200
    assert file.client.get(file.path).json() == first
    assert hashlib.md5(original.read_bytes()).hexdigest() == fingerprint
    # Old versions do not pile up
    assert sorted(path.suffix for path in upload_folder.iterdir()) == [".duckdb", ".json"]


def test_one_change_in_the_middle_can_be_undone(file):
    file.apply(type="missing", column="quantity", action="zero")
    file.apply(type="duplicates")
    file.apply(type="missing", column="product", action="unknown")
    file.undo(file.steps[1]["id"])
    assert file.data["row_count"] == 7
    assert file.column("quantity")[1] == 0 and file.column("product")[4] == "Unknown"


def test_a_second_tab_cannot_overwrite_changes(file):
    old = file.data["version"]
    file.apply(type="duplicates")
    assert file.apply(version=old, type="missing", column="quantity", action="zero").status_code == 409
    assert len(file.steps) == 1
    reply = file.client.post(
        f"{file.path}/prepare/undo", json={"version": file.data["version"], "step_id": "0" * 8}
    )
    assert reply.status_code == 409


def test_other_visitors_cannot_clean_a_file(file):
    with TestClient(app) as stranger:
        for reply in (
            stranger.get(f"{file.path}/prepare"),
            stranger.get(f"{file.path}/prepare/values?column=city"),
            stranger.get(f"{file.path}/download"),
            stranger.post(f"{file.path}/prepare/preview", json={"step": {"type": "duplicates"}}),
            stranger.post(f"{file.path}/prepare/apply", json={"version": "", "step": {"type": "duplicates"}}),
            stranger.post(f"{file.path}/prepare/undo", json={"version": ""}),
        ):
            assert reply.status_code == 404


def test_value_list(file):
    values = file.client.get(f"{file.path}/prepare/values?column=city").json()
    assert {"value": "Chennai", "count": 2} in values
    for column in ("quantity", "nope", 'city"; DROP TABLE x'):
        assert file.client.get(f"{file.path}/prepare/values", params={"column": column}).status_code == 400


def test_download_has_the_changes(file):
    file.apply(type="duplicates")
    file.apply(type="column", label="Revenue", formula="quantity * unit_price")
    reply = file.client.get(f"{file.path}/download")
    lines = reply.content.decode("utf-8-sig").splitlines()
    assert lines[0] == "Order Date,City,Product,Quantity,Unit Price,Note,Revenue"
    assert lines[1] == "2026-01-05,Bangalore,Keyboard,2,1500,,3000"
    assert len(lines) == 7
    assert "a%20cleaned.csv" in reply.headers["content-disposition"]


def test_download_cannot_run_formulas_in_excel(client):
    file = File(client, b"a,b\n=1+1,x\n@x,y\n-5 kg,z\n+91 98,w\n-cmd,v\n")
    lines = client.get(f"{file.path}/download").content.decode("utf-8-sig").splitlines()
    assert [line.split(",")[0] for line in lines[1:]] == ["'=1+1", "'@x", "-5 kg", "+91 98", "'-cmd"]


def test_ideas_from_old_data_are_not_kept(file):
    from backend.prepare import save_ideas

    owner_file = datasets.load_dataset(file.data["id"], _owner(file))
    assert save_ideas(owner_file, {"ideas": []}) is True
    file.apply(type="duplicates")
    assert file.data["ideas"] is None
    assert save_ideas(owner_file, {"ideas": []}) is False
    assert len(file.steps) == 1


def _owner(file):
    token = file.client.cookies["visitor"]
    return hashlib.sha256(token.encode()).hexdigest()


def test_files_from_before_this_feature_still_work(file):
    dataset = datasets.load_dataset(file.data["id"], _owner(file))
    for key in ("version", "steps", "base_columns", "problem_count"):
        del dataset[key]
    datasets.save_details(dataset)
    assert file.client.get(file.path).json()["version"] == ""
    assert file.apply(type="duplicates").status_code == 200
    assert file.undo().status_code == 200


def test_cleanup_keeps_the_current_version_only(file, upload_folder, monkeypatch):
    file.apply(type="duplicates")
    current = {path.name for path in upload_folder.iterdir()}
    (upload_folder / f"{file.data['id']}.deadbeef.duckdb").write_bytes(b"left over")
    now = time.time()
    monkeypatch.setattr(datasets.time, "time", lambda: now + 2 * 3600)
    datasets.delete_old_files()
    assert {path.name for path in upload_folder.iterdir()} == current
    monkeypatch.setattr(datasets.time, "time", lambda: now + 25 * 3600)
    datasets.delete_old_files()
    assert list(upload_folder.iterdir()) == []


def test_delete_removes_cleaned_data_too(file, upload_folder):
    file.apply(type="duplicates")
    assert file.client.delete(file.path).status_code == 204
    assert list(upload_folder.iterdir()) == []


def test_a_failure_leaves_the_data_as_it_was(file, upload_folder, monkeypatch):
    from backend import prepare

    before = sorted(path.name for path in upload_folder.iterdir())
    monkeypatch.setattr(prepare, "refresh", lambda *args: 1 / 0)
    with pytest.raises(ZeroDivisionError):
        file.apply(type="duplicates")
    assert sorted(path.name for path in upload_folder.iterdir()) == before
    assert file.client.get(file.path).json()["version"] == ""


def test_questions_keep_working_while_data_changes(file):
    """A reader that is open during a change keeps its version of the data."""
    from backend.query import open_dataset

    with open_dataset(data_key(file.data)) as conn:
        assert file.apply(type="duplicates").status_code == 200
        assert file.undo().status_code == 200
        assert conn.execute("SELECT count(*) FROM uploaded_data").fetchone()[0] == 7


@pytest.mark.parametrize("seed", range(12))
def test_random_changes_on_random_files(client, seed):
    """Whatever a user does, there is no crash, and undo brings everything back."""
    rng = random.Random(seed)
    cells = ["", "a", "A", "b ", "x'y", 'q"q', "1", "2.5", "₹5", "2026-01-05", "NA", "ü", "-", "0", "99999"]
    width = rng.randint(1, 5)
    header = [rng.choice(["Order", "a", "City", "Qty", "Unit Price", "", "Total"]) for _ in range(width)]
    rows = [[rng.choice(cells) for _ in range(width)] for _ in range(rng.randint(2, 40))]
    for column in range(width):
        if rng.random() < 0.5:
            for row in rows:
                row[column] = rng.choice(["", str(rng.randint(0, 9))])
    lines = [header, *rows]
    text = "\n".join(",".join('"' + c.replace('"', '""') + '"' for c in line) for line in lines)
    reply = client.post("/api/datasets", files={"file": ("r.csv", text.encode())})

    if reply.status_code == 400:
        return

    file = File(client, text.encode())
    first = client.get(file.path).json()

    for number in range(14):
        columns = [column["name"] for column in file.data["columns"]]
        name = rng.choice(columns)
        found = client.get(f"{file.path}/prepare").json()["problems"]
        step = rng.choice(
            [
                {"type": "duplicates"},
                {"type": "missing", "column": name, "value": rng.choice(["", "5", "x"]),
                 "action": rng.choice(["median", "mean", "zero", "unknown", "common", "value", "remove", "drop"])},
                {"type": "outliers", "column": name, "low": 1, "high": 5, "action": rng.choice(["empty", "remove"])},
                {"type": "column", "label": f"New {number}", "formula": rng.choice(
                    [f'"{name}" * 2', f'"{name}" / 0', f"\"{name}\" || 'x'", f'year("{name}")', f'"{name}" > 1'])},
                *[{"type": "spelling", "column": p["column"],
                   "groups": [{"to": g["to"], "values": [v["value"] for v in g["values"]]} for g in p["groups"]]}
                  for p in found if p["type"] == "spelling"],
            ]
        )  # fmt: skip
        shown, done = file.preview(**step), file.apply(**step)
        assert shown.status_code in (200, 400), (step, shown.text)
        # The preview tells the truth about what applying will do
        assert done.status_code == shown.status_code, (step, shown.text, done.text)
        if done.status_code == 200:
            assert file.data["row_count"] == shown.json()["rows_after"]
        if file.steps and rng.random() < 0.25:
            assert file.undo(rng.choice(file.steps)["id"]).status_code in (200, 400)

    if file.steps:
        assert file.undo().status_code == 200
    assert client.get(file.path).json() == first
