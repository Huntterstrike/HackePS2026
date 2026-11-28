"""Identificación del técnico con tarjeta NFC o PIN (contrato v2).

El identificador de técnico del front sigue siendo un dato de la sesión de la app.
En producción el acceso a estas rutas exige también el JWT de un operador de Auth0.
"""

import re
from secrets import randbelow, token_hex

import jwt
from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from backend.app.common import db, fail, first
from backend.app.security import verified_subject

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])
technicians_router = APIRouter(prefix="/api/v1", tags=["auth"])


class NfcLogin(BaseModel):
    uid: str = Field(min_length=1, max_length=64)


class PinLogin(BaseModel):
    pin: str = Field(min_length=1, max_length=12)


class Register(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    pin: str = Field(pattern="^[0-9]{4,8}$")
    nfc_uid: str | None = Field(default=None, max_length=64)


CARD_FIELDS = "id,name,username,employee_id,role,workshop"
WORKSHOP = "RODI Lleida"  # shortcut: un solo taller en la demo; con varios, el taller del responsable que da el alta


def identify(column: str, value: str) -> dict:
    row = first(db().table("technicians").select(CARD_FIELDS).eq(column, value).limit(1).execute().data)
    if not row:
        fail(401, "unknown_technician", "Tarjeta o PIN no reconocidos.")
    return {"technician": row}


def technician_by_id(technician_id: str | None):
    """{id, name, workshop} del técnico de la cabecera X-Technician-Id, o None si no viene o no existe."""
    if not technician_id:
        return None
    return first(db().table("technicians").select("id,name,workshop").eq("id", technician_id).limit(1).execute().data)


@router.post("/nfc")
def login_nfc(payload: NfcLogin):
    return identify("nfc_uid", payload.uid.strip().lower())


@router.post("/pin")
def login_pin(payload: PinLogin):
    return identify("pin", payload.pin.strip())


def auth0_subject(request: Request):
    """`sub` de Auth0 si la petición trae un token válido (con REQUIRE_AUTH0 ya lo ha verificado el middleware)."""
    subject = getattr(request.state, "auth_subject", None)
    scheme, _, token = request.headers.get("Authorization", "").partition(" ")
    if subject or scheme.lower() != "bearer" or not token:
        return subject
    try:
        return verified_subject(token)
    except (jwt.PyJWTError, ValueError):
        return None


@technicians_router.post("/technicians", status_code=201)
def register(payload: Register, request: Request):
    """Alta de un técnico desde la app: nombre, PIN y, si tiene, su tarjeta NFC."""
    name = payload.name.strip()
    if not name:
        fail(422, "invalid_name", "Escribe tu nombre.")
    uid = payload.nfc_uid.strip().lower() if payload.nfc_uid else None
    if first(db().table("technicians").select("id").eq("pin", payload.pin).limit(1).execute().data):
        fail(409, "pin_taken", "Ese PIN ya lo usa otro técnico. Elige otro.")
    if uid and first(db().table("technicians").select("id").eq("nfc_uid", uid).limit(1).execute().data):
        fail(409, "card_taken", "Esa tarjeta ya está vinculada a otro técnico.")
    subject = auth0_subject(request)
    if subject and first(db().table("technicians").select("id").eq("auth0_sub", subject).limit(1).execute().data):
        fail(409, "already_registered", "Tu usuario ya está dado de alta. Entra con tu PIN o tu tarjeta.")
    slug = re.sub(r"[^a-z0-9]", "", name.lower().split()[0]) or "tecnico"
    suffix = token_hex(2)
    row = db().table("technicians").insert({
        "id": "tec_" + token_hex(4), "name": name, "role": "tecnico", "pin": payload.pin, "nfc_uid": uid,
        "username": f"{slug}-{suffix}", "employee_id": f"RV-{randbelow(10000):04d}{suffix}", "workshop": WORKSHOP,
        "auth0_sub": subject,
    }).execute().data[0]
    return {"technician": {key: row[key] for key in CARD_FIELDS.split(",")}}


@technicians_router.get("/technicians")
def list_mechanics():
    """Mecánicos del taller con su carga de hoy, para que recepción asigne la entrada. `busy`: coches en curso o por
    revisar; `done`: confirmados hoy. El recomendado es el más libre (y, si empatan, el que menos ha hecho hoy)."""
    mechanics = db().table("technicians").select("id,name").eq("role", "tecnico").order("name").execute().data
    load = {mechanic["id"]: {"busy": 0, "done": 0} for mechanic in mechanics}
    for row in db().rpc("today_inspections", {"p_technician_id": None}).execute().data or []:
        counts = load.get((row.get("technician") or {}).get("id"))
        if counts is not None:
            counts["done" if row["status"] == "confirmed" else "busy"] += 1
    best = min(mechanics, key=lambda m: (load[m["id"]]["busy"], load[m["id"]]["done"]), default=None)
    return [{**mechanic, **load[mechanic["id"]], "recommended": mechanic is best} for mechanic in mechanics]
