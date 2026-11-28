"""Utilidades compartidas por los routers: errores con el formato del contrato y acceso a Supabase."""

import re

from fastapi import HTTPException

from backend.app.db import SupabaseNotConfigured, get_client


def fail(status, code, message, retryable=False):
    raise HTTPException(status, {"code": code, "message": message, "retryable": retryable})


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
