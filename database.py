"""MySQL connection management and schema introspection via SQLAlchemy."""

from dataclasses import dataclass

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError


@dataclass
class DBConfig:
    host: str
    port: int
    user: str
    password: str
    database: str

    def to_url(self) -> str:
        # pymysql dialect; user/password are percent-escaped (safe='' so SQLAlchemy's
        # unquote() on connection strings round-trips correctly, unlike quote_plus).
        from urllib.parse import quote

        return (
            f"mysql+pymysql://{quote(self.user, safe='')}:{quote(self.password, safe='')}"
            f"@{self.host}:{self.port}/{self.database}"
        )


def create_db_engine(config: DBConfig) -> Engine:
    return create_engine(config.to_url(), pool_pre_ping=True)


def test_connection(config: DBConfig) -> tuple[bool, str]:
    """Attempt a lightweight connection + SELECT 1. Returns (success, message)."""
    try:
        engine = create_db_engine(config)
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        engine.dispose()
        return True, f"Connected to '{config.database}' at {config.host}:{config.port} successfully."
    except SQLAlchemyError as e:
        return False, _clean_error_message(e)
    except Exception as e:  # noqa: BLE001 - surface anything unexpected to the UI
        return False, str(e)


def _clean_error_message(e: SQLAlchemyError) -> str:
    """Extract the underlying driver message rather than SQLAlchemy's verbose wrapper."""
    orig = getattr(e, "orig", None)
    if orig is not None:
        return str(orig)
    return str(e)


def get_schema_info(engine: Engine) -> dict:
    """Introspect all tables/columns/PKs/FKs into a structured dict.

    Shape:
    {
        "customers": {
            "columns": [{"name": "customer_id", "type": "INTEGER", "nullable": False}, ...],
            "primary_key": ["customer_id"],
            "foreign_keys": [{"column": "customer_id", "ref_table": "orders", "ref_column": "customer_id"}],
        },
        ...
    }
    """
    inspector = inspect(engine)
    schema: dict = {}

    for table_name in inspector.get_table_names():
        columns = [
            {
                "name": col["name"],
                "type": str(col["type"]),
                "nullable": col["nullable"],
            }
            for col in inspector.get_columns(table_name)
        ]

        pk_constraint = inspector.get_pk_constraint(table_name)
        primary_key = pk_constraint.get("constrained_columns", []) or []

        foreign_keys = []
        for fk in inspector.get_foreign_keys(table_name):
            ref_table = fk.get("referred_table")
            constrained = fk.get("constrained_columns", [])
            referred = fk.get("referred_columns", [])
            for local_col, ref_col in zip(constrained, referred):
                foreign_keys.append(
                    {"column": local_col, "ref_table": ref_table, "ref_column": ref_col}
                )

        schema[table_name] = {
            "columns": columns,
            "primary_key": primary_key,
            "foreign_keys": foreign_keys,
        }

    return schema


def schema_to_text(schema: dict) -> str:
    """Serialize the structured schema dict into a compact text block for LLM prompts.

    One line per table (name, PK, columns w/ inline FK annotations), plus a trailing
    RELATIONSHIPS line summarizing all foreign keys. Kept deliberately compact to
    minimize prompt tokens while still giving the model everything it needs to join
    tables correctly.
    """
    if not schema:
        return "(no tables found)"

    lines = []
    relationships = []

    for table_name, info in schema.items():
        pk = info["primary_key"]
        pk_str = ",".join(pk) if pk else "none"

        fk_by_column = {fk["column"]: fk for fk in info["foreign_keys"]}

        col_parts = []
        for col in info["columns"]:
            part = f"{col['name']} {col['type']}"
            fk = fk_by_column.get(col["name"])
            if fk:
                part += f" FK->{fk['ref_table']}.{fk['ref_column']}"
                relationships.append(
                    f"{table_name}.{col['name']} -> {fk['ref_table']}.{fk['ref_column']}"
                )
            col_parts.append(part)

        lines.append(f"TABLE {table_name} (PK: {pk_str}): " + ", ".join(col_parts))

    if relationships:
        lines.append("RELATIONSHIPS: " + "; ".join(relationships))

    return "\n".join(lines)
