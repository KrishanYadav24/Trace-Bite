import logging
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import create_engine, text
from sqlalchemy.exc import SQLAlchemyError

from trace_bite.api import router
from trace_bite.config import Settings
from trace_bite.registry_api import router as registry_router
from trace_bite.complaint_api import router as complaint_router
from trace_bite.professional_api import router as professional_router
from trace_bite.knowledge_api import router as knowledge_router
from trace_bite.investigation_api import router as investigation_router
from trace_bite.reasoning_api import router as reasoning_router
from trace_bite.report_api import router as report_router
from trace_bite.overview_api import router as overview_router
from trace_bite.security import Throttle

LOG = logging.getLogger(__name__)


def problem(request, status, detail, *, headers=None, errors=None):
    body = {"type": f"urn:trace-bite:problem:{status}", "title": detail, "status": status,
            "request_id": request.state.request_id}
    if errors:
        body["errors"] = errors
    return JSONResponse(body, status_code=status, media_type="application/problem+json",
                        headers={"Cache-Control": "no-store", **(headers or {})})


def create_app(settings=None, engine=None):
    settings = settings or Settings.from_environment()
    app = FastAPI(title="Foodborne Outbreak Investigator", version="0.1.0")
    app.state.settings = settings
    app.state.engine = engine or (
        create_engine(settings.database_url, pool_pre_ping=True, hide_parameters=True)
        if settings.database_url else None
    )
    app.state.throttle = Throttle()

    @app.middleware("http")
    async def response_policy(request: Request, call_next):
        request.state.request_id = str(uuid4())
        if request.method in {"POST", "PUT", "PATCH"}:
            size = request.headers.get("content-length")
            if size is None or not size.isdecimal():
                return problem(request, 411, "Send a valid Content-Length.")
            limit = settings.max_upload_size + 65536
            if len(size) > 10 or int(size) > limit:
                return problem(request, 413, "The request is too large.")
        response = await call_next(request)
        response.headers["X-Request-ID"] = request.state.request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(HTTPException)
    async def http_error(request, error):
        return problem(request, error.status_code, str(error.detail), headers=error.headers)

    @app.exception_handler(RequestValidationError)
    async def invalid(request, error):
        fields = [
            {"pointer": "/" + "/".join(map(str, entry["loc"][1:])), "code": entry["type"]}
            for entry in error.errors()[:30]
        ]
        return problem(request, 422, "Some fields are invalid.", errors=fields)

    @app.exception_handler(SQLAlchemyError)
    async def persistence_error(request, error):
        LOG.error("Database operation failed request_id=%s class=%s", request.state.request_id, type(error).__name__)
        return problem(request, 503, "Database operation is unavailable.")

    @app.get("/health/live", tags=["Health"])
    def live():
        return {"status": "ok"}

    @app.get("/health/ready", tags=["Health"])
    def ready():
        if app.state.engine is None:
            raise HTTPException(503, "Not ready.")
        with app.state.engine.connect() as connection:
            connection.execute(text("SELECT 1"))
            connection.execute(text("SELECT 1 FROM staff_sessions LIMIT 1"))
        return {"status": "ready"}

    app.include_router(router)
    app.include_router(registry_router)
    app.include_router(complaint_router)
    app.include_router(professional_router)
    app.include_router(knowledge_router)
    app.include_router(investigation_router)
    app.include_router(reasoning_router)
    app.include_router(report_router)
    app.include_router(overview_router)
    return app


app = create_app()
