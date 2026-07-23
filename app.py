"""AI SQL Generator - Streamlit entrypoint and page router."""

import streamlit as st

from chart_generator import CHART_TYPES, render_chart
from database import DBConfig, create_db_engine, get_schema_info, schema_to_text, test_connection
from query_executor import execute_query, is_safe_query
from sql_generator import generate_sql
from utils import dataframe_to_csv_bytes, get_env_defaults, init_session_state, require_connection

st.set_page_config(page_title="AI SQL Generator", page_icon="🧠", layout="wide")
init_session_state()


def render_connection_page():
    st.title("🔌 Database Connection")
    st.caption("Connect to your MySQL database to begin generating and running queries.")

    defaults = get_env_defaults()

    with st.form("connection_form"):
        col1, col2 = st.columns(2)
        with col1:
            host = st.text_input("Host", value=defaults["host"])
            user = st.text_input("User", value=defaults["user"])
            database = st.text_input("Database", value=defaults["database"])
        with col2:
            port = st.number_input("Port", value=defaults["port"], step=1, min_value=1, max_value=65535)
            password = st.text_input("Password", value=defaults["password"], type="password")

        col_a, col_b = st.columns(2)
        test_clicked = col_a.form_submit_button("Test Connection")
        connect_clicked = col_b.form_submit_button("Connect", type="primary")

    if test_clicked or connect_clicked:
        config = DBConfig(host=host, port=int(port), user=user, password=password, database=database)
        success, message = test_connection(config)

        if success:
            st.success(message)
        else:
            st.error(f"Connection failed: {message}")

        if connect_clicked and success:
            engine = create_db_engine(config)
            schema_info = get_schema_info(engine)
            st.session_state.db_engine = engine
            st.session_state.db_config = config
            st.session_state.db_connected = True
            st.session_state.schema_info = schema_info
            st.session_state.schema_text = schema_to_text(schema_info)

    if st.session_state.db_connected:
        st.divider()
        st.subheader(f"Schema — `{st.session_state.db_config.database}`")

        schema_info = st.session_state.schema_info
        if not schema_info:
            st.info("Connected, but no tables were found in this database.")
        else:
            for table_name, info in schema_info.items():
                pk = ", ".join(info["primary_key"]) or "none"
                with st.expander(f"📋 {table_name}  (PK: {pk})"):
                    for col in info["columns"]:
                        nullable = "NULL" if col["nullable"] else "NOT NULL"
                        st.text(f"  {col['name']:<20} {col['type']:<15} {nullable}")
                    if info["foreign_keys"]:
                        st.markdown("**Foreign Keys:**")
                        for fk in info["foreign_keys"]:
                            st.text(f"  {fk['column']} -> {fk['ref_table']}.{fk['ref_column']}")

        if st.button("Disconnect"):
            st.session_state.db_engine.dispose()
            st.session_state.db_engine = None
            st.session_state.db_connected = False
            st.session_state.db_config = None
            st.session_state.schema_info = None
            st.session_state.schema_text = ""
            st.rerun()


def render_generator_page():
    st.title("🤖 AI SQL Generator")
    if not require_connection():
        return

    question = st.text_area(
        "Ask a question about your data",
        value=st.session_state.nl_question,
        placeholder='e.g. "Show the top 10 customers by revenue" or "Calculate monthly revenue"',
        height=80,
    )

    if st.button("Generate SQL", type="primary"):
        st.session_state.nl_question = question
        try:
            with st.spinner("Asking local AI..."):
                result = generate_sql(question, st.session_state.schema_text)
            st.session_state.generated_sql = result["sql"]
            st.session_state.current_sql = result["sql"]
            st.session_state.sql_explanation = result["explanation"]
            st.session_state.optimization_suggestions = result["optimizations"]
            st.session_state.last_error = None
            st.session_state.query_result_df = None
        except Exception as e:  # noqa: BLE001 - surface any Claude/API error to the UI
            st.error(f"SQL generation failed: {e}")

    if not st.session_state.generated_sql:
        return

    st.divider()
    st.subheader("Generated SQL")
    edited_sql = st.text_area(
        "Edit and rerun if needed", value=st.session_state.current_sql, height=150, key="ai_sql_box"
    )
    st.session_state.current_sql = edited_sql

    if st.session_state.sql_explanation:
        st.markdown("**Explanation:**")
        for line in st.session_state.sql_explanation:
            st.markdown(f"- {line}")

    if st.session_state.optimization_suggestions:
        st.markdown("**Optimization suggestions:**")
        for line in st.session_state.optimization_suggestions:
            st.markdown(f"- {line}")

    st.session_state.unsafe_mode = st.checkbox(
        "⚠️ Unsafe Mode (allow INSERT/UPDATE/DELETE/DDL statements)",
        value=st.session_state.unsafe_mode,
        key="ai_unsafe_mode",
    )

    if st.button("Run Query", type="primary", key="ai_run_query"):
        safe, reason = is_safe_query(edited_sql, unsafe_mode=st.session_state.unsafe_mode)

        if not safe:
            st.session_state.query_result_df = None
            st.session_state.last_error = {"errno": None, "message": reason, "sql": edited_sql}
        else:
            with st.spinner("Running query..."):
                df, error = execute_query(st.session_state.db_engine, edited_sql)
            st.session_state.query_result_df = df
            st.session_state.last_error = error

        if st.session_state.last_error:
            st.error(f"Query failed: {st.session_state.last_error['message']}")
        else:
            st.success(
                f"{len(st.session_state.query_result_df)} row(s) returned — "
                "see the Query Results and Visualizations pages."
            )


def render_results_page():
    st.title("📊 Query Results")
    if not require_connection():
        return

    st.caption(
        "Type or paste SQL directly for now — the AI SQL Generator page (Phase 4) will "
        "fill this box automatically from a plain-English question."
    )

    sql_input = st.text_area(
        "SQL query", value=st.session_state.current_sql, height=150, key="sql_input_box"
    )

    st.session_state.unsafe_mode = st.checkbox(
        "⚠️ Unsafe Mode (allow INSERT/UPDATE/DELETE/DDL statements)",
        value=st.session_state.unsafe_mode,
    )

    if st.button("Run Query", type="primary"):
        st.session_state.current_sql = sql_input
        safe, reason = is_safe_query(sql_input, unsafe_mode=st.session_state.unsafe_mode)

        if not safe:
            st.session_state.query_result_df = None
            st.session_state.last_error = {"errno": None, "message": reason, "sql": sql_input}
        else:
            with st.spinner("Running query..."):
                df, error = execute_query(st.session_state.db_engine, sql_input)
            st.session_state.query_result_df = df
            st.session_state.last_error = error

    error = st.session_state.last_error
    df = st.session_state.query_result_df

    if error:
        st.error(f"Query failed: {error['message']}" + (f"  (errno {error['errno']})" if error.get("errno") else ""))
    elif df is not None:
        st.success(f"{len(df)} row(s) returned.")
        st.dataframe(df, use_container_width=True)
        st.download_button(
            "Export to CSV",
            data=dataframe_to_csv_bytes(df),
            file_name="query_results.csv",
            mime="text/csv",
        )
    else:
        st.info("Run a query to see results here.")


def render_visualizations_page():
    st.title("📈 Visualizations")
    if not require_connection():
        return

    df = st.session_state.query_result_df
    if df is None or df.empty:
        st.info("Run a query on the **Query Results** page first, then come back here to visualize it.")
        return

    st.session_state.chart_override = st.selectbox(
        "Chart type", CHART_TYPES, index=CHART_TYPES.index(st.session_state.chart_override)
    )
    render_chart(df, override=st.session_state.chart_override)


def render_history_page():
    st.title("🕘 Query History")
    if not require_connection():
        return
    st.info("Coming in Phase 5: past questions and queries, with rerun support.")


pages = [
    st.Page(render_connection_page, title="Database Connection", icon="🔌", default=True),
    st.Page(render_generator_page, title="AI SQL Generator", icon="🤖"),
    st.Page(render_results_page, title="Query Results", icon="📊"),
    st.Page(render_visualizations_page, title="Visualizations", icon="📈"),
    st.Page(render_history_page, title="Query History", icon="🕘"),
]

nav = st.navigation(pages)
nav.run()
