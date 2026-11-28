"""Escaneo de neumáticos: el front sube la foto, el backend la encola en Supabase
y el worker de visión (Eric) la procesa. Ver docs/CONTRATO.md, sección Cola de neumáticos."""

import re
from uuid import uuid4

from fastapi import APIRouter, File, Form, HTTPException, UploadFile

from backend.app import config
from backend.app.db import SupabaseNotConfigured, get_client

router = APIRouter(prefix="/api/v1", tags=["tyres"])

# DD/DI/TD/TI (lo que manda el front) -> nombre del contrato.
POSITION_CODES = {
    "DD": "front_right",
    "DI": "front_left",
    "TD": "rear_right",
    "TI": "rear_left",
}
POSITIONS = set(POSITION_CODES.values())
EXTENSIONS = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp"}


def fail(status, code, message, retryable=False):
    raise HTTPException(status, {"code": code, "message": message, "retryable": retryable})


def db():
    try:
        return get_client()
    except SupabaseNotConfigured as exc:
        fail(503, "supabase_not_configured", str(exc), retryable=True)


def normalize_plate(plate: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", plate.upper())


def parse_position(value: str) -> str:
    value = value.strip()
    position = POSITION_CODES.get(value.upper(), value.lower())
    if position not in POSITIONS:
        fail(422, "invalid_position", "Posición no válida: usa DD, DI, TD o TI.")
    return position


def find_vehicle(plate: str):
    rows = db().table("vehicles").select("id,plate,make,model").eq("plate", plate).limit(1).execute().data
    return rows[0] if rows else None


def last_code(vehicle_id: str, position: str):
    rows = (
        db().table("tyre_readings").select("code")
        .eq("vehicle_id", vehicle_id).eq("position", position)
        .order("created_at", desc=True).limit(1).execute().data
    )
    return rows[0]["code"] if rows else None


def signed_url(path: str):
    result = db().storage.from_(config.TYRE_BUCKET).create_signed_url(path, config.SIGNED_URL_TTL)
    return result.get("signedURL") or result.get("signedUrl")


def scan_view(job: dict) -> dict:
    return {
        "scan_id": job["id"],
        "status": job["status"],
        "plate": job["plate"],
        "position": job["position"],
        "previous_code": job["previous_code"],
        "new_code": job["new_code"],
        "matches": job["matches"],
        "confidence": job["confidence"],
        "error": job["error"],
        "image_url": signed_url(job["image_path"]),
        "created_at": job["created_at"],
        "finished_at": job["finished_at"],
    }


@router.post("/tyres/scans", status_code=202)
def create_scan(
    plate: str = Form(min_length=1, max_length=20),
    position: str = Form(description="DD, DI, TD o TI"),
    file: UploadFile = File(),
):
    plate = normalize_plate(plate)
    if not plate:
        fail(422, "invalid_plate", "Matrícula no válida.")
    position = parse_position(position)
    extension = EXTENSIONS.get(file.content_type or "")
    if not extension:
        fail(415, "invalid_media_type", "La foto debe ser JPEG, PNG o WebP.")
    content = file.file.read()
    if not content:
        fail(422, "empty_upload", "El archivo está vacío.")

    vehicle = find_vehicle(plate)
    previous_code = last_code(vehicle["id"], position) if vehicle else None

    scan_id = str(uuid4())
    image_path = f"{plate}/{scan_id}/{position}.{extension}"
    db().storage.from_(config.TYRE_BUCKET).upload(
        image_path, content, {"content-type": file.content_type, "upsert": "true"}
    )
    db().table("tyre_jobs").insert({
        "id": scan_id,
        "plate": plate,
        "vehicle_id": vehicle["id"] if vehicle else None,
        "position": position,
        "image_path": image_path,
        "previous_code": previous_code,
    }).execute()

    return {
        "scan_id": scan_id,
        "status": "pending",
        "plate": plate,
        "position": position,
        "vehicle_found": vehicle is not None,
        "previous_code": previous_code,
    }


@router.get("/tyres/scans/{scan_id}")
def read_scan(scan_id: str):
    rows = db().table("tyre_jobs").select("*").eq("id", scan_id).limit(1).execute().data
    if not rows:
        fail(404, "scan_not_found", "Escaneo no encontrado.")
    return scan_view(rows[0])


@router.get("/vehicles/{plate}/tyres")
def vehicle_tyres(plate: str):
    """Último código conocido de cada rueda del vehículo."""
    plate = normalize_plate(plate)
    vehicle = find_vehicle(plate)
    if not vehicle:
        fail(404, "vehicle_not_found", "Vehículo no registrado.")
    return {
        "vehicle": vehicle,
        "tyres": {position: last_code(vehicle["id"], position) for position in sorted(POSITIONS)},
    }
