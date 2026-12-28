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
from backend.profile import profile_columns
from backend.query import run_query

logger = logging.getLogger(__name__)


class StorageFull(Exception):
    pass


def _paths(dataset_id: str):
    return UPLOAD_DIR / f"{dataset_id}.duckdb", UPLOAD_DIR / f"{dataset_id}.json"


def create_dataset(
    filename: str, content: bytes, owner: str, sheet: str | None = None
) -> dict:
    """Read a file, store it as its own DuckDB database and build its overview."""
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    used = sum(path.stat().st_size for path in UPLOAD_DIR.iterdir() if path.is_file())

    if used + len(content) > MAX_STORAGE_MB * 1024 * 1024:
        raise StorageFull

    raw = read_file(filename, content, sheet)

    # A random ID means that two files called sales.csv never collide, and that
    # a name such as ../../.env can never become a path on the server
    dataset_id = uuid.uuid4().hex
    db_path, details_path = _paths(dataset_id)
    csv_path = UPLOAD_DIR / f"{dataset_id}.csv"

    try:
        with duckdb.connect(str(db_path)) as conn:
            columns, notes = build_table(conn, raw, csv_path)
            row_count, duplicates, profiles = profile_columns(conn, columns)

        if duplicates:
            notes.append(
                f"{duplicates:,} rows are exact copies of another row and are still counted."
                if duplicates > 1
                else "1 row is an exact copy of another row and is still counted."
            )

        now = time.time()
        dataset = {
            "id": dataset_id,
            "owner": owner,
            "filename": PureWindowsPath(filename).name[-120:],
            "created_at": now,
            "expires_at": now + KEEP_FILES_HOURS * 3600,
            "row_count": row_count,
            "columns": profiles,
            "notes": notes,
            "sheets": raw.sheets,
            "sheet": raw.sheet,
            "ideas": None,
        }
        dataset["overview"] = build_overview(dataset)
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

    return dataset if db_path.exists() else None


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


def read_rows(dataset_id: str, offset: int, limit: int) -> dict:
    return run_query(
        dataset_id, f"SELECT * FROM {TABLE_NAME} LIMIT {int(limit)} OFFSET {int(offset)}"
    )


def _remove(dataset_id: str) -> None:
    # The details go first: without them nobody can open the data
    for path in reversed(_paths(dataset_id)):
        try:
            path.unlink(missing_ok=True)
        except OSError:
            # Windows cannot delete a file in use. The next cleanup removes it.
            logger.warning("Could not delete %s yet", path.name)


def delete_dataset(dataset_id: str) -> None:
    _remove(dataset_id)


def delete_old_files() -> int:
    """Delete everything older than KEEP_FILES_HOURS, and leftovers."""
    if not UPLOAD_DIR.exists():
        return 0

    limit = time.time() - KEEP_FILES_HOURS * 3600
    removed = 0

    for path in list(UPLOAD_DIR.iterdir()):
        try:
            abandoned = path.suffix == ".duckdb" and not path.with_suffix(".json").exists()
            age_limit = time.time() - 3600 if abandoned else limit
            if path.is_file() and path.name != ".gitkeep" and path.stat().st_mtime < age_limit:
                path.unlink()
                removed += 1
        except OSError:
            logger.warning("Could not delete %s yet", path.name)

    return removed
