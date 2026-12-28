import os
import sys
from pathlib import Path

from dotenv import load_dotenv
from langchain_mcp_adapters.client import MultiServerMCPClient

load_dotenv()

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SERVER_PATH = PROJECT_ROOT / "scripts" / "db_mcp_server.py"

# The server runs as a separate program. It gets only the settings it needs,
# so it never sees the AI key.
DATABASE_SETTINGS = {
    name: os.environ[name]
    for name in ("DB_HOST", "DB_PORT", "DB_NAME", "ANALYST_DB_PASSWORD")
    if name in os.environ
}

mcp_client = MultiServerMCPClient(
    {
        "ecommerce_db": {
            "transport": "stdio",
            "command": sys.executable,
            "args": [str(SERVER_PATH)],
            "cwd": str(PROJECT_ROOT),
            "env": DATABASE_SETTINGS,
        }
    }
)
