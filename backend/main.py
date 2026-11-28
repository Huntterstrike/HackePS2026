from fastapi import FastAPI, HTTPException
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from backend.app.auth import router as auth_router
from backend.app.delivery import router as delivery_router
from backend.app.inspections import router as inspections_router
from backend.app.tyres import router as tyres_router

app = FastAPI(title="Rodi Vision · API")
app.include_router(auth_router)
app.include_router(inspections_router)
app.include_router(delivery_router)
app.include_router(tyres_router)


@app.exception_handler(HTTPException)
async def api_error(_request, exc):
    detail = exc.detail
    error = detail if isinstance(detail, dict) else {
        "code": "http_error", "message": str(detail), "retryable": False
    }
    return JSONResponse({"error": error}, status_code=exc.status_code, headers=exc.headers)


@app.exception_handler(RequestValidationError)
async def validation_error(_request, exc):
    first = exc.errors()[0] if exc.errors() else {}
    field = ".".join(str(part) for part in first.get("loc", [])[1:])
    message = f"Dato no válido: {field}." if field else "Comprueba los datos y vuelve a intentarlo."
    return JSONResponse(
        {"error": {"code": "invalid_request", "message": message, "retryable": False,
                   "details": jsonable_encoder(exc.errors())}},
        status_code=422,
    )


@app.get("/health")
async def health():
    return {"status": "ok"}
