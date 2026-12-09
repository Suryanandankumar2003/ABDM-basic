import logging
import re
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from app import clinical, documents, hospital, security
from app.fhir import records as fhir_records  # TEMP until stage 5
from app.abdm import hip as abdm, hiu, portal  # TEMP until stage 6
from app.config import settings

QUERY_STRING = re.compile(r"\?[^\s\"]*")


def remove_query_string(value):
    if isinstance(value, str):
        return QUERY_STRING.sub("", value)
    return value


class QueryStringFilter(logging.Filter):
    """Remove query strings from access logs so searches and identifiers are never written to logs."""

    def filter(self, record):
        if isinstance(record.args, tuple):
            record.args = tuple([remove_query_string(value) for value in record.args])
        elif isinstance(record.args, dict):
            record.args = {key: remove_query_string(value) for key, value in record.args.items()}
        return True


logging.getLogger("uvicorn.access").addFilter(QueryStringFilter())

app = FastAPI(title="ABDM Hospital Interoperability Platform", version="0.1.0")
app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origin_list, allow_credentials=True,
                   allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
                   allow_headers=["Authorization", "Content-Type", "X-CSRF-Token"])
for module in (security, hospital, clinical, documents, fhir_records, abdm, hiu, portal):
    app.include_router(module.router)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    if request.url.scheme == "https":
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
        response.headers["Content-Security-Policy"] = "default-src 'none'; frame-ancestors 'none'; sandbox"
    return response


@app.exception_handler(Exception)
async def unexpected_error(request: Request, error: Exception):
    # Never return internal details (paths, SQL, patient data) to the client.
    logging.getLogger(__name__).error("Unexpected application error")
    return JSONResponse(status_code=500, content={"detail": "An unexpected error occurred"})


@app.get("/api/health")
def health():
    return {"status": "ok"}
