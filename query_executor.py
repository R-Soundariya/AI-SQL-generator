"""Safe SQL execution against MySQL: read-only guard, execution, structured errors."""

import pandas as pd
import sqlparse
from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError

UNSAFE_KEYWORDS = {
    "INSERT", "UPDATE", "DELETE", "DROP", "ALTER",
    "TRUNCATE", "CREATE", "REPLACE", "GRANT", "REVOKE",
}
ALLOWED_LEADING_KEYWORDS = {"SELECT", "WITH", "SHOW", "DESCRIBE", "DESC", "EXPLAIN"}


def is_safe_query(sql: str, unsafe_mode: bool = False) -> tuple[bool, str]:
    """Reject multi-statement input and any non-read-only leading keyword.

    Checked both right after generation and again immediately before execution,
    so a user-edited query can't bypass the guard. `unsafe_mode` is an explicit
    opt-in the UI surfaces only after a query is blocked.
    """
    statements = [s for s in sqlparse.split(sql) if s.strip()]
    if not statements:
        return False, "No SQL statement found."
    if len(statements) > 1:
        return False, "Only a single SQL statement is allowed at a time."

    parsed = sqlparse.parse(statements[0])[0]
    first_word = None
    for token in parsed.tokens:
        if token.is_whitespace or token.ttype in sqlparse.tokens.Comment:
            continue
        first_word = token.value.strip().split()[0].upper() if token.value.strip() else None
        break

    if not first_word:
        return False, "Could not parse the SQL statement."

    if first_word in UNSAFE_KEYWORDS and not unsafe_mode:
        return False, (
            f"'{first_word}' statements are blocked in read-only mode. "
            "Enable Unsafe Mode below if you intend to run this."
        )

    if first_word not in UNSAFE_KEYWORDS and first_word not in ALLOWED_LEADING_KEYWORDS:
        return False, f"Only SELECT-style queries are allowed (got '{first_word}')."

    return True, ""


def execute_query(engine: Engine, sql: str) -> tuple[pd.DataFrame | None, dict | None]:
    """Run `sql` and return (dataframe, None) on success or (None, error_dict) on failure."""
    try:
        with engine.connect() as conn:
            result = conn.execute(text(sql))
            rows = result.fetchall()
            columns = list(result.keys())
        return pd.DataFrame(rows, columns=columns), None
    except SQLAlchemyError as e:
        return None, _parse_mysql_error(e, sql)


def _parse_mysql_error(e: SQLAlchemyError, sql: str) -> dict:
    """Extract a stable MySQL errno + message, since message text drifts across versions."""
    orig = getattr(e, "orig", None)
    errno, message = None, str(orig) if orig is not None else str(e)

    args = getattr(orig, "args", None)
    if args and len(args) >= 2:
        try:
            errno = int(args[0])
            message = str(args[1])
        except (ValueError, TypeError):
            pass

    return {"errno": errno, "message": message, "sql": sql}
