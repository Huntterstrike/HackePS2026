"""Escaneo de neumáticos: el backend sube la foto a Supabase y la encola en tyre_jobs;
el worker de visión (Eric) la procesa. Ver docs/CONTRATO.md, sección Cola de neumáticos."""

from uuid import uuid4

from fastapi import APIRouter, File, Form, UploadFile

from backend.app import config
from backend.app.common import db, fail, first, normalize_plate

router = APIRouter(prefix="/api/v1", tags=["tyres"])

# dd/di/td/ti (lo que manda el front) -> nombre de la BD.
POSITION_CODES = {
    "dd": "front_right",
    "di": "front_left",
    "td": "rear_right",
    "ti": "rear_left",
}
CODES = {position: code for code, position in POSITION_CODES.items()}
POSITIONS = set(POSITION_CODES.values())
EXTENSIONS = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp"}


def parse_position(value: str) -> str:
    value = value.strip().lower()
    position = POSITION_CODES.get(value, value)
    if position not in POSITIONS:
        fail(422, "invalid_position", "Posición no válida: usa dd, di, td o ti.")
    return position


def find_vehicle(plate: str):
    return first(db().table("vehicles").select("id,plate,make,model").eq("plate", plate).limit(1).execute().data)


def last_code(vehicle_id: str, position: str):
    row = first(
        db().table("tyre_readings").select("code")
        .eq("vehicle_id", vehicle_id).eq("position", position)
        .order("created_at", desc=True).limit(1).execute().data
    )
    return row["code"] if row else None


def signed_url(path: str):
    result = db().storage.from_(config.TYRE_BUCKET).create_signed_url(path, config.SIGNED_URL_TTL)
    return result.get("signedURL") or result.get("signedUrl")


def enqueue_photo(plate: str, position: str, file: UploadFile, vehicle=None, inspection_id=None) -> dict:
    """Sube la foto al bucket y crea un trabajo 'pending' para el worker. Devuelve la fila creada."""
    extension = EXTENSIONS.get(file.content_type or "")
    if not extension:
        fail(415, "invalid_media_type", "La foto debe ser JPEG, PNG o WebP.")
    content = file.file.read()
    if not content:
        fail(422, "empty_upload", "El archivo está vacío.")

    job_id = str(uuid4())
    image_path = f"{plate}/{job_id}/{position}.{extension}"
    db().storage.from_(config.TYRE_BUCKET).upload(
        image_path, content, {"content-type": file.content_type, "upsert": "true"}
    )
    return db().table("tyre_jobs").insert({
        "id": job_id,
        "plate": plate,
        "vehicle_id": vehicle["id"] if vehicle else None,
        "position": position,
        "image_path": image_path,
        "previous_code": last_code(vehicle["id"], position) if vehicle else None,
        "inspection_id": inspection_id,
    }).execute().data[0]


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
    position: str = Form(description="dd, di, td o ti"),
    file: UploadFile = File(),
):
    plate = normalize_plate(plate)
    if not plate:
        fail(422, "invalid_plate", "Matrícula no válida.")
    position = parse_position(position)
    vehicle = find_vehicle(plate)
    job = enqueue_photo(plate, position, file, vehicle)
    return {
        "scan_id": job["id"],
        "status": job["status"],
        "plate": plate,
        "position": position,
        "vehicle_found": vehicle is not None,
        "previous_code": job["previous_code"],
    }


@router.get("/tyres/scans/{scan_id}")
def read_scan(scan_id: str):
    job = first(db().table("tyre_jobs").select("*").eq("id", scan_id).limit(1).execute().data)
    if not job:
        fail(404, "scan_not_found", "Escaneo no encontrado.")
    return scan_view(job)


@router.get("/vehicles/{plate}/tyres")
def vehicle_tyres(plate: str):
    """Último código conocido de cada rueda del vehículo."""
    vehicle = find_vehicle(normalize_plate(plate))
    if not vehicle:
        fail(404, "vehicle_not_found", "Vehículo no registrado.")
    return {
        "vehicle": vehicle,
        "tyres": {position: last_code(vehicle["id"], position) for position in sorted(POSITIONS)},
    }
