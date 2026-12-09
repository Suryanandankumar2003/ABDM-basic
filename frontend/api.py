"""Calls to the backend API. The access token is kept in st.session_state["auth"]."""
import os
import requests
import streamlit as st

BASE_URL = os.getenv("ABDM_API_URL", "http://127.0.0.1:8000/api").rstrip("/")
if not BASE_URL.endswith("/api"):
    BASE_URL += "/api"
TIMEOUT_SECONDS = 900  # HL7 validation can take several minutes


class ApiError(RuntimeError):
    def __init__(self, message: str, status: int, code: str | None = None, detail=None):
        super().__init__(message)
        self.message = message
        self.status = status
        self.code = code
        self.detail = detail


def auth_state() -> dict:
    return st.session_state.setdefault("auth", {})


def error_message(detail) -> tuple[str, str | None]:
    """A readable message (and optional error code) from FastAPI's "detail" field."""
    if isinstance(detail, dict):
        message = detail.get("message")
        if not message and detail.get("requirements"):
            message = "; ".join(detail["requirements"])
        if not message and detail.get("duplicates"):
            message = "Duplicates: " + ", ".join(str(item) for item in detail["duplicates"])
        if not message:
            parts = [f"{key}: {value}" for key, value in detail.items() if key != "code"]
            message = "; ".join(parts)
        return str(message or "The request could not be completed"), detail.get("code")
    if isinstance(detail, list):  # validation errors: [{"loc": [...], "msg": "..."}]
        messages = []
        for error in detail:
            if isinstance(error, dict):
                field = ".".join(str(part) for part in error.get("loc", [])[1:])
                messages.append(f"{field}: {error.get('msg', 'invalid value')}".strip(": "))
            else:
                messages.append(str(error))
        return "; ".join(messages), None
    return str(detail or "The request could not be completed"), None


def send(method: str, path: str, **kwargs) -> requests.Response:
    route = "/" + path.lstrip("/")
    if route.startswith("/api/"):
        route = route[4:]
    headers = kwargs.pop("headers", {})
    token = auth_state().get("access_token")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    try:
        response = requests.request(method, BASE_URL + route, headers=headers, timeout=TIMEOUT_SECONDS, **kwargs)
    except requests.RequestException as error:
        raise ApiError(f"Cannot reach the backend at {BASE_URL}: {error}", 0) from error
    if response.status_code >= 400:
        try:
            body = response.json()
            detail = body.get("detail", body)
        except ValueError:
            detail = response.text
        message, code = error_message(detail)
        if response.status_code == 401 and token and not route.startswith("/auth/"):
            # The session expired or was revoked: go back to the sign-in page.
            st.session_state.clear()
            st.session_state["flash_message"] = "Your session ended. Please sign in again."
            st.rerun()
        raise ApiError(message, response.status_code, code, detail)
    return response


def request(method: str, path: str, **kwargs):
    response = send(method, path, **kwargs)
    if response.status_code == 204:
        return None
    return response.json()


def get(path: str, params=None):
    return request("GET", path, params=params)


def post(path: str, data: dict | None = None):
    return request("POST", path, json=data or {})


def put(path: str, data: dict):
    return request("PUT", path, json=data)


def patch(path: str, data: dict):
    return request("PATCH", path, json=data)


def delete(path: str):
    return request("DELETE", path)


def get_bytes(path: str, params=None) -> bytes:
    return send("GET", path, params=params).content


def upload(path: str, file_name: str, content: bytes, content_type: str, data: dict | None = None):
    return request("POST", path, files={"file": (file_name, content, content_type)}, data=data)


def login(username: str, password: str) -> dict:
    result = request("POST", "/auth/login", json={"username": username, "password": password})
    auth_state().update(access_token=result["access_token"], user=result["user"])
    return result["user"]


def logout(everywhere: bool = False) -> None:
    request("POST", "/auth/logout-all" if everywhere else "/auth/logout")
    st.session_state.clear()


def refresh_user() -> dict:
    user = get("/auth/me")
    auth_state()["user"] = user
    return user
