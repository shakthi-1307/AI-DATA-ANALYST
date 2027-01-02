import asyncio
import csv
import hashlib
import io
import json
import logging
import re
import secrets
import tempfile
from contextlib import asynccontextmanager
from typing import Annotated, Any
from urllib.parse import quote as quote_url
from uuid import UUID

from fastapi import Depends, FastAPI, Form, HTTPException, Query, Request, Response, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from pydantic import BaseModel, Field
from starlette.background import BackgroundTask
from starlette.concurrency import run_in_threadpool

from backend import config
from backend.ai_errors import AIProblem
from backend.dataset_agent import answer_question
from backend.console import ServerBusy, SqlProblem, export_sql, run_sql
from backend.datasets import (
    StorageFull,
    create_dataset,
    delete_dataset,
    delete_old_files,
    list_datasets,
    load_dataset,
    read_rows,
)
from backend.formula import FormulaProblem
from backend.ideas import find_ideas
from backend.ingest import FileProblem
from backend.limits import limiter
from backend.prepare import (
    OutOfDate,
    PrepareProblem,
    Step,
    apply_step,
    describe,
    list_values,
    preview,
    save_ideas,
    undo_all,
    undo_step,
)
from backend.query import data_key, open_dataset
from backend.values import csv_value

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

SAMPLES = {
    "sales": "store_sales.csv",
    "employees": "employees.csv",
    "marketing": "marketing.csv",
}


async def clean_up_regularly():
    while True:
        try:
            removed = await run_in_threadpool(delete_old_files)
            limiter.forget_old()
            if removed:
                logger.info("Deleted %d old files.", removed)
        except Exception:
            logger.exception("Cleanup failed")
        await asyncio.sleep(600)


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.analyst_graph = None
    app.state.analyst_lock = asyncio.Lock()
    cleanup = asyncio.create_task(clean_up_regularly())
    yield
    cleanup.cancel()


app = FastAPI(
    title="AI Data Analyst API",
    description="Upload a file, then ask questions about it",
    version="2.0.0",
    lifespan=lifespan,
)


@app.middleware("http")
async def protect(request: Request, call_next):
    size = request.headers.get("content-length", "0")

    # Refuse huge files before reading them. 1 MB is room for the form itself.
    if size.isdigit() and int(size) > config.MAX_FILE_SIZE + 1024 * 1024:
        return JSONResponse(
            {"detail": f"This file is larger than {config.MAX_FILE_MB} MB."}, status_code=413
        )

    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "same-origin"

    if not request.url.path.startswith(("/docs", "/redoc")):
        # Only our own scripts may run, and the page may only talk to our own server
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data:; font-src 'self' data:; "
            "frame-ancestors 'none'; form-action 'self'; base-uri 'none'"
        )

    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"

    return response


@app.exception_handler(RequestValidationError)
async def show_invalid_request(request: Request, problem: RequestValidationError):
    # The standard answer repeats the input, and fails if that is not valid text
    return JSONResponse({"detail": "Check what you entered, then try again."}, status_code=422)


@app.exception_handler(AIProblem)
async def show_ai_problem(request: Request, problem: AIProblem):
    if problem.__cause__:
        logger.error("AI request failed: %r", problem.__cause__)
    return JSONResponse({"detail": str(problem)}, status_code=problem.status)


# ------------------------------------------------------------------
# Who is asking
# ------------------------------------------------------------------


def get_owner(request: Request, response: Response) -> str:
    """Know a visitor by a random cookie, so that files stay private without a login."""
    token = request.cookies.get("visitor", "")

    if not re.fullmatch(r"[0-9a-f]{64}", token):
        token = secrets.token_hex(32)
        response.set_cookie(
            "visitor",
            token,
            max_age=30 * 86400,
            httponly=True,  # scripts cannot read it
            samesite="lax",  # other sites cannot send requests with it
            secure=config.COOKIE_SECURE,
        )

    return hashlib.sha256(token.encode()).hexdigest()


Owner = Annotated[str, Depends(get_owner)]


def get_dataset(dataset_id: UUID, owner: Owner) -> dict:
    dataset = load_dataset(dataset_id.hex, owner)

    if dataset is None:
        # The same answer for "missing" and "not yours", so nothing leaks
        raise HTTPException(404, "This file is no longer available. Upload it again.")

    return dataset


Dataset = Annotated[dict, Depends(get_dataset)]


def visitor_address(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def count_ai_request(request: Request, kind: str, limit: int) -> None:
    limiter.use(
        f"{kind}:{visitor_address(request)}",
        limit,
        3600,
        "You have reached the hourly limit. Try again later.",
    )
    limiter.use(
        "ai:everyone",
        config.AI_REQUESTS_PER_DAY,
        86400,
        "The app has reached its daily AI limit. Try again tomorrow.",
    )


def count_upload(request: Request) -> None:
    limiter.use(
        f"upload:{visitor_address(request)}",
        config.UPLOADS_PER_HOUR,
        3600,
        "You have reached the hourly upload limit. Try again later.",
    )


def for_browser(dataset: dict) -> dict:
    hidden = {"owner", "base_columns", "steps"}
    return {key: value for key, value in dataset.items() if key not in hidden}


# ------------------------------------------------------------------
# Files
# ------------------------------------------------------------------


@app.get("/health")
@app.get("/api/health")
def health_check():
    return {
        "status": "healthy",
        "service": "AI Data Analyst API",
        "ai_ready": config.ai_is_ready(),
        "max_file_mb": config.MAX_FILE_MB,
        "keep_files_hours": config.KEEP_FILES_HOURS,
    }


def _store(filename: str, content: bytes, owner: str, sheet: str | None = None) -> dict:
    try:
        return for_browser(create_dataset(filename, content, owner, sheet))
    except FileProblem as problem:
        raise HTTPException(400, str(problem)) from problem
    except StorageFull as problem:
        raise HTTPException(507, "The server is full right now. Try again later.") from problem
    except Exception as error:
        logger.exception("Upload failed")
        raise HTTPException(
            400, "This file could not be read. Check that it opens correctly, then try again."
        ) from error


@app.post("/api/datasets")
def upload_dataset(
    request: Request,
    file: UploadFile,
    owner: Owner,
    sheet: Annotated[str | None, Form(max_length=100)] = None,
):
    count_upload(request)

    # Read one byte past the limit, so we know if the file is too big
    content = file.file.read(config.MAX_FILE_SIZE + 1)

    if len(content) > config.MAX_FILE_SIZE:
        raise HTTPException(413, f"This file is larger than {config.MAX_FILE_MB} MB.")

    return _store(file.filename or "file", content, owner, sheet)


@app.post("/api/samples/{name}")
def open_sample(name: str, request: Request, owner: Owner):
    if name not in SAMPLES:
        raise HTTPException(404, "There is no sample with this name.")

    count_upload(request)
    path = config.SAMPLE_DIR / SAMPLES[name]
    return _store(path.name, path.read_bytes(), owner)


@app.get("/api/datasets")
def get_my_datasets(owner: Owner):
    return list_datasets(owner)


@app.get("/api/datasets/{dataset_id}")
def get_one_dataset(dataset: Dataset):
    return for_browser(dataset)


@app.get("/api/datasets/{dataset_id}/rows")
def get_rows(
    dataset: Dataset,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
):
    return read_rows(data_key(dataset), offset, limit)["rows"]


@app.delete("/api/datasets/{dataset_id}", status_code=204)
def remove_dataset(dataset: Dataset):
    delete_dataset(dataset["id"])


@app.get("/api/datasets/{dataset_id}/download")
def download_dataset(dataset: Dataset):
    """Send the current data, with all changes, as a CSV file."""

    def lines():
        buffer = io.StringIO()
        writer = csv.writer(buffer)
        buffer.write("\ufeff")  # tells Excel that the file is UTF-8
        writer.writerow([csv_value(column["label"]) for column in dataset["columns"]])

        with open_dataset(data_key(dataset)) as conn:
            cursor = conn.execute(f"SELECT * FROM {config.TABLE_NAME}")
            while rows := cursor.fetchmany(5000):
                writer.writerows([[csv_value(value) for value in row] for row in rows])
                yield buffer.getvalue().encode("utf-8")
                buffer.seek(0)
                buffer.truncate()

    name = re.sub(r"\.[^.]*$", "", dataset["filename"])
    ascii_name = re.sub(r"[^A-Za-z0-9 ._-]", "_", name) or "data"
    return StreamingResponse(
        lines(),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{ascii_name} cleaned.csv"; '
            f"filename*=UTF-8''{quote_url(name)}%20cleaned.csv"
        },
    )


# ------------------------------------------------------------------
# Cleaning the data and adding columns
# ------------------------------------------------------------------


@app.exception_handler(PrepareProblem)
@app.exception_handler(FormulaProblem)
def show_prepare_problem(request: Request, problem: Exception):
    return JSONResponse({"detail": str(problem)}, status_code=400)


@app.exception_handler(OutOfDate)
def show_out_of_date(request: Request, problem: OutOfDate):
    return JSONResponse(
        {"detail": "The data was changed in another tab. The latest version is shown now."},
        status_code=409,
    )


Version = Annotated[str, Field(pattern=r"^([0-9a-f]{8})?$")]


class PreviewRequest(BaseModel):
    step: Step


class ApplyRequest(BaseModel):
    version: Version
    step: Step


class UndoRequest(BaseModel):
    version: Version
    # Without a step, everything is undone
    step_id: Annotated[str, Field(pattern=r"^[0-9a-f]{8}$")] | None = None


def count_change(request: Request) -> None:
    limiter.use(
        f"prepare:{visitor_address(request)}",
        config.CHANGES_PER_HOUR,
        3600,
        "You have reached the hourly limit for changes. Try again later.",
    )


def _change(function, dataset: dict, *args) -> dict:
    try:
        return for_browser(function(dataset["id"], dataset["owner"], *args))
    except FileNotFoundError as error:
        raise HTTPException(404, "This file is no longer available. Upload it again.") from error
    except StorageFull as error:
        raise HTTPException(507, "The server is full right now. Try again later.") from error


@app.get("/api/datasets/{dataset_id}/prepare")
def get_preparation(dataset: Dataset):
    return describe(dataset)


@app.get("/api/datasets/{dataset_id}/prepare/values")
def get_values(dataset: Dataset, column: Annotated[str, Query(max_length=200)]):
    return list_values(dataset, column)


@app.post("/api/datasets/{dataset_id}/prepare/preview")
def preview_change(dataset: Dataset, body: PreviewRequest, request: Request):
    count_change(request)
    return preview(dataset, body.step)


@app.post("/api/datasets/{dataset_id}/prepare/apply")
def apply_change(dataset: Dataset, body: ApplyRequest, request: Request):
    count_change(request)
    return _change(apply_step, dataset, body.version, body.step)


@app.post("/api/datasets/{dataset_id}/prepare/undo")
def undo_change(dataset: Dataset, body: UndoRequest, request: Request):
    count_change(request)
    if body.step_id is None:
        return _change(undo_all, dataset, body.version)
    return _change(undo_step, dataset, body.version, body.step_id)


# ------------------------------------------------------------------
# SQL that the user writes
# ------------------------------------------------------------------


class SqlRequest(BaseModel):
    sql: str = Field(max_length=20_000)


@app.exception_handler(SqlProblem)
def show_sql_problem(request: Request, problem: SqlProblem):
    return JSONResponse({"detail": str(problem)}, status_code=400)


@app.exception_handler(ServerBusy)
def show_busy(request: Request, problem: ServerBusy):
    return JSONResponse(
        {"detail": "Many queries are running right now. Try again in a moment."}, status_code=503
    )


def _with_latest(function, dataset: dict, *args):
    """Run on the current data, also if it was changed a moment ago in another tab."""
    try:
        return function(dataset, *args)
    except FileNotFoundError:
        latest = load_dataset(dataset["id"], dataset["owner"])
        if latest is None:
            raise HTTPException(
                404, "This file is no longer available. Upload it again."
            ) from None
        return function(latest, *args)


def count_query(request: Request) -> None:
    limiter.use(
        f"sql:{visitor_address(request)}",
        config.QUERIES_PER_HOUR,
        3600,
        "You have reached the hourly limit for queries. Try again later.",
    )


@app.post("/api/datasets/{dataset_id}/sql")
def run_user_sql(dataset: Dataset, body: SqlRequest, request: Request):
    count_query(request)
    return _with_latest(run_sql, dataset, body.sql)


@app.post("/api/datasets/{dataset_id}/sql/download")
def download_user_sql(dataset: Dataset, body: SqlRequest, request: Request):
    """Send all rows of the result, not only the ones on the page."""
    count_query(request)
    folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)

    try:
        path = _with_latest(export_sql, dataset, body.sql, folder.name)
    except BaseException:
        folder.cleanup()
        raise

    return FileResponse(
        path,
        media_type="text/csv; charset=utf-8",
        filename="query result.csv",
        background=BackgroundTask(folder.cleanup),
    )


# ------------------------------------------------------------------
# Questions and ideas
# ------------------------------------------------------------------


class Turn(BaseModel):
    question: str = Field(max_length=1000)
    answer: str = Field(max_length=6000)
    sql: str | None = Field(default=None, max_length=4000)


class QuestionRequest(BaseModel):
    question: str = Field(min_length=3, max_length=1000)
    history: list[Turn] = Field(default_factory=list, max_length=5)


class IdeasRequest(BaseModel):
    goal: str = Field(default="", max_length=300)


@app.post("/api/datasets/{dataset_id}/ask")
async def ask_dataset(dataset: Dataset, body: QuestionRequest, request: Request):
    count_ai_request(request, "ask", config.QUESTIONS_PER_HOUR)
    history = [turn.model_dump() for turn in body.history]
    return await answer_question(dataset, body.question.strip(), history)


@app.post("/api/datasets/{dataset_id}/ideas")
async def get_ideas(dataset: Dataset, body: IdeasRequest, request: Request):
    count_ai_request(request, "ideas", config.IDEAS_PER_HOUR)
    ideas = {**await find_ideas(dataset, body.goal), "goal": body.goal.strip()}

    # Not kept if the file was changed or deleted while the AI was working
    await run_in_threadpool(save_ideas, dataset, ideas)

    return ideas


# ------------------------------------------------------------------
# The first version: questions about the PostgreSQL database through MCP.
# It stays as a benchmark and starts only when it is used.
# ------------------------------------------------------------------


class AnalyticsRequest(BaseModel):
    question: str = Field(
        min_length=3,
        max_length=1000,
        description="Natural-language analytics question",
    )


class AnalyticsResponse(BaseModel):
    question: str
    answer: str
    sql_queries: list[str]
    database_results: list[dict[str, Any]]
    retry_count: int


def get_message_text(content):
    if isinstance(content, str):
        return content

    if isinstance(content, list):
        return "\n".join(
            block.get("text", "")
            for block in content
            if isinstance(block, dict) and block.get("type") == "text"
        )

    return str(content)


def parse_tool_result(content):
    text = get_message_text(content)

    try:
        return json.loads(text)
    except (json.JSONDecodeError, TypeError):
        return {"raw_output": text}


async def get_analyst_graph():
    async with app.state.analyst_lock:
        if app.state.analyst_graph is None:
            from agent.graph import build_graph
            from agent.mcp_connect import mcp_client

            tools = await mcp_client.get_tools()
            app.state.analyst_graph = build_graph(tools)
            logger.info("AI Analyst initialized with %d MCP tools.", len(tools))

    return app.state.analyst_graph


@app.post("/api/analytics/ask", response_model=AnalyticsResponse)
async def ask_analytics(body: AnalyticsRequest, request: Request):
    if not config.POSTGRES_DEMO:
        raise HTTPException(404, "The PostgreSQL demo is turned off.")

    count_ai_request(request, "ask", config.QUESTIONS_PER_HOUR)

    try:
        graph = await get_analyst_graph()
        result = await graph.ainvoke(
            {"messages": [HumanMessage(content=body.question)], "sql_retry_count": 0},
            config={"recursion_limit": 15},
        )
    except Exception as error:
        logger.exception("Analytics request failed")
        raise HTTPException(500, "The analytics request could not be completed.") from error

    messages = result.get("messages", [])
    sql_queries = []
    database_results = []

    for message in messages:
        if isinstance(message, AIMessage):
            for tool_call in message.tool_calls:
                if tool_call.get("name") == "run_readonly_query":
                    sql = tool_call.get("args", {}).get("sql")
                    if sql:
                        sql_queries.append(sql)

        elif isinstance(message, ToolMessage) and message.name == "run_readonly_query":
            database_results.append(parse_tool_result(message.content))

    final_answer = next(
        (
            get_message_text(message.content)
            for message in reversed(messages)
            if isinstance(message, AIMessage) and not message.tool_calls
        ),
        "No answer was generated.",
    )

    return {
        "question": body.question,
        "answer": final_answer,
        "sql_queries": sql_queries,
        "database_results": database_results,
        "retry_count": result.get("sql_retry_count", 0),
    }


# ------------------------------------------------------------------
# The website. Run "npm run build" in frontend/ to create it.
# ------------------------------------------------------------------

if (config.FRONTEND_DIR / "assets").exists():
    app.mount("/assets", StaticFiles(directory=config.FRONTEND_DIR / "assets"), name="assets")


@app.get("/", include_in_schema=False)
def website():
    page = config.FRONTEND_DIR / "index.html"

    if not page.exists():
        return JSONResponse(
            {"message": "The API is running. Build the website with: npm run build"}
        )

    return FileResponse(page, headers={"Cache-Control": "no-cache"})


@app.get("/favicon.svg", include_in_schema=False)
def favicon():
    path = config.FRONTEND_DIR / "favicon.svg"
    if not path.exists():
        raise HTTPException(404)
    return FileResponse(path)
