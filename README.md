# Analyst AI

**Ask your spreadsheet. Check every answer.**

Upload a CSV or Excel file to get an automatic overview, answers to questions in plain language, and business ideas to try. Every number comes with the SQL query that produced it.

## What it does

- **Reads messy files.** It handles title rows, total rows, `₹1,20,500`, `5%`, day-first dates, several encodings and Excel workbooks with many sheets. It lists what it changed.
- **Builds an overview without AI.** Headline figures, trends, rankings and a distribution come from rules and SQL.
- **Answers questions.** An agent writes one query, runs it, corrects it if it fails, and explains the result. Follow-up questions work.
- **Suggests ideas with evidence.** Each idea is linked to a query result.
- **Leaves out luck.** A high rate in a small group is tested statistically before it can become an idea.
- **Calculates comparisons in code.** Who leads, by how much, and how a value changed are worked out by code and given to the AI, because AI models often misread tables.
- **Checks the AI's numbers.** Plain code compares every figure in an answer with the query result. Answers with an unknown figure get a warning, and ideas with one are left out.

## Start on Windows

You need [Python 3.11 or newer](https://www.python.org/downloads/) and [Node.js 20.19 or newer](https://nodejs.org/).

1. Copy `.env.example` to `.env` and add your [Groq API key](https://console.groq.com/keys).
2. Double-click `start.bat`. The first start takes a few minutes.
3. The app opens at <http://127.0.0.1:8000>.

## Start on macOS or Linux

```bash
cp .env.example .env        # then add your GROQ_API_KEY
python3 -m venv venv
venv/bin/pip install -r requirements.txt
(cd frontend && npm install && npm run build)
venv/bin/python -m uvicorn backend.main:app --port 8000
```

To work on the frontend, keep the server running and start `npm run dev` in `frontend/`. Open <http://localhost:5173>.

## How it works

```mermaid
flowchart TD
    U["React app"] --> API["FastAPI backend"]
    API --> IN["Read and clean the file"]
    IN --> DB["DuckDB: one database per file"]
    API --> OV["Overview: rules and SQL"]
    OV --> DB
    API --> AG["LangGraph agent"]
    AG <--> LLM["Groq LLM"]
    AG --> CHECK["SQL safety check"]
    CHECK --> DB
    API --> ID["Ideas"]
    ID <--> LLM
    ID --> CHECK
    AG --> NUM["Number check"]
    ID --> NUM
```

| Part | File |
| --- | --- |
| API, sessions and website | `backend/main.py` |
| File reading and type detection | `backend/ingest.py` |
| Storage and deletion | `backend/datasets.py` |
| Meaning of each column | `backend/profile.py` |
| Automatic overview | `backend/overview.py` |
| Safe query execution | `backend/query.py`, `agent/sql_guard.py` |
| Question agent | `backend/dataset_agent.py`, `agent/graph.py` |
| Business ideas | `backend/ideas.py` |
| Comparisons for the AI | `backend/facts.py` |
| Number check | `backend/number_check.py` |
| Chart choice | `backend/charts.py` |
| Settings | `backend/config.py` |

## Security and privacy

- The AI only writes SQL. It never chooses which file is opened.
- Only one `SELECT` on the uploaded table is allowed. DuckDB also runs read-only, with access to other files turned off, a 10 second limit and a 500 row limit.
- A random cookie links a file to the browser that uploaded it. There are no accounts, so clearing cookies means losing access.
- Files are deleted after 24 hours, or at once with **Delete file**.
- Groq receives column names, common values, value ranges and up to 40 rows of each query result. Common values are left out for columns whose name suggests personal data, such as email or phone. Query results can still contain them.

## Tests and accuracy

```bash
venv/Scripts/python -m pytest tests                       # no AI key needed
venv/Scripts/python -m evaluations.upload_runner          # uses your Groq key
```

The second command asks 12 questions about three different files (sales, HR and marketing). It compares the agent's results with reference queries and saves a report in `evaluations/reports/`.

On macOS and Linux, use `venv/bin/python`.

## Put it online

The `Dockerfile` builds the website and the server into one image:

```bash
docker build -t analyst-ai .
docker run -p 8000:8000 --env-file .env analyst-ai
```

Any host that runs a Docker image works. Before you share the link:

- Set `GROQ_API_KEY` in the host's secret settings, and set `COOKIE_SECURE=true` because the site uses https.
- Run one instance only. Files and usage limits live on that instance.
- Check the limits in `.env.example`. `AI_REQUESTS_PER_DAY` protects your Groq account.

## The PostgreSQL and MCP benchmark

The first version of this project asks a PostgreSQL database through an MCP server. It is still available at `POST /api/analytics/ask` when `DB_HOST` is set.

```bash
psql -U postgres -c "CREATE DATABASE ecommerce_analytics"
psql -U postgres -d ecommerce_analytics -f scripts/schema.sql
venv/Scripts/python scripts/generate_data.py
venv/Scripts/python -m evaluations.runner
```

Set `POSTGRES_DEMO=false` to turn it off on a public site.

## Known limits

- One table per question. Questions across several files are not supported.
- Old `.xls` files must be saved as `.xlsx` first.
- The number check proves that a figure is in the query result. It cannot prove that the query or the wording is right, so **Show working** is always there.
