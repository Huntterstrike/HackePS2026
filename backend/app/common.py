"""Utilidades compartidas por los routers: errores con el formato del contrato y acceso a Supabase."""

import re

from fastapi import HTTPException

from backend.app.db import SupabaseNotConfigured, get_client


def fail(status, code, message, retryable=False, **extra):
    raise HTTPException(status, {"code": code, "message": message, "retryable": retryable, **extra})


def db():
    try:
        return get_client()
    except SupabaseNotConfigured as exc:
        fail(503, "supabase_not_configured", str(exc), retryable=True)


def normalize_plate(plate: str) -> str:
    """`1234 abc` -> `1234ABC`."""
    return re.sub(r"[^A-Z0-9]", "", plate.upper())


def first(rows):
    return rows[0] if rows else None


DNI_LETTERS = "TRWAGMYFPDXBNJZSQVHLCKE"


def valid_dni(value: str) -> bool:
    """DNI (8 cifras + letra) o NIE (X/Y/Z + 7 cifras + letra) con la letra de control correcta."""
    match = re.fullmatch(r"([XYZ]\d{7}|\d{8})([A-Z])", value)
    if not match:
        return False
    number = int(match[1].replace("X", "0").replace("Y", "1").replace("Z", "2"))
    return DNI_LETTERS[number % 23] == match[2]


def normalize_document(value: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", value.upper())
