import logging
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from app.config import settings
from app.security import router as auth_router
from app.hospital import router as hospital_router
from app.clinical import router as clinical_router
from app.documents import router as documents_router
from app.fhir.records import router as fhir_router
from app.abdm.hip import router as hip_router
from app.abdm.hiu import router as hiu_router
from app.abdm.portal import router as portal_router

class QueryStringFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.args, dict):
            record.args = {key: (value.split("?", 1)[0] if key == "path" and isinstance(value, str) else value)
                           for key, value in record.args.items()}
        elif isinstance(record.args, tuple):
            cleaned = []
            for value in record.args:
                if isinstance(value, str) and " " in value:
                    parts = value.split(" ")
                    if len(parts) >= 3 and parts[0].lstrip('"').isalpha():
                        parts[1] = parts[1].split("?", 1)[0]
                        value = " ".join(parts)
                cleaned.append(value)
            record.args = tuple(cleaned)
        return True

logging.getLogger("uvicorn.access").addFilter(QueryStringFilter())
app = FastAPI(title="ABDM Hospital Interoperability Platform", version="0.1.0")
app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origin_list, allow_credentials=True,
                   allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"], allow_headers=["Authorization", "Content-Type", "X-CSRF-Token"])
app.include_router(auth_router)
app.include_router(hospital_router)
app.include_router(clinical_router)
app.include_router(documents_router)
app.include_router(fhir_router)
app.include_router(hip_router)
app.include_router(hiu_router)
app.include_router(portal_router)

@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    if request.url.scheme == "https": response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
        response.headers["Content-Security-Policy"] = "default-src 'none'; frame-ancestors 'none'; sandbox"
    return response

@app.exception_handler(Exception)
async def unexpected_error(request: Request, error: Exception):
    logging.getLogger(__name__).error("Unexpected application error")
    return JSONResponse(status_code=500, content={"detail": "An unexpected error occurred"})

@app.get("/api/health")
def health(): return {"status": "ok"}
