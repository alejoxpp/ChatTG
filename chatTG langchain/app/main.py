"""Punto de entrada FastAPI, ciclo de vida y middleware de correlación."""

import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.exc import SQLAlchemyError
from starlette.middleware.base import RequestResponseEndpoint
from starlette.middleware.cors import CORSMiddleware
from starlette.responses import Response

from app.api.v1.endpoints.admin import router as admin_router
from app.api.v1.endpoints.chat import router as chat_router
from app.core.config import get_settings
from app.core.exceptions import (
    ConfigurationError,
    DatabaseConnectionError,
    SessionNotFoundError,
)
from app.core.logging import configure_logging, get_logger
from app.infrastructure.database.connection import create_database_engine

settings = get_settings()
configure_logging(settings)
LOGGER = get_logger(__name__)


@asynccontextmanager
async def lifespan(application: FastAPI) -> AsyncIterator[None]:
    """Inicializa y libera los recursos compartidos de PostgreSQL."""
    engine = create_database_engine(settings)
    application.state.engine = engine
    try:
        yield
    finally:
        await engine.dispose()


app = FastAPI(title=settings.app_name, version="1.0.0", lifespan=lifespan)
app.include_router(chat_router, prefix=settings.api_prefix)
app.include_router(admin_router, prefix=settings.api_prefix)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def js_charset(request: Request, call_next: RequestResponseEndpoint) -> Response:
    """Añade charset=utf-8 a las respuestas de JavaScript estático."""
    response = await call_next(request)
    content_type = response.headers.get("content-type", "")
    if content_type == "application/javascript" and "charset" not in content_type:
        response.headers["content-type"] = "application/javascript; charset=utf-8"
    return response

_STATIC_DIR = Path(__file__).resolve().parent / "static"
app.mount("/static", StaticFiles(directory=str(_STATIC_DIR)), name="static")

_STATIC_INDEX = _STATIC_DIR / "index.html"
_ADMIN_INDEX = _STATIC_DIR / "admin" / "index.html"


@app.get("/", include_in_schema=False)
async def chat_ui() -> FileResponse:
    """Sirve la consola web ligera para pruebas interactivas del chat."""
    return FileResponse(_STATIC_INDEX)


@app.get("/admin", include_in_schema=False)
async def admin_ui() -> FileResponse:
    """Sirve el panel de edición de contenidos administrables."""
    return FileResponse(_ADMIN_INDEX)


@app.middleware("http")
async def request_context(
    request: Request, call_next: RequestResponseEndpoint
) -> Response:
    """Añade identificador de correlación y duración sin registrar el mensaje."""
    request_id = request.headers.get("X-Request-ID", str(uuid4()))
    start = time.perf_counter()
    response = await call_next(request)
    response.headers["X-Request-ID"] = request_id
    LOGGER.info(
        "request_id=%s method=%s path=%s status=%s duration_ms=%.2f",
        request_id,
        request.method,
        request.url.path,
        response.status_code,
        (time.perf_counter() - start) * 1000,
    )
    return response


@app.exception_handler(ConfigurationError)
async def handle_configuration_error(
    request: Request, error: ConfigurationError
) -> JSONResponse:
    """Devuelve JSON estructurado si falta configuración de proveedores."""
    LOGGER.error("Error de configuración en %s: %s", request.url.path, error)
    return JSONResponse(status_code=500, content={"detail": str(error)})


@app.exception_handler(DatabaseConnectionError)
async def handle_database_error(request: Request, error: DatabaseConnectionError) -> JSONResponse:
    """Convierte errores de persistencia en una respuesta explícita de servicio."""
    msg = "Servicio temporalmente no disponible."
    LOGGER.error("Error de base de datos en %s: %s", request.url.path, error)
    return JSONResponse(status_code=503, content={"detail": msg})


@app.exception_handler(SessionNotFoundError)
async def handle_session_error(request: Request, error: SessionNotFoundError) -> JSONResponse:
    """Evita exponer datos de sesión al informar una sesión inválida."""
    LOGGER.info("Sesión rechazada en %s: %s", request.url.path, error)
    return JSONResponse(status_code=404, content={"detail": "La sesión no está disponible."})


@app.exception_handler(SQLAlchemyError)
async def handle_sqlalchemy_error(request: Request, error: SQLAlchemyError) -> JSONResponse:
    """Registra y notifica fallos SQLAlchemy no traducidos por un repositorio."""
    msg = "Servicio temporalmente no disponible."
    LOGGER.error(
        "Fallo SQLAlchemy en %s",
        request.url.path,
        exc_info=(type(error), error, error.__traceback__),
    )
    return JSONResponse(status_code=503, content={"detail": msg})
