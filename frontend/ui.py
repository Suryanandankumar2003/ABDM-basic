from datetime import date, datetime
import streamlit as st
import pandas as pd
from api import ApiError

def user() -> dict:
    return st.session_state.get("auth", {}).get("user", {})

def can(permission: str | None) -> bool:
    return permission is None or permission in user().get("permissions", [])

def go(page, **params) -> None:
    st.query_params.clear()
    for key, value in params.items():
        st.query_params[key] = str(value)
    st.switch_page(page)

def query_id() -> int | None:
    value = st.query_params.get("id")
    return int(value) if value and value.isdigit() else None

def flash(message: str, kind: str = "info") -> None:
    st.session_state["flash_message"] = (kind, message)

def show_flash() -> None:
    message = st.session_state.pop("flash_message", None)
    if message:
        kind, text = message if isinstance(message, tuple) else ("info", message)
        getattr(st, kind if kind in {"info", "success", "warning", "error"} else "info")(text)

def run(function, done_message: str | None = None):
    try:
        result = function()
        if done_message: flash(done_message, "success")
        return result
    except ApiError as error:
        st.error(error.message)
        return None

def load(function):
    result = run(function)
    if result is None: st.stop()
    return result

def format_date(value) -> str:
    if not value: return "—"
    if isinstance(value, (datetime, date)): return value.strftime("%Y-%m-%d %H:%M" if isinstance(value, datetime) else "%Y-%m-%d")
    try: return datetime.fromisoformat(str(value).replace("Z", "+00:00")).strftime("%Y-%m-%d %H:%M")
    except ValueError: return str(value)

def status_badge(status: str) -> None:
    st.caption(f"Status: **{status.replace('_', ' ').title()}**")

def metric_row(values: dict) -> None:
    columns = st.columns(max(1, len(values)))
    for column, (label, value) in zip(columns, values.items()):
        column.metric(label.replace("_", " ").title(), value)

def pager(result: dict, key: str) -> None:
    page = result.get("page", 1)
    size = result.get("page_size", 20)
    total = result.get("total", 0)
    previous, details, following = st.columns([1, 3, 1])
    if previous.button("Previous", key=f"{key}_previous", disabled=page <= 1):
        st.session_state[f"{key}_page"] = page - 1
        st.rerun()
    pages = max(1, (total + size - 1) // size)
    details.caption(f"Page {page} of {pages} · {total} total")
    if following.button("Next", key=f"{key}_next", disabled=page >= pages):
        st.session_state[f"{key}_page"] = page + 1
        st.rerun()

def paged_table(result: dict, key: str, **table_options) -> None:
    st.dataframe(pd.DataFrame(result.get("items", [])), use_container_width=True, hide_index=True, **table_options)
    pager(result, key)
