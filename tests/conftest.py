import os

# Set before the app is imported: tests must never use the real key
os.environ["GROQ_API_KEY"] = "test-key"
os.environ["UPLOADS_PER_HOUR"] = "1000"
os.environ["QUESTIONS_PER_HOUR"] = "1000"
os.environ["IDEAS_PER_HOUR"] = "1000"
os.environ["CHANGES_PER_HOUR"] = "5000"
os.environ["QUERIES_PER_HOUR"] = "5000"

import pytest

SALES = (
    "Order Date,City,Product,Quantity,Unit Price\n"
    "2026-01-05,Chennai,Keyboard,2,1500\n"
    "2026-01-09,Mumbai,Mouse,5,600\n"
    "2026-02-02,Chennai,Monitor,1,12000\n"
    "2026-02-14,Delhi,Keyboard,3,1500\n"
    "2026-03-01,Mumbai,Monitor,2,12000\n"
).encode()


@pytest.fixture(autouse=True)
def upload_folder(tmp_path, monkeypatch):
    """Give every test its own empty folder for uploads."""
    from backend import datasets, query

    monkeypatch.setattr(datasets, "UPLOAD_DIR", tmp_path)
    monkeypatch.setattr(query, "UPLOAD_DIR", tmp_path)
    return tmp_path


@pytest.fixture
def sales():
    from backend.datasets import create_dataset

    return create_dataset("sales.csv", SALES, "me")
