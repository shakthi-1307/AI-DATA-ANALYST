"""Tests the whole app through its API, with a scripted stand-in for the AI."""

import json
import os
import time

import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage

import agent.graph as graph_module
import agent.llm as llm_module
from backend import config, datasets
from backend.limits import Limiter, limiter
from backend.main import app
from tests.conftest import SALES

BY_CITY = (
    'SELECT "city", SUM("quantity" * "unit_price") AS total_sales '
    "FROM uploaded_data GROUP BY 1 ORDER BY 2 DESC"
)


class FakeAI:
    """Replies with the given messages, one after another."""

    def __init__(self, *replies):
        self.replies = list(replies)
        self.seen = []

    def bind_tools(self, tools):
        return self

    def bind(self, **options):
        return self

    async def ainvoke(self, messages):
        self.seen.append(messages)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


def sql(query):
    call = {"name": "run_readonly_query", "args": {"sql": query}, "id": "c1", "type": "tool_call"}
    return AIMessage(content="", tool_calls=[{**call, "id": f"c{time.perf_counter_ns()}"}])


@pytest.fixture
def ai(monkeypatch):
    def use(*replies):
        fake = FakeAI(*replies)
        monkeypatch.setattr(graph_module, "llm", fake)
        monkeypatch.setattr(llm_module, "llm", fake)
        return fake

    return use


@pytest.fixture
def client():
    limiter._times.clear()
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def uploaded(client):
    return client.post("/api/datasets", files={"file": ("sales.csv", SALES)}).json()


def ask(client, dataset, question="Which city sells most?", **extra):
    return client.post(f"/api/datasets/{dataset['id']}/ask", json={"question": question, **extra})


def test_upload_returns_an_overview(uploaded):
    assert uploaded["row_count"] == 5
    assert uploaded["overview"]["charts"]
    assert "owner" not in uploaded


def test_answer_with_chart_and_check(client, uploaded, ai):
    fake = ai(sql(BY_CITY), AIMessage(content="Mumbai leads with 27,000."))
    answer = ask(client, uploaded).json()
    assert answer["status"] == "ok"
    assert answer["check"] == {"matched": 1, "unmatched": [], "wrong": []}
    assert answer["results"][0]["chart"]["type"] == "bar"
    assert answer["results"][0]["rows"][0] == {"city": "Mumbai", "total_sales": 27000}
    prompt = fake.seen[0][0].content
    assert '"unit_price" BIGINT' in prompt and "Chennai, Mumbai, Delhi" in prompt


def test_wrong_number_is_flagged(client, uploaded, ai):
    ai(sql(BY_CITY), AIMessage(content="Mumbai leads with 31,000."))
    assert ask(client, uploaded).json()["check"]["unmatched"] == ["31,000"]


def test_failed_query_is_corrected(client, uploaded, ai):
    fake = ai(sql("SELECT cty FROM uploaded_data"), sql(BY_CITY), AIMessage(content="Mumbai."))
    answer = ask(client, uploaded).json()
    assert (answer["status"], answer["retry_count"]) == ("ok", 1)
    # The AI must see the real database error, not only a code
    assert any("cty" in str(message.content) for message in fake.seen[1][1:])


def test_gives_up_after_two_retries(client, uploaded, ai):
    ai(*[sql("SELECT nope FROM uploaded_data") for _ in range(3)])
    answer = ask(client, uploaded).json()
    assert (answer["status"], answer["retry_count"], answer["results"]) == ("failed", 2, [])


def test_follow_up_questions_get_the_history(client, uploaded, ai):
    fake = ai(AIMessage(content="ok"))
    history = [{"question": "Sales by city?", "answer": "Mumbai leads.", "sql": BY_CITY}]
    ask(client, uploaded, "now by month", history=history)
    texts = [str(message.content) for message in fake.seen[0]]
    assert "Sales by city?" in texts[1] and BY_CITY in texts[2] and texts[3] == "now by month"


def test_only_part_of_a_long_result_goes_to_the_ai(client, uploaded, ai):
    fake = ai(sql("SELECT range AS n FROM range(300)"), AIMessage(content="Done."))
    answer = ask(client, uploaded).json()
    assert len(answer["results"][0]["rows"]) == 300
    assert len(json.loads(fake.seen[1][-1].content)["results"]) == config.MAX_LLM_ROWS


def test_personal_values_are_not_described_to_the_ai(client, ai):
    rows = "".join(f"person{n}@mail.com,Asha{n % 3},{n}\n" for n in range(20))
    dataset = client.post(
        "/api/datasets", files={"file": ("a.csv", f"Email,Customer Name,Spend\n{rows}".encode())}
    ).json()
    fake = ai(AIMessage(content="ok"))
    ask(client, dataset)
    prompt = fake.seen[0][0].content
    assert "mail.com" not in prompt and "Asha" not in prompt


PLAN = json.dumps(
    {
        "summary": "Orders of a small shop.",
        "analyses": [
            {"question": "Sales by city", "sql": BY_CITY},
            {"question": "Broken", "sql": "SELECT nope FROM uploaded_data"},
        ],
    }
)


def idea(finding, evidence=1):
    return {"title": "Do it", "finding": finding, "suggestion": "s", "check": "c", "evidence": evidence}


def test_ideas_with_wrong_numbers_are_left_out(client, uploaded, ai):
    ideas = [idea("Mumbai sold 27,000."), idea("Sales will grow by 40%."), idea("x", evidence=9)]
    ai(AIMessage(content=PLAN), AIMessage(content=json.dumps({"ideas": ideas})))
    reply = client.post(f"/api/datasets/{uploaded['id']}/ideas", json={"goal": "grow"}).json()
    assert [item["finding"] for item in reply["ideas"]] == ["Mumbai sold 27,000."]
    assert reply["dropped"] == 2
    assert reply["ideas"][0]["evidence"]["rows"][0]["city"] == "Mumbai"
    # The ideas are saved with the file
    assert client.get(f"/api/datasets/{uploaded['id']}").json()["ideas"]["goal"] == "grow"


def test_unusable_ai_reply_is_a_clear_error(client, uploaded, ai):
    ai(AIMessage(content="no json"), AIMessage(content="{}"))
    reply = client.post(f"/api/datasets/{uploaded['id']}/ideas", json={})
    assert reply.status_code == 502
    assert "Try again" in reply.json()["detail"]


def test_missing_key_is_explained(client, uploaded, monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "")
    reply = ask(client, uploaded)
    assert reply.status_code == 503
    assert "GROQ_API_KEY" in reply.json()["detail"]


def test_unknown_errors_do_not_leak_details(client, uploaded, ai):
    ai(RuntimeError("secret detail"))
    reply = ask(client, uploaded)
    assert reply.status_code == 502
    assert "secret" not in reply.text


def test_other_visitors_cannot_see_a_file(client, uploaded):
    with TestClient(app) as stranger:
        path = f"/api/datasets/{uploaded['id']}"
        assert stranger.get(path).status_code == 404
        assert stranger.get(f"{path}/rows").status_code == 404
        assert ask(stranger, uploaded).status_code == 404
        assert stranger.post(f"{path}/ideas", json={}).status_code == 404
        assert stranger.delete(path).status_code == 404
        assert stranger.get("/api/datasets").json() == []
    assert client.get(path).status_code == 200


def test_delete_removes_every_trace(client, uploaded, upload_folder):
    assert client.delete(f"/api/datasets/{uploaded['id']}").status_code == 204
    assert client.get(f"/api/datasets/{uploaded['id']}").status_code == 404
    assert list(upload_folder.iterdir()) == []


def test_failed_upload_leaves_nothing_behind(client, upload_folder, monkeypatch):
    def fail(dataset):
        raise RuntimeError

    monkeypatch.setattr(datasets, "build_overview", fail)
    assert client.post("/api/datasets", files={"file": ("a.csv", SALES)}).status_code == 400
    assert list(upload_folder.iterdir()) == []


def test_old_files_are_deleted(client, uploaded, upload_folder):
    assert datasets.delete_old_files() == 0
    old = time.time() - config.KEEP_FILES_HOURS * 3600 - 10
    for path in upload_folder.iterdir():
        os.utime(path, (old, old))
    assert datasets.delete_old_files() == 2
    assert list(upload_folder.iterdir()) == []


def test_expired_files_cannot_be_opened(client, uploaded, monkeypatch):
    later = time.time() + config.KEEP_FILES_HOURS * 3600 + 10
    monkeypatch.setattr(datasets.time, "time", lambda: later)
    assert client.get(f"/api/datasets/{uploaded['id']}").status_code == 404


def test_file_names_cannot_escape_the_folder(client, upload_folder):
    reply = client.post("/api/datasets", files={"file": ("../../evil.csv", SALES)}).json()
    assert reply["filename"] == "evil.csv"
    assert {path.stem for path in upload_folder.iterdir()} == {reply["id"]}


def test_size_limit(client):
    big = b"a\n" + b"1\n" * (config.MAX_FILE_SIZE // 2)
    assert client.post("/api/datasets", files={"file": ("a.csv", big)}).status_code == 413


def test_full_server_is_explained(client, monkeypatch):
    monkeypatch.setattr(datasets, "MAX_STORAGE_MB", 0)
    assert client.post("/api/datasets", files={"file": ("a.csv", SALES)}).status_code == 507


@pytest.mark.parametrize("name", ["sales", "employees", "marketing"])
def test_samples_open(client, name):
    assert client.post(f"/api/samples/{name}").status_code == 200


def test_unknown_sample(client):
    assert client.post("/api/samples/..%2F.env").status_code == 404
    assert client.post("/api/samples/nope").status_code == 404


def test_rows_are_paged(client, uploaded):
    path = f"/api/datasets/{uploaded['id']}/rows"
    assert len(client.get(f"{path}?limit=2").json()) == 2
    assert len(client.get(f"{path}?offset=4").json()) == 1
    assert client.get(f"{path}?limit=9999").status_code == 422


def test_limiter():
    from fastapi import HTTPException

    rules = Limiter()
    rules.use("a", 2, 60, "slow down")
    rules.use("a", 2, 60, "slow down")
    rules.use("b", 2, 60, "slow down")
    with pytest.raises(HTTPException) as problem:
        rules.use("a", 2, 60, "slow down")
    assert problem.value.status_code == 429
    assert int(problem.value.headers["Retry-After"]) <= 61


def test_cookie_is_protected(client):
    cookie = client.get("/api/datasets").headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie


def test_ideas_are_readable_and_chart_the_right_number(client, uploaded, ai):
    query = (
        "SELECT city, count(*) AS row_count, avg(quantity) AS average_quantity "
        "FROM uploaded_data GROUP BY 1 ORDER BY 1"
    )
    plan = {"summary": "s", "analyses": [{"question": "q", "sql": query}]}
    found = {**idea("average_quantity is 3.5 in Mumbai."), "measure": "average_quantity"}
    ai(AIMessage(content=json.dumps(plan)), AIMessage(content=json.dumps({"ideas": [found, found]})))
    reply = client.post(f"/api/datasets/{uploaded['id']}/ideas", json={}).json()
    assert len(reply["ideas"]) == 1
    assert reply["ideas"][0]["finding"] == "average quantity is 3.5 in Mumbai."
    assert reply["ideas"][0]["evidence"]["chart"]["value"] == "average_quantity"
    assert reply["ideas"][0]["evidence"]["rows"][0]["city"] == "Mumbai"


def test_a_wrong_claim_is_corrected_by_the_ai(client, uploaded, ai):
    fake = ai(
        sql(BY_CITY),
        AIMessage(content="Delhi has the highest sales, 4,500."),
        AIMessage(content="Mumbai has the highest sales, 27,000."),
    )
    answer = ask(client, uploaded).json()
    assert answer["answer"].startswith("Mumbai")
    assert answer["check"]["wrong"] == []
    assert "The highest is Mumbai at 27,000" in fake.seen[-1][1].content


def test_a_wrong_claim_that_stays_is_shown(client, uploaded, ai):
    wrong = "Delhi has the highest sales, 4,500."
    ai(sql(BY_CITY), AIMessage(content=wrong), AIMessage(content=wrong))
    assert ask(client, uploaded).json()["check"]["wrong"] == [
        "The highest is Mumbai at 27,000, not Delhi at 4,500."
    ]
