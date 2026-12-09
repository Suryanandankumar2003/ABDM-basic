"""Small helpers shared by all pages: permissions, navigation, API calls with error messages, tables."""
from datetime import date, datetime
import pandas as pd
import streamlit as st
from api import ApiError, get


def user() -> dict:
    return st.session_state.get("auth", {}).get("user", {})


def can(permission: str | None) -> bool:
    return permission is None or permission in user().get("permissions", [])


# ---------- Navigation ----------
# streamlit_app.py registers every page of the current run under its URL path, for example "patient".

def register_page(url_path: str, page) -> None:
    st.session_state.setdefault("page_registry", {})[url_path] = page


def has_page(url_path: str) -> bool:
    return url_path in st.session_state.get("page_registry", {})


def go(url_path: str, **params) -> None:
    """Open another page, for example go("patient", id=5)."""
    st.query_params.clear()
    for key, value in params.items():
        st.query_params[key] = str(value)
    st.switch_page(st.session_state["page_registry"][url_path])


def query_id() -> int | None:
    value = st.query_params.get("id")
    if value and value.isdigit():
        return int(value)
    return None


# ---------- Messages and API calls ----------

def flash(message: str, kind: str = "info") -> None:
    """Show a message on the next page run (after st.rerun or a page switch)."""
    st.session_state["flash_message"] = (kind, message)


def show_flash() -> None:
    message = st.session_state.pop("flash_message", None)
    if not message:
        return
    if isinstance(message, tuple):
        kind, text = message
    else:
        kind, text = "info", message
    if kind == "success":
        st.success(text)
    elif kind == "warning":
        st.warning(text)
    elif kind == "error":
        st.error(text)
    else:
        st.info(text)


def run(function, *args, done: str | None = None):
    """Call an API function, e.g. run(post, "/patients", data, done="Saved").

    An API error is shown on the page and None is returned. On success the done message is flashed.
    """
    try:
        result = function(*args)
    except ApiError as error:
        st.error(error.message)
        return None
    if done:
        flash(done, "success")
    return result


def load(path: str, params: dict | None = None):
    """GET data the page needs; if it cannot be loaded, show the error and stop the page."""
    result = run(get, path, params)
    if result is None:
        st.stop()
    return result


# ---------- Display ----------

def format_date(value) -> str:
    if not value:
        return "—"
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d %H:%M")
    if isinstance(value, date):
        return value.strftime("%Y-%m-%d")
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).strftime("%Y-%m-%d %H:%M")
    except ValueError:
        return str(value)


def with_formatted_date(rows: list[dict], key: str) -> list[dict]:
    """Copies of the rows with one date column made readable."""
    result = []
    for row in rows:
        row = dict(row)
        row[key] = format_date(row[key])
        result.append(row)
    return result


def table(rows, **options) -> None:
    st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True, **options)


def status_badge(status: str) -> None:
    st.caption(f"Status: **{status.replace('_', ' ').title()}**")


def metric_row(values: dict) -> None:
    columns = st.columns(max(1, len(values)))
    for column, (label, value) in zip(columns, values.items()):
        column.metric(label.replace("_", " ").title(), value)


def current_page(key: str) -> int:
    """The page number a pager stored for one table (1 by default)."""
    return st.session_state.get(f"{key}_page", 1)


def pager(result: dict, key: str) -> None:
    """Previous/Next buttons under a paginated table. The chosen page is kept in st.session_state."""
    page = result.get("page", 1)
    size = result.get("page_size", 20)
    total = result.get("total", 0)
    pages = max(1, (total + size - 1) // size)
    previous, details, following = st.columns([1, 3, 1])
    if previous.button("Previous", key=f"{key}_previous", disabled=page <= 1):
        st.session_state[f"{key}_page"] = page - 1
        st.rerun()
    details.caption(f"Page {page} of {pages} · {total} total")
    if following.button("Next", key=f"{key}_next", disabled=page >= pages):
        st.session_state[f"{key}_page"] = page + 1
        st.rerun()


def paged_table(result: dict, key: str) -> None:
    table(result.get("items", []))
    pager(result, key)
