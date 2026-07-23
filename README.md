# 🧠 AI SQL Generator

Ask a question in plain English, get back a working MySQL query, its results, and a chart — no SQL required.

## Screenshots

| Connect | Generate SQL | Results |
|---|---|---|
| ![Database connection](screenshots/1-connection.png) | ![AI SQL generation](screenshots/2-generator.png) | ![Query results](screenshots/3-results.png) |

## How it works

1. **Connect** — enter your MySQL credentials; the app introspects the database (tables, columns, keys, relationships).
2. **Ask** — type a question like *"top 10 customers by revenue"*. That question, plus the schema, is sent to a local LLM (via [Ollama](https://ollama.com), free — no API key), which returns SQL, a clause-by-clause explanation, and optimization tips.
3. **Guard** — before anything runs, the query is parsed and checked: single statement only, read-only by default (write/DDL statements are blocked unless you explicitly enable "Unsafe Mode").
4. **Run & explore** — the query executes against your database; results show as a table (exportable to CSV) and an auto-picked chart.

## Architecture

- `app.py` — Streamlit UI and page routing (Connection, Generator, Results, Visualizations, History).
- `database.py` — builds the DB connection and introspects schema via SQLAlchemy.
- `sql_generator.py` — talks to the local Ollama model to turn a question + schema into SQL.
- `query_executor.py` — validates queries are safe, then executes them.
- `chart_generator.py` — picks and renders a chart from the result set.
- `utils.py` — shared session state, `.env` config, CSV export helpers.

## Setup

```bash
python -m venv .venv
source .venv/Scripts/activate   # Windows Git Bash
pip install -r requirements.txt
cp .env.example .env             # fill in your MySQL credentials
ollama pull llama3.2:1b          # or any model you prefer
streamlit run app.py
```
