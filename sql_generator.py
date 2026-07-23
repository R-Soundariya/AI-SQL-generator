"""Local LLM integration (via Ollama): schema-aware SQL generation, explanations, and error diagnosis."""

import json

from ollama import Client

from utils import get_ollama_config

_client: Client | None = None


def get_client() -> Client:
    global _client
    if _client is None:
        config = get_ollama_config()
        _client = Client(host=config["host"])
    return _client


SQL_OUTPUT_SCHEMA = {
    "type": "object",
    "properties": {
        "sql": {"type": "string", "description": "The generated MySQL query."},
        "explanation": {
            "type": "array",
            "items": {"type": "string"},
            "description": "One entry per SQL clause present (SELECT, FROM, JOIN, WHERE, "
            "GROUP BY, ORDER BY, LIMIT, ...), explained in plain English.",
        },
        "optimizations": {
            "type": "array",
            "items": {"type": "string"},
            "description": "Concrete optimization suggestions (e.g. missing indexes, "
            "redundant subqueries). Empty list if there are none worth mentioning.",
        },
    },
    "required": ["sql", "explanation", "optimizations"],
    "additionalProperties": False,
}

SQL_SYSTEM_PROMPT = """You are an expert MySQL analyst assisting a data analyst.

Generate a single, optimized, READ-ONLY MySQL query (SELECT, or WITH ... SELECT) that \
answers the user's plain-English question, using only the tables and columns in the \
schema below. Never generate INSERT, UPDATE, DELETE, DROP, ALTER, TRUNCATE, CREATE, or \
any other write/DDL statement. Prefer explicit JOINs over correlated subqueries where \
reasonable, use appropriate aggregation and GROUP BY, and use LIMIT for "top N" style \
questions.

Database schema:
{schema_text}

Break the explanation down clause-by-clause, one entry per clause actually present in \
the query. Only include optimization suggestions that are concrete and specific to this \
query; return an empty list if there is nothing meaningful to suggest.

Respond with a single JSON object matching this schema:
{schema_json}"""


def generate_sql(question: str, schema_text: str, model: str | None = None) -> dict:
    """Generate SQL + explanation + optimizations for a natural-language question."""
    config = get_ollama_config()
    model = model or config["model"]
    client = get_client()

    response = client.chat(
        model=model,
        messages=[
            {
                "role": "system",
                "content": SQL_SYSTEM_PROMPT.format(
                    schema_text=schema_text, schema_json=json.dumps(SQL_OUTPUT_SCHEMA)
                ),
            },
            {"role": "user", "content": question},
        ],
        format=SQL_OUTPUT_SCHEMA,
    )

    return json.loads(response.message.content)


# Keyed by MySQL errno (stable across versions, unlike error message text).
ERROR_HEURISTICS = {
    1146: "The query references a table that doesn't exist in this database. Check the table name for typos.",
    1054: "The query references a column that doesn't exist. Check the column name and which table it belongs to.",
    1064: "There's a SQL syntax error near the reported position — check for missing commas, quotes, or keywords.",
    1052: "A column name is ambiguous because it exists in more than one joined table — qualify it with the table name or alias.",
    1044: "Access denied for this user to the specified database.",
    1045: "Access denied — the username or password is incorrect.",
}

ERROR_OUTPUT_SCHEMA = {
    "type": "object",
    "properties": {
        "explanation": {"type": "string", "description": "Plain-English explanation of the error."},
        "suggested_fix": {
            "type": "string",
            "description": "A corrected SQL query, or an empty string if none can be confidently suggested.",
        },
    },
    "required": ["explanation", "suggested_fix"],
    "additionalProperties": False,
}


def explain_error(sql: str, error: dict, schema_text: str, model: str | None = None) -> dict:
    """Explain a failed query. Checks the local errno heuristic dict first (instant, free);
    falls back to a local LLM call for anything not covered there."""
    errno = error.get("errno")
    if errno in ERROR_HEURISTICS:
        return {"explanation": ERROR_HEURISTICS[errno], "suggested_fix": ""}

    config = get_ollama_config()
    model = model or config["model"]
    client = get_client()

    user_message = (
        f"This MySQL query failed:\n{sql}\n\n"
        f"Error (code {errno}): {error.get('message')}\n\n"
        "Explain what went wrong in plain English, and suggest a corrected query if you "
        "can do so confidently (otherwise leave suggested_fix empty). Respond with a single "
        f"JSON object matching this schema:\n{json.dumps(ERROR_OUTPUT_SCHEMA)}"
    )

    response = client.chat(
        model=model,
        messages=[
            {
                "role": "system",
                "content": f"You are a MySQL expert helping a data analyst debug a failed query.\n\nDatabase schema:\n{schema_text}",
            },
            {"role": "user", "content": user_message},
        ],
        format=ERROR_OUTPUT_SCHEMA,
    )

    return json.loads(response.message.content)
