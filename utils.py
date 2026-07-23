"""Shared helpers: session-state init, .env loading, CSV export, query history."""

import os
from datetime import datetime

import pandas as pd
import streamlit as st
from dotenv import load_dotenv

load_dotenv()


def get_env_defaults() -> dict:
    """Read MySQL/Anthropic defaults from .env to pre-fill the connection form."""
    return {
        "host": os.getenv("MYSQL_HOST", "localhost"),
        "port": int(os.getenv("MYSQL_PORT", "3306")),
        "user": os.getenv("MYSQL_USER", "root"),
        "password": os.getenv("MYSQL_PASSWORD", ""),
        "database": os.getenv("MYSQL_DATABASE", ""),
    }


def get_ollama_config() -> dict:
    return {
        "host": os.getenv("OLLAMA_HOST", "http://localhost:11434"),
        "model": os.getenv("OLLAMA_MODEL", "llama3.2:1b"),
    }


def init_session_state() -> None:
    """Initialize every session_state key the app relies on, once per session."""
    defaults = {
        "db_engine": None,
        "db_connected": False,
        "db_config": None,
        "schema_info": None,
        "schema_text": "",
        "nl_question": "",
        "generated_sql": "",
        "current_sql": "",
        "sql_explanation": [],
        "optimization_suggestions": [],
        "last_error": None,
        "error_explanation": "",
        "query_result_df": None,
        "query_history": [],
        "chart_override": "Auto",
        "unsafe_mode": False,
    }
    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value


def require_connection() -> bool:
    """Returns True if a DB is connected; otherwise renders a guard message."""
    if not st.session_state.get("db_connected"):
        st.warning("Please connect to a database first on the **Database Connection** page.")
        return False
    return True


def dataframe_to_csv_bytes(df: pd.DataFrame) -> bytes:
    return df.to_csv(index=False).encode("utf-8")


def add_history_entry(question: str, sql: str, success: bool, row_count: int = 0) -> None:
    st.session_state.query_history.insert(
        0,
        {
            "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "question": question,
            "sql": sql,
            "success": success,
            "row_count": row_count,
        },
    )
