# Analyst AI

**Ask your spreadsheet. Check every answer.**

Upload a CSV or Excel file to get an automatic overview, answers to questions in plain language, and business ideas to try. Every number comes with the SQL query that produced it.

![Demo: open a sample file, look at the overview, ask a question, show the working, and find an idea](docs/images/demo.gif)

<sub>The demo uses the store sales sample. The answer and the idea are real replies from the Groq model, with the waiting time shortened.</sub>

## Screenshots

**The home page**

![Home page with a colorful sheet, three sample files and a file button](docs/images/home.png)

**The overview of a file, with your own SQL beside it**

![Key figures and a monthly trend on the left, and an SQL editor with its result on the right](docs/images/overview.png)

**Cleaning, with a preview of every change**

![Prepare tab with two spellings of a city, the change to make and a preview of the result](docs/images/prepare.png)

**An answer with its working: the table and the query behind it**

![Answer to a question, with a chart, a number check, the result table and the SQL query](docs/images/answer.png)

**An idea that starts from a figure in the file**

![Idea about fashion returns, with the finding, a suggestion and the evidence chart](docs/images/ideas.png)

## What it does

- **Reads messy files.** It handles title rows, total rows, `₹1,20,500`, `5%`, day-first dates, several encodings and Excel workbooks with many sheets. It lists what it changed.
- **Helps you clean the data.** The **Prepare** tab finds copied rows, different spellings, missing values and unusual numbers. You see the effect of each change before you make it, and you can undo it later. The uploaded data itself is never changed.
- **Adds calculated columns.** Create sales from quantity and price, the month of a date, price groups, or your own formula. New columns work in the overview, questions and ideas.
- **Runs your own SQL.** The **Overview** has an SQL editor beside it, with your columns, their types and suggestions. Results come as a table, a chart and a CSV download of every row. Queries can only read the data.
- **Builds an overview without AI.** Headline figures, trends, rankings and a distribution come from rules and SQL.
- **Answers questions.** An agent writes one query, runs it, corrects it if it fails, and explains the result. Follow-up questions work.
- **Suggests ideas with evidence.** Each idea is linked to a query result.
- **Leaves out luck.** A high rate in a small group is tested statistically before it can become an idea.
- **Calculates comparisons in code.** Who leads, by how much, and how a value changed are worked out by code and given to the AI, because AI models often misread tables.
- **Checks the AI's numbers.** Plain code compares every figure in an answer with the query result. It also catches claims such as "Bangalore peaked in September" when the data says October. The AI gets one chance to correct itself. If a problem stays, the answer shows a warning, and an idea is left out.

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
    API --> PR["Prepare: replay your changes on the original"]
    PR --> DB
    API --> OV["Overview: rules and SQL"]
    OV --> DB
    API --> AG["LangGraph agent"]
    AG <--> LLM["Groq LLM"]
    AG --> CHECK["SQL safety check"]
    CHECK --> DB
    API --> SQL["SQL editor: a separate process for each query"]
    SQL --> CHECK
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
| Cleaning steps, preview and undo | `backend/prepare.py` |
| Finding problems in the data | `backend/problems.py` |
| Safe formulas for new columns | `backend/formula.py` |
| Meaning of each column | `backend/profile.py` |
| Automatic overview | `backend/overview.py` |
| Safe query execution | `backend/query.py`, `agent/sql_guard.py` |
| SQL editor | `backend/console.py`, `backend/sql_worker.py` |
| Question agent | `backend/dataset_agent.py`, `agent/graph.py` |
| Business ideas | `backend/ideas.py` |
| Wrong-claim check | `backend/claim_check.py` |
| Comparisons for the AI | `backend/facts.py` |
| Number check | `backend/number_check.py` |
| Chart choice | `backend/charts.py` |
| Settings | `backend/config.py` |

## Security and privacy

- The AI only writes SQL. It never chooses which file is opened.
- Only one `SELECT` on the uploaded table is allowed. DuckDB also runs read-only, with access to other files turned off, a 10 second limit and a 500 row limit.
- SQL that a user writes runs in a process of its own, without the AI key. It is stopped after 10 seconds, or 30 for a download. On Linux it can use at most 1.5 GB of memory. Windows has no such memory limit, so host a public site on Linux, for example with the `Dockerfile`.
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

- Cleaning uses rules, not AI, so it cannot know that two different names mean the same thing. Use **Merge or rename values** for those.
- A new column is calculated row by row. Totals and averages belong in a question.
- One table per question. Questions across several files are not supported.
- Old `.xls` files must be saved as `.xlsx` first.
- The checks cover figures and simple claims about the highest and lowest values. They cannot prove that the query or every sentence is right, so **Show working** is always there.
