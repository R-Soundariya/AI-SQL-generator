"""Plotly chart auto-selection: picks bar/line/pie/metric/table from a DataFrame's shape."""

import pandas as pd
import plotly.express as px
import streamlit as st

CHART_TYPES = ["Auto", "Bar", "Line", "Pie", "Table"]
PIE_CARDINALITY_THRESHOLD = 7
BAR_TOP_N = 20
DATE_NAME_HINTS = ("date", "month", "year", "day", "_at")


def _find_datetime_column(df: pd.DataFrame) -> str | None:
    for col in df.columns:
        if pd.api.types.is_datetime64_any_dtype(df[col]):
            return col
    for col in df.columns:
        if any(hint in col.lower() for hint in DATE_NAME_HINTS):
            try:
                pd.to_datetime(df[col], errors="raise")
                return col
            except (ValueError, TypeError):
                continue
    return None


def _numeric_columns(df: pd.DataFrame) -> list[str]:
    return list(df.select_dtypes(include="number").columns)


def _categorical_columns(df: pd.DataFrame, exclude: list[str]) -> list[str]:
    # Covers legacy object dtype, pandas 2.x/3.x StringDtype (incl. future.infer_string),
    # and explicit Categorical columns.
    return [
        col for col in df.columns
        if col not in exclude
        and (
            pd.api.types.is_object_dtype(df[col])
            or pd.api.types.is_string_dtype(df[col])
            or isinstance(df[col].dtype, pd.CategoricalDtype)
        )
    ]


def auto_select_chart(df: pd.DataFrame) -> tuple[str, "px.Figure | None"]:
    """Pick a chart type for `df` based on its column shape. Returns (chart_type, fig)."""
    if df is None or df.empty:
        return "table", None
    if df.shape == (1, 1):
        return "metric", None

    date_col = _find_datetime_column(df)
    numeric_cols = _numeric_columns(df)
    categorical_cols = _categorical_columns(df, exclude=[date_col] if date_col else [])

    if date_col and numeric_cols:
        plot_df = df.copy()
        plot_df[date_col] = pd.to_datetime(plot_df[date_col])
        plot_df = plot_df.sort_values(date_col)
        return "line", px.line(plot_df, x=date_col, y=numeric_cols, markers=True)

    if categorical_cols and numeric_cols:
        cat_col, num_col = categorical_cols[0], numeric_cols[0]
        if df[cat_col].nunique() <= PIE_CARDINALITY_THRESHOLD:
            return "pie", px.pie(df, names=cat_col, values=num_col)
        plot_df = df.sort_values(num_col, ascending=False).head(BAR_TOP_N)
        return "bar", px.bar(plot_df, x=cat_col, y=num_col)

    if numeric_cols and not categorical_cols and not date_col:
        plot_df = df.reset_index()
        return "bar", px.bar(plot_df, x="index", y=numeric_cols[0])

    return "table", None


def _forced_chart(df: pd.DataFrame, chart_type: str) -> tuple[str, "px.Figure | None"]:
    """Build a specific chart type regardless of the auto heuristic (manual override)."""
    date_col = _find_datetime_column(df)
    numeric_cols = _numeric_columns(df)
    categorical_cols = _categorical_columns(df, exclude=[date_col] if date_col else [])

    y_col = numeric_cols[0] if numeric_cols else None
    x_col = date_col or (categorical_cols[0] if categorical_cols else df.columns[0])

    if y_col is None:
        return "table", None

    if chart_type == "line":
        plot_df = df.copy()
        if date_col:
            plot_df[date_col] = pd.to_datetime(plot_df[date_col])
            plot_df = plot_df.sort_values(date_col)
        return "line", px.line(plot_df, x=x_col, y=y_col, markers=True)

    if chart_type == "bar":
        plot_df = df.sort_values(y_col, ascending=False).head(BAR_TOP_N)
        return "bar", px.bar(plot_df, x=x_col, y=y_col)

    if chart_type == "pie":
        return "pie", px.pie(df, names=x_col, values=y_col)

    return "table", None


def render_chart(df: pd.DataFrame, override: str = "Auto") -> None:
    """Render the appropriate chart (or table/metric notice) for `df` into the current Streamlit page."""
    if df is None or df.empty:
        st.info("No data to visualize yet — run a query first.")
        return

    if override == "Table":
        st.info("Table view selected — see the Query Results page for the data table.")
        return

    if override == "Auto":
        chart_type, fig = auto_select_chart(df)
    else:
        chart_type, fig = _forced_chart(df, override.lower())

    if chart_type == "metric":
        st.metric(label=str(df.columns[0]), value=df.iloc[0, 0])
        return

    if fig is None:
        st.info("No suitable chart could be generated for this result set — showing table only.")
        return

    st.plotly_chart(fig, use_container_width=True)
