"""Identificación del técnico con tarjeta NFC o PIN (contrato v2).

El identificador de técnico del front sigue siendo un dato de la sesión de la app.
En producción el acceso a estas rutas exige también el JWT de un operador de Auth0.
"""

import re
from secrets import randbelow, token_hex

from fastapi import APIRouter, Header, Request
from pydantic import BaseModel, Field

from backend.app.common import db, fail, first
from backend.app.workshops import current_workshop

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


class NewPin(BaseModel):
    pin: str = Field(pattern="^[0-9]{4,8}$")


class LinkCard(BaseModel):
    nfc_uid: str = Field(min_length=1, max_length=64)


CARD_FIELDS = "id,name,username,employee_id,role,workshop"


def identify(column: str, value: str, request: Request) -> dict:
    """Técnico de la tarjeta o el PIN, solo si es del centro de este dispositivo."""
    row = first(db().table("technicians").select(CARD_FIELDS + ",workshop_id").eq(column, value).limit(1).execute().data)
    if not row:
        fail(401, "unknown_technician", "Tarjeta o PIN no reconocidos.")
    workshop = current_workshop(request)
    if row.pop("workshop_id") != workshop["id"]:
        fail(403, "other_workshop", f"Este técnico es de {row['workshop']}, no de {workshop['name']}.")
    return {"technician": row}


def technician_by_id(technician_id: str | None):
    """{id, name, workshop, workshop_id} del técnico de la cabecera X-Technician-Id, o None si no viene o no existe."""
    if not technician_id:
        return None
    return first(db().table("technicians").select("id,name,role,workshop,workshop_id").eq("id", technician_id).limit(1).execute().data)


@router.post("/nfc")
def login_nfc(payload: NfcLogin, request: Request):
    return identify("nfc_uid", payload.uid.strip().lower(), request)


@router.post("/pin")
def login_pin(payload: PinLogin, request: Request):
    return identify("pin", payload.pin.strip(), request)


def reception_workshop(request: Request, technician_id: str | None) -> dict:
    """Centro de la petición si quien la hace es recepción de ese centro; si no, 403."""
    workshop = current_workshop(request)
    requester = technician_by_id(technician_id)
    if not requester or requester["role"] != "recepcion" or requester["workshop_id"] != workshop["id"]:
        fail(403, "reception_only", "Las altas y las tarjetas del equipo las gestiona recepción.")
    return workshop


@technicians_router.post("/technicians", status_code=201)
def register(payload: Register, request: Request, x_technician_id: str | None = Header(default=None)):
    """Alta de un técnico: la hace recepción, en su centro (nombre, PIN y, si tiene, su tarjeta NFC)."""
    workshop = reception_workshop(request, x_technician_id)
    name = payload.name.strip()
    if not name:
        fail(422, "invalid_name", "Escribe tu nombre.")
    uid = payload.nfc_uid.strip().lower() if payload.nfc_uid else None
    if first(db().table("technicians").select("id").eq("pin", payload.pin).limit(1).execute().data):
        fail(409, "pin_taken", "Ese PIN ya lo usa otro técnico. Elige otro.")
    if uid and first(db().table("technicians").select("id").eq("nfc_uid", uid).limit(1).execute().data):
        fail(409, "card_taken", "Esa tarjeta ya está vinculada a otro técnico.")
    # La cuenta de Auth0 es la del taller (compartida por todos sus dispositivos): no se ata al técnico.
    slug = re.sub(r"[^a-z0-9]", "", name.lower().split()[0]) or "tecnico"
    suffix = token_hex(2)
    row = db().table("technicians").insert({
        "id": "tec_" + token_hex(4), "name": name, "role": "tecnico", "pin": payload.pin, "nfc_uid": uid,
        "username": f"{slug}-{suffix}", "employee_id": f"RV-{randbelow(10000):04d}{suffix}",
        "workshop": workshop["name"], "workshop_id": workshop["id"],
    }).execute().data[0]
    return {"technician": {key: row[key] for key in CARD_FIELDS.split(",")}}


@technicians_router.get("/technicians")
def list_mechanics(request: Request):
    """Mecánicos del centro con su carga de hoy, para que recepción asigne la entrada. `busy`: coches en curso o por
    revisar; `done`: confirmados hoy. El recomendado es el más libre (y, si empatan, el que menos ha hecho hoy)."""
    workshop = current_workshop(request)["id"]
    mechanics = (db().table("technicians").select("id,name").eq("role", "tecnico").eq("workshop_id", workshop)
                 .order("name").execute().data)
    load = {mechanic["id"]: {"busy": 0, "done": 0} for mechanic in mechanics}
    for row in db().rpc("today_inspections", {"p_technician_id": None, "p_workshop_id": workshop}).execute().data or []:
        counts = load.get((row.get("technician") or {}).get("id"))
        if counts is not None:
            counts["done" if row["status"] == "confirmed" else "busy"] += 1
    best = min(mechanics, key=lambda m: (load[m["id"]]["busy"], load[m["id"]]["done"]), default=None)
    return [{**mechanic, **load[mechanic["id"]], "recommended": mechanic is best} for mechanic in mechanics]


@technicians_router.get("/technicians/staff")
def list_staff(request: Request, x_technician_id: str | None = Header(default=None)):
    """Personal del centro (recepción y mecánicos) y si tiene tarjeta, para que recepción las vincule."""
    workshop = reception_workshop(request, x_technician_id)
    rows = (db().table("technicians").select("id,name,role,nfc_uid").eq("workshop_id", workshop["id"])
            .order("name").execute().data)
    return [{"id": row["id"], "name": row["name"], "role": row["role"], "has_card": bool(row["nfc_uid"])} for row in rows]


@technicians_router.put("/technicians/{technician_id}/card")
def link_card(technician_id: str, payload: LinkCard, request: Request, x_technician_id: str | None = Header(default=None)):
    """Recepción vincula (o cambia) la tarjeta NFC de alguien de su centro; la anterior deja de valer."""
    workshop = reception_workshop(request, x_technician_id)
    target = technician_by_id(technician_id)
    if not target or target["workshop_id"] != workshop["id"]:
        fail(404, "technician_not_found", "Ese técnico no es de este centro.")
    uid = payload.nfc_uid.strip().lower()
    owner = first(db().table("technicians").select("id").eq("nfc_uid", uid).limit(1).execute().data)
    if owner and owner["id"] != technician_id:
        fail(409, "card_taken", "Esa tarjeta ya está vinculada a otro técnico.")
    db().table("technicians").update({"nfc_uid": uid}).eq("id", technician_id).execute()
    return {"id": technician_id, "name": target["name"], "role": target["role"], "has_card": True}


@technicians_router.put("/technicians/{technician_id}/pin")
def reset_pin(technician_id: str, payload: NewPin, request: Request, x_technician_id: str | None = Header(default=None)):
    """Recepción pone un PIN nuevo (generado en la app) a alguien de su centro que ha olvidado el suyo."""
    workshop = reception_workshop(request, x_technician_id)
    target = technician_by_id(technician_id)
    if not target or target["workshop_id"] != workshop["id"]:
        fail(404, "technician_not_found", "Ese técnico no es de este centro.")
    owner = first(db().table("technicians").select("id").eq("pin", payload.pin).limit(1).execute().data)
    if owner and owner["id"] != technician_id:
        fail(409, "pin_taken", "Ese PIN ya lo usa otro técnico. Elige otro.")
    db().table("technicians").update({"pin": payload.pin}).eq("id", technician_id).execute()
    return {"id": technician_id, "name": target["name"]}
