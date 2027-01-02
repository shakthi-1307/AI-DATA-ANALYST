"""Stores uploaded files. Each file gets its own database and its own details file."""

import json
import logging
import time
import uuid
from pathlib import PureWindowsPath

import duckdb

from backend.config import (
    KEEP_FILES_HOURS,
    MAX_STORAGE_MB,
    TABLE_NAME,
    UPLOAD_DIR,
)
from backend.ingest import FileProblem, build_table, read_file
from backend.overview import build_overview
from backend.problems import find_problems
from backend.profile import profile_columns
from backend.query import data_key, open_dataset, run_query

logger = logging.getLogger(__name__)


class StorageFull(Exception):
    pass


def _paths(dataset_id: str):
    return UPLOAD_DIR / f"{dataset_id}.duckdb", UPLOAD_DIR / f"{dataset_id}.json"


def data_path(dataset: dict):
    return UPLOAD_DIR / f"{data_key(dataset)}.duckdb"


def ensure_space(size: int) -> None:
    used = sum(path.stat().st_size for path in UPLOAD_DIR.iterdir() if path.is_file())

    if used + size > MAX_STORAGE_MB * 1024 * 1024:
        raise StorageFull


COPIES_NOTE = "still counted."


def clean_notes(notes: list[str]) -> list[str]:
    """Drop the note about copies, which refresh() writes again if it is still true."""
    return [note for note in notes if not note.endswith(COPIES_NOTE)]


def refresh(dataset: dict, columns: list[dict]) -> None:
    """Work out everything that follows from the data: columns, overview, problems."""
    with open_dataset(data_key(dataset)) as conn:
        row_count, duplicates, profiles = profile_columns(conn, columns)
        problems = find_problems(conn, profiles, row_count)

    if duplicates:
        dataset["notes"] = [
            *dataset["notes"],
            f"{duplicates:,} rows are exact copies of another row and are {COPIES_NOTE}"
            if duplicates > 1
            else f"1 row is an exact copy of another row and is {COPIES_NOTE}",
        ]

    dataset["row_count"] = row_count
    dataset["columns"] = profiles
    dataset["problem_count"] = len(problems)
    dataset["overview"] = build_overview(dataset)


def create_dataset(
    filename: str, content: bytes, owner: str, sheet: str | None = None
) -> dict:
    """Read a file, store it as its own DuckDB database and build its overview."""
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    ensure_space(len(content))
    raw = read_file(filename, content, sheet)

    # A random ID means that two files called sales.csv never collide, and that
    # a name such as ../../.env can never become a path on the server
    dataset_id = uuid.uuid4().hex
    db_path, details_path = _paths(dataset_id)
    csv_path = UPLOAD_DIR / f"{dataset_id}.csv"

    try:
        with duckdb.connect(str(db_path)) as conn:
            columns, notes = build_table(conn, raw, csv_path)

        now = time.time()
        dataset = {
            "id": dataset_id,
            "owner": owner,
            "filename": PureWindowsPath(filename).name[-120:],
            "created_at": now,
            "expires_at": now + KEEP_FILES_HOURS * 3600,
            "notes": notes,
            "sheets": raw.sheets,
            "sheet": raw.sheet,
            "ideas": None,
            "version": "",
            "steps": [],
            "base_columns": columns,
        }
        refresh(dataset, columns)
        save_details(dataset)

    except FileProblem:
        _remove(dataset_id)
        raise
    except Exception:
        _remove(dataset_id)
        raise
    finally:
        csv_path.unlink(missing_ok=True)

    return dataset


def save_details(dataset: dict) -> None:
    _, details_path = _paths(dataset["id"])
    # Write to a second file first, so a crash cannot leave half a file behind
    temporary = details_path.with_name(f"{dataset['id']}.{uuid.uuid4().hex}.tmp")
    temporary.write_text(json.dumps(dataset, ensure_ascii=False), encoding="utf-8")
    temporary.replace(details_path)


def load_dataset(dataset_id: str, owner: str) -> dict | None:
    """Return a dataset, but only to the visitor who uploaded it."""
    db_path, details_path = _paths(dataset_id)

    try:
        dataset = json.loads(details_path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return None

    if dataset["owner"] != owner or dataset["expires_at"] < time.time():
        return None

    # Files from before the Prepare tab existed do not have these
    dataset.setdefault("version", "")
    dataset.setdefault("steps", [])
    dataset.setdefault("problem_count", 0)

    return dataset if db_path.exists() and data_path(dataset).exists() else None


def list_datasets(owner: str) -> list[dict]:
    if not UPLOAD_DIR.exists():
        return []

    found = [load_dataset(path.stem, owner) for path in UPLOAD_DIR.glob("*.json")]
    return sorted(
        (
            {key: item[key] for key in ("id", "filename", "row_count", "created_at")}
            for item in found
            if item
        ),
        key=lambda item: -item["created_at"],
    )


def read_rows(key: str, offset: int, limit: int) -> dict:
    return run_query(
        key, f"SELECT * FROM {TABLE_NAME} LIMIT {int(limit)} OFFSET {int(offset)}"
    )


def _remove(dataset_id: str) -> None:
    # The details go first: without them nobody can open the data
    remove_file(_paths(dataset_id)[1])

    for path in list(UPLOAD_DIR.glob(f"{dataset_id}*")):
        remove_file(path)


def remove_file(path) -> None:
    for item in (path, path.with_name(f"{path.name}.wal")):
        try:
            item.unlink(missing_ok=True)
        except OSError:
            # Windows cannot delete a file in use. The next cleanup removes it.
            logger.warning("Could not delete %s yet", item.name)


def delete_dataset(dataset_id: str) -> None:
    _remove(dataset_id)


def delete_old_files() -> int:
    """Delete everything older than KEEP_FILES_HOURS, and leftovers."""
    if not UPLOAD_DIR.exists():
        return 0

    removed = 0
    groups: dict[str, list] = {}

    # All files of one upload start with its ID
    for path in list(UPLOAD_DIR.iterdir()):
        if path.is_file() and path.name != ".gitkeep":
            groups.setdefault(path.name.split(".")[0], []).append(path)

    for dataset_id, paths in groups.items():
        upload, details = _paths(dataset_id)

        try:
            # Cleaning must not make a file live longer, so the upload decides
            started = (upload if upload in paths else paths[0]).stat().st_mtime
        except OSError:
            continue

        expired = started < time.time() - KEEP_FILES_HOURS * 3600

        for path in paths:
            try:
                unused = path.stat().st_mtime < time.time() - 3600 and (
                    not details.exists() or _is_leftover(path, upload, details)
                )
                if expired or unused:
                    path.unlink(missing_ok=True)
                    removed += 1
            except OSError:
                logger.warning("Could not delete %s yet", path.name)

    return removed


def _is_leftover(path, upload, details) -> bool:
    """True for cleaned data that was replaced, and for unfinished files."""
    if path in (upload, details):
        return False
    try:
        dataset = json.loads(details.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    return path != data_path(dataset)
