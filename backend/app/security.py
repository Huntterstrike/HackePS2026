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
    return verified_claims(token)["sub"]


def verified_claims(token):
    """Claims del access token de Auth0, con la firma, el emisor y la audiencia verificados."""
    domain = config.AUTH0_DOMAIN
    parsed = urlparse("https://" + domain)
    if not domain or parsed.netloc != domain or parsed.path or not config.AUTH0_AUDIENCE:
        raise ValueError("Auth0 no está configurado.")
    issuer = f"https://{domain}/"
    signing_key = keys(issuer).get_signing_key_from_jwt(token)
    return jwt.decode(
        token, signing_key.key, algorithms=["RS256"], audience=config.AUTH0_AUDIENCE, issuer=issuer,
        options={"require": ["exp", "sub"]},
    )


_registered = set()  # sub de Auth0 de técnicos dados de alta desde la app (solo crece: no se dan de baja)


def registered(subject):
    """¿Se dio de alta como técnico desde la app con este usuario de Auth0?"""
    if subject not in _registered:
        from backend.app.common import db

        if db().table("technicians").select("id").eq("auth0_sub", subject).limit(1).execute().data:
            _registered.add(subject)
    return subject in _registered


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
    # Los de AUTH0_OPERATOR_SUBJECTS y los que se dieron de alta entran; cualquier usuario verificado puede darse de alta.
    signup = request.method == "POST" and path == "/api/v1/technicians"
    if subject not in config.AUTH0_OPERATOR_SUBJECTS and not signup \
            and not await run_in_threadpool(registered, subject):
        return api_error(403, "operator_forbidden",
                         "Tu usuario aún no está dado de alta en el taller. Pulsa «¿Eres nuevo? Darme de alta».")
    request.state.auth_subject = subject
    return await call_next(request)
