from functools import lru_cache
from urllib.parse import urlparse

import jwt
from fastapi import Request
from fastapi.responses import JSONResponse

from backend.app import config


@lru_cache
def keys(issuer):
    return jwt.PyJWKClient(issuer + ".well-known/jwks.json", timeout=5)


def verified_subject(token):
    domain = config.AUTH0_DOMAIN
    parsed = urlparse("https://" + domain)
    if not domain or parsed.netloc != domain or parsed.path or not config.AUTH0_AUDIENCE:
        raise ValueError("Auth0 no está configurado.")
    issuer = f"https://{domain}/"
    signing_key = keys(issuer).get_signing_key_from_jwt(token)
    return jwt.decode(
        token, signing_key.key, algorithms=["RS256"], audience=config.AUTH0_AUDIENCE, issuer=issuer,
        options={"require": ["exp", "sub"]},
    )["sub"]


def api_error(status, code, message):
    return JSONResponse(
        {"error": {"code": code, "message": message, "retryable": False}},
        status_code=status,
    )


async def require_operator(request: Request, call_next):
    path = request.url.path
    report = request.method == "GET" and path.startswith("/api/v1/reports/")
    delivery = request.method == "POST" and path.startswith("/api/v1/inspections/") and path.endswith("/delivery")
    if not config.REQUIRE_AUTH0 or not path.startswith("/api/v1/") or report or delivery or request.method == "OPTIONS":
        return await call_next(request)

    scheme, _, token = request.headers.get("Authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not token:
        return api_error(401, "authentication_required", "Inicia sesión para continuar.")
    try:
        from starlette.concurrency import run_in_threadpool

        subject = await run_in_threadpool(verified_subject, token)
    except (jwt.PyJWTError, ValueError):
        return api_error(401, "invalid_token", "La sesión no es válida o ha caducado.")
    if subject not in config.AUTH0_OPERATOR_SUBJECTS:
        return api_error(403, "operator_forbidden", "Este usuario aún no tiene acceso al taller.")
    request.state.auth_subject = subject
    return await call_next(request)
