"""Identificación del técnico con tarjeta NFC o PIN (contrato v2).

El identificador de técnico del front sigue siendo un dato de la sesión de la app.
En producción el acceso a estas rutas exige también el JWT de un operador de Auth0.
"""

from fastapi import APIRouter
from pydantic import BaseModel, Field

from backend.app.common import db, fail, first

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


class NfcLogin(BaseModel):
    uid: str = Field(min_length=1, max_length=64)


class PinLogin(BaseModel):
    pin: str = Field(min_length=1, max_length=12)


CARD_FIELDS = "id,name,username,employee_id,role,workshop"


def identify(column: str, value: str) -> dict:
    row = first(db().table("technicians").select(CARD_FIELDS).eq(column, value).limit(1).execute().data)
    if not row:
        fail(401, "unknown_technician", "Tarjeta o PIN no reconocidos.")
    return {"technician": row}


def technician_by_id(technician_id: str | None):
    """{id, name} del técnico de la cabecera X-Technician-Id, o None si no viene o no existe."""
    if not technician_id:
        return None
    return first(db().table("technicians").select("id,name").eq("id", technician_id).limit(1).execute().data)


@router.post("/nfc")
def login_nfc(payload: NfcLogin):
    return identify("nfc_uid", payload.uid.strip().lower())


@router.post("/pin")
def login_pin(payload: PinLogin):
    return identify("pin", payload.pin.strip())
