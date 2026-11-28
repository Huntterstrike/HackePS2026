"""Centros RODI (docs/CONTRATO.md, «Varios centros»). Cada petición pertenece a un centro:

1. el de la cuenta de Auth0 del dispositivo (`workshops.auth0_sub`), si la trae y está vinculada;
2. si no, el que se ha elegido en el dispositivo (cabecera `X-Workshop-Id`);
3. si no, Lleida.
"""

import jwt
from fastapi import APIRouter, Request

from backend.app.common import db, first
from backend.app.security import verified_subject

router = APIRouter(prefix="/api/v1", tags=["workshops"])
DEFAULT_WORKSHOP = "lleida"


def account_subject(request: Request):
    """`sub` de Auth0 de la petición (con REQUIRE_AUTH0 lo ha verificado el middleware; si no, se verifica aquí)."""
    subject = getattr(request.state, "auth_subject", None)
    scheme, _, token = request.headers.get("Authorization", "").partition(" ")
    if subject or scheme.lower() != "bearer" or not token:
        return subject
    try:
        return verified_subject(token)
    except (jwt.PyJWTError, ValueError):
        return None


def current_workshop(request: Request) -> dict:
    """{id, name, source}: `account` (cuenta del centro), `device` (elegido en el dispositivo) o `default`."""
    subject = account_subject(request)
    if subject:
        found = first(db().table("workshops").select("id,name").eq("auth0_sub", subject).limit(1).execute().data)
        if found:
            return {**found, "source": "account"}
    chosen = request.headers.get("X-Workshop-Id")
    if chosen:
        found = first(db().table("workshops").select("id,name").eq("id", chosen).limit(1).execute().data)
        if found:
            return {**found, "source": "device"}
    found = first(db().table("workshops").select("id,name").eq("id", DEFAULT_WORKSHOP).limit(1).execute().data)
    return {**(found or {"id": DEFAULT_WORKSHOP, "name": "RODI Lleida"}), "source": "default"}


@router.get("/workshops")
def list_workshops():
    return db().table("workshops").select("id,name").order("name").execute().data


@router.get("/workshops/current")
def read_current_workshop(request: Request):
    return current_workshop(request)
