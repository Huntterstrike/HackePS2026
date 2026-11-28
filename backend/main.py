import logging

from fastapi import FastAPI, HTTPException
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from postgrest.exceptions import APIError

from backend.app import config
from backend.app.security import require_operator
from backend.app.auth import router as auth_router, technicians_router
from backend.app.delivery import router as delivery_router
from backend.app.inspections import router as inspections_router
from backend.app.tyres import router as tyres_router
from backend.app.workshops import router as workshops_router

log = logging.getLogger("rodi")

app = FastAPI(title="Rodi Vision · API", docs_url=None if config.REQUIRE_AUTH0 else "/docs")
app.middleware("http")(require_operator)
app.add_middleware(
    CORSMiddleware, allow_origins=config.CORS_ORIGINS, allow_methods=["GET", "POST", "PATCH", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Technician-Id", "X-Workshop-Id"],
)
app.include_router(auth_router)
app.include_router(technicians_router)
app.include_router(inspections_router)
app.include_router(delivery_router)
app.include_router(tyres_router)
app.include_router(workshops_router)


def error_response(status: int, code: str, message: str, retryable: bool, **extra) -> JSONResponse:
    """Todas las respuestas de error con la forma del contrato, para que el front pueda leer `error.message`."""
    return JSONResponse({"error": {"code": code, "message": message, "retryable": retryable, **extra}},
                        status_code=status)


@app.exception_handler(HTTPException)
async def api_error(_request, exc):
    detail = exc.detail
    error = detail if isinstance(detail, dict) else {
        "code": "http_error", "message": str(detail), "retryable": False
    }
    return JSONResponse({"error": error}, status_code=exc.status_code, headers=exc.headers)


@app.exception_handler(RequestValidationError)
async def validation_error(_request, exc):
    errors = exc.errors()
    field = ".".join(str(part) for part in errors[0].get("loc", [])[1:]) if errors else ""
    message = f"Dato no válido: {field}." if field else "Comprueba los datos y vuelve a intentarlo."
    return error_response(422, "invalid_request", message, False, details=jsonable_encoder(errors))


@app.exception_handler(APIError)
async def database_error(request, exc):
    log.error("Supabase rechazó %s %s: %s", request.method, request.url.path, exc)
    return error_response(502, "database_error", "La base de datos no ha respondido bien. Vuelve a intentarlo.", True)


@app.exception_handler(Exception)
async def unexpected_error(request, exc):
    log.exception("Error inesperado en %s %s", request.method, request.url.path)
    return error_response(500, "internal_error", "Error interno del servidor. Vuelve a intentarlo.", True)


@app.get("/health")
async def health():
    return {"status": "ok"}
