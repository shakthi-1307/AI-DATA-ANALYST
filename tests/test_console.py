"""Tests the SQL editor: queries that a user wrote, good and bad ones."""

import hashlib
import os
from threading import BoundedSemaphore

import pytest
from fastapi.testclient import TestClient

from backend import console
from backend.datasets import load_dataset
from backend.main import _with_latest, app
from tests.conftest import SALES


@pytest.fixture
def client():
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def path(client):
    reply = client.post("/api/datasets", files={"file": ("sales.csv", SALES)})
    return f"/api/datasets/{reply.json()['id']}"


def run(client, path, sql):
    return client.post(f"{path}/sql", json={"sql": sql})


def test_a_query_gives_a_table_and_a_chart(client, path):
    sql = "SELECT city, sum(quantity) AS total_sold FROM uploaded_data GROUP BY city ORDER BY 2 DESC"
    reply = run(client, path, sql).json()
    assert reply["rows"][0] == {"city": "Mumbai", "total_sold": 7}
    assert reply["chart"]["type"] == "bar"
    # The names are the ones in the query
    assert [column["label"] for column in reply["columns"]] == ["city", "total_sold"]
    assert reply["truncated"] is False and reply["version"] == ""


@pytest.mark.parametrize(
    "sql",
    [
        "from uploaded_data",
        "select * from uploaded_data;",
        "SELECT * FROM UPLOADED_DATA -- all rows",
        "with a as (select * from uploaded_data) select * from a",
        "select * exclude (city) from uploaded_data",
        "select *, row_number() over (order by quantity) as place from uploaded_data",
        "select * from uploaded_data where city ilike '%a%' or city = ';'",
    ],
)
def test_normal_ways_of_writing_work(client, path, sql):
    reply = run(client, path, sql)
    assert reply.status_code == 200, reply.text
    assert reply.json()["rows"]


@pytest.mark.parametrize(
    "sql, message",
    [
        ("", "Write a query first"),
        ("  \n-- only a comment", "Write a query first"),
        ("select 1; select 2", "one query at a time"),
        ("selec city from uploaded_data", 'near "selec"'),
        ("select cty from uploaded_data", '"city"'),
        ("select sum(city) from uploaded_data", "sum"),
        ("select * from sales", "uploaded_data"),
        ("select * from read_text('.env')", "not allowed"),
        ("select * from '/etc/passwd'", "uploaded_data"),
        ("drop table uploaded_data", "SELECT or WITH"),
        ("update uploaded_data set quantity = 0", "SELECT or WITH"),
        ("copy uploaded_data to 'x.csv'", "SELECT or WITH"),
        ("set memory_limit = '9GB'", "SELECT or WITH"),
        ("(" * 3000, "syntax"),
        ("select " + "*," * 500 + "1 from uploaded_data", "too many columns"),
        ("select error('stop')", "stop"),
    ],
)
def test_problems_are_explained(client, path, sql, message):
    reply = run(client, path, sql)
    assert reply.status_code == 400, reply.text
    assert message in reply.json()["detail"]
    assert "\x1b" not in reply.json()["detail"]


def test_a_broken_character_is_refused(client, path):
    reply = client.post(
        f"{path}/sql",
        content=b'{"sql": "select \'\\ud800\'"}',
        headers={"Content-Type": "application/json"},
    )
    assert reply.status_code == 422 and "Check what you entered" in reply.json()["detail"]


def test_empty_result(client, path):
    reply = run(client, path, "select city from uploaded_data where false").json()
    assert reply["rows"] == [] and reply["chart"] is None
    assert reply["columns"][0]["name"] == "city"


def test_values_that_browsers_cannot_hold(client, path):
    row = run(
        client, path, "select 9007199254740993 a, null::bigint b, 'inf'::double c, [1,2] d, true e, 1 a"
    ).json()["rows"][0]
    assert row == {"a": "9007199254740993", "b": None, "c": None, "d": "[1, 2]", "e": True, "a_2": 1}


def test_long_results_are_cut_on_the_page_but_not_in_the_file(client, path):
    sql = "select range as n, 'x' as t from range(1200)"
    reply = run(client, path, sql).json()
    assert len(reply["rows"]) == 500 and reply["truncated"] is True

    file = client.post(f"{path}/sql/download", json={"sql": sql})
    assert file.status_code == 200
    lines = file.content.decode("utf-8-sig").splitlines()
    assert lines[0] == "n,t" and len(lines) == 1201 and lines[-1] == "1199,x"


def test_download_is_safe_and_explains_problems(client, path):
    file = client.post(f"{path}/sql/download", json={"sql": "select '=1+1' as a, 'தமிழ்' as b, -5 as c"})
    assert file.content.decode("utf-8-sig").splitlines() == ["a,b,c", "'=1+1,தமிழ்,-5"]
    reply = client.post(f"{path}/sql/download", json={"sql": "select nope from uploaded_data"})
    assert reply.status_code == 400 and "nope" in reply.json()["detail"]


def test_slow_queries_are_stopped(client, path, monkeypatch):
    monkeypatch.setattr(console, "RUN_SECONDS", 1)
    reply = run(client, path, "select count(*) from range(10000000) a, range(1000000) b where (a.range*b.range)%7=3")
    assert reply.status_code == 400 and "stopped after 1 second" in reply.json()["detail"]


@pytest.mark.skipif(os.name == "nt", reason="Windows has no memory limit for a process")
def test_a_query_cannot_use_up_the_memory(client, path):
    reply = run(client, path, "select repeat('x', 100000000) from range(30)")
    assert reply.status_code == 400 and "too much memory" in reply.json()["detail"]
    assert run(client, path, "select 1 as one").json()["rows"] == [{"one": 1}]


def test_the_worker_does_not_get_the_ai_key(client, path, monkeypatch):
    seen = {}
    real = console.subprocess.run

    def look(*args, **kwargs):
        seen.update(kwargs["env"])
        return real(*args, **kwargs)

    monkeypatch.setattr(console.subprocess, "run", look)
    assert run(client, path, "select 1").status_code == 200
    assert "GROQ_API_KEY" not in seen


def test_changes_from_prepare_are_used(client, path):
    step = {"type": "column", "label": "Revenue", "formula": "quantity * unit_price"}
    data = client.post(f"{path}/prepare/apply", json={"version": "", "step": step}).json()
    reply = run(client, path, "select sum(revenue) as total from uploaded_data").json()
    assert reply["rows"] == [{"total": 46500}]
    assert reply["version"] == data["version"] != ""


def test_a_change_during_the_query_is_handled(client, path):
    """The old data can be deleted between loading the details and running the query."""
    seen = []

    def function(dataset, sql):
        seen.append(dataset["version"])
        if len(seen) == 1:
            raise FileNotFoundError
        return sql

    owner = hashlib.sha256(client.cookies["visitor"].encode()).hexdigest()
    dataset = load_dataset(path.rsplit("/", 1)[1].replace("-", ""), owner)
    assert _with_latest(function, {**dataset, "version": "deadbeef"}, "x") == "x"
    assert seen == ["deadbeef", ""]


def test_other_visitors_cannot_query_a_file(client, path):
    with TestClient(app) as stranger:
        assert run(stranger, path, "select 1").status_code == 404
        assert stranger.post(f"{path}/sql/download", json={"sql": "select 1"}).status_code == 404


def test_nothing_is_left_behind(client, path, upload_folder, tmp_path_factory, monkeypatch):
    folder = tmp_path_factory.mktemp("work")
    monkeypatch.setattr(console.tempfile, "tempdir", str(folder))
    before = sorted(upload_folder.iterdir())
    run(client, path, "select 1")
    client.post(f"{path}/sql/download", json={"sql": "select 1"})
    client.post(f"{path}/sql/download", json={"sql": "select nope"})
    assert sorted(upload_folder.iterdir()) == before
    assert list(folder.iterdir()) == []


def test_busy_server(client, path, monkeypatch):
    full = BoundedSemaphore(1)
    full.acquire()
    monkeypatch.setattr(console, "_places", full)
    monkeypatch.setattr(console, "QUEUE_SECONDS", 0.1)
    assert run(client, path, "select 1").status_code == 503


def test_units_survive_select_star(client):
    data = b"city,price\nGoa,\xe2\x82\xb9500\nPune,\xe2\x82\xb9700\n"
    made = client.post("/api/datasets", files={"file": ("a.csv", data)}).json()
    path = f"/api/datasets/{made['id']}"

    def unit(sql):
        return run(client, path, sql).json()["columns"][-1]["unit"]

    assert unit("select * from uploaded_data") == "₹"
    assert unit("select *, count(*) over () as n from uploaded_data") is None
    assert unit("select * from (select count(*) as price from uploaded_data)") is None
