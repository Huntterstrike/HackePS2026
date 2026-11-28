"""Centros RODI (docs/CONTRATO.md, «Varios centros»). Cada petición pertenece a un centro:

1. el de la cuenta de Auth0 del dispositivo: vinculada a mano (`workshops.auth0_sub`) o, si no, por su correo, que
   lleva el centro antes de la @ (`taller+rodilleida@gmail.com` → Lleida, `…+roditarragona@…` → Tarragona);
2. si no, el que se ha elegido en el dispositivo (cabecera `X-Workshop-Id`);
3. si no, Lleida.
"""

import json
from urllib.error import URLError
from urllib.request import Request as HttpRequest, urlopen

import jwt
from fastapi import APIRouter, Request

from backend.app import config
from backend.app.common import db, first
from backend.app.security import verified_claims

router = APIRouter(prefix="/api/v1", tags=["workshops"])
DEFAULT_WORKSHOP = "lleida"


EMAIL_CLAIM = "https://rodi-vision/name"  # la Action de Auth0 del tenant pone aquí el correo de la cuenta
_emails = {}  # sub → correo, para no preguntar a /userinfo en cada petición


def account(request: Request):
    """(sub, correo) de la cuenta de Auth0 de la petición, o (None, None) si no trae un token válido."""
    scheme, _, token = request.headers.get("Authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not token:
        return None, None
    try:
        claims = verified_claims(token)
    except (jwt.PyJWTError, ValueError):
        return None, None
    subject = claims["sub"]
    email = next((value for value in (claims.get("email"), claims.get(EMAIL_CLAIM)) if isinstance(value, str) and "@" in value), None)
    if not email and subject not in _emails:
        try:  # sin el correo en el token, se pide a Auth0 con el mismo token (audiencia /userinfo)
            with urlopen(HttpRequest(f"https://{config.AUTH0_DOMAIN}/userinfo",
                                     headers={"Authorization": "Bearer " + token}), timeout=5) as response:
                _emails[subject] = json.load(response).get("email")
        except (URLError, TimeoutError, ValueError):
            _emails[subject] = None
    return subject, email or _emails.get(subject)


def workshop_for_email(email: str | None, workshops: list[dict]):
    """Centro cuyo id aparece antes de la @ del correo (`taller+rodilleida@gmail.com` → lleida)."""
    local = (email or "").split("@")[0].lower()
    return next((workshop for workshop in workshops if workshop["id"] in local), None) if local else None


def current_workshop(request: Request) -> dict:
    """{id, name, source}: `account` (cuenta del centro), `device` (elegido en el dispositivo) o `default`."""
    subject, email = account(request)
    if subject:
        workshops = db().table("workshops").select("id,name,auth0_sub").execute().data
        found = next((workshop for workshop in workshops if workshop["auth0_sub"] == subject), None) \
            or workshop_for_email(email, workshops)
        if found:
            return {"id": found["id"], "name": found["name"], "source": "account"}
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


if __name__ == "__main__":
    # Autocomprobación del correo → centro (sin red): python -m backend.app.workshops
    centres = [{"id": "lleida", "name": "RODI Lleida"}, {"id": "tarragona", "name": "RODI Tarragona"}]
    assert workshop_for_email("gaizkalonso1+rodilleida@gmail.com", centres)["id"] == "lleida"
    assert workshop_for_email("gaizkalonso1+roditarragona@gmail.com", centres)["id"] == "tarragona"
    assert workshop_for_email("Lleida.Taller@rodi.es", centres)["id"] == "lleida"
    assert workshop_for_email("gaizkalonso1@gmail.com", centres) is None and workshop_for_email(None, centres) is None
    print("ok")
