"""Escaneo de neumáticos: el backend sube la foto a Supabase y la encola en tyre_jobs;
el worker de visión (Eric) la procesa. Ver docs/CONTRATO.md, sección Cola de neumáticos."""

from uuid import UUID, uuid4

from fastapi import APIRouter, File, Form, UploadFile

from backend.app import config
from backend.app.common import db, fail, first, normalize_plate
from backend.app.signing import sign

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
    """Último código leído de esa rueda, sin las lecturas del worker falso (migración 14)."""
    return db().rpc("last_tyre_code", {"p_vehicle_id": vehicle_id, "p_position": position}).execute().data


def signed_url(path: str):
    return sign(config.TYRE_BUCKET, path)


def upload_image(folder: str, name: str, file: UploadFile) -> str:
    """Sube una foto al bucket en `{folder}/{name}.{ext}` y devuelve la ruta."""
    if not EXTENSIONS.get(file.content_type or ""):
        fail(415, "invalid_media_type", "La foto debe ser JPEG, PNG o WebP.")
    content = file.file.read()
    if not content:
        fail(422, "empty_upload", "El archivo está vacío.")
    return upload_bytes(folder, name, content, file.content_type)


def upload_bytes(folder: str, name: str, content: bytes, content_type: str) -> str:
    """Sube una imagen ya en memoria (p. ej. el mejor fotograma del vídeo de la banda)."""
    path = f"{folder}/{name}.{EXTENSIONS[content_type]}"
    db().storage.from_(config.TYRE_BUCKET).upload(path, content, {"content-type": content_type, "upsert": "true"})
    return path


def create_job(plate: str, position: str, image_path: str, tread_image_path=None,
               vehicle=None, inspection_id=None) -> dict:
    """Crea un trabajo 'pending' para el worker. image_path = flanco (o foto única), tread_image_path = banda.

    En una inspección, los trabajos anteriores de esa rueda que aún no ha cogido el worker se marcan
    como 'superseded' (failed): así no se analizan fotos viejas ni se duplican lecturas en el histórico.
    """
    targeted = bool(config.TYRE_JOB and config.TYRE_TARGETED_JOBS)
    # La cola compartida no reclama filas processing sin claimed_at.
    reservation = {"status": "processing", "result": {"queue": "cloud"}} if targeted else {}
    job = db().table("tyre_jobs").insert({
        "plate": plate,
        "vehicle_id": vehicle["id"] if vehicle else None,
        "position": position,
        "image_path": image_path,
        "tread_image_path": tread_image_path,
        "previous_code": last_code(vehicle["id"], position) if vehicle else None,
        "inspection_id": inspection_id,
        **reservation,
    }).execute().data[0]
    if inspection_id:
        # Solo los anteriores a este: dos subidas a la vez no se anulan entre ellas.
        (
            db().table("tyre_jobs")
            .update({"status": "failed", "error": "superseded", "finished_at": job["created_at"]})
            .eq("inspection_id", inspection_id).eq("position", position)
            .or_("status.eq.pending,and(status.eq.processing,claimed_at.is.null,attempts.eq.0)")
            .lt("created_at", job["created_at"]).execute()
        )
    if targeted:
        if not launch_tyre_worker(job["id"]):
            failed = (
                db().table("tyre_jobs").update({"status": "failed", "error": "cloud_worker_unavailable",
                                               "finished_at": job["created_at"]})
                .eq("id", job["id"]).eq("status", "processing").eq("attempts", 0).execute().data
            )
            if failed:
                return failed[0]
    else:
        launch_tyre_worker()
    return job


def launch_tyre_worker(job_id: str | None = None) -> bool:
    """Ejecuta el worker de Cloud Run para una reserva o para la cola compartida."""
    if not config.TYRE_JOB:
        return False
    try:
        import google.auth
        from google.auth.transport.requests import AuthorizedSession

        credentials, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
        with AuthorizedSession(credentials) as session:
            payload = {"overrides": {"containerOverrides": [{"args": ["--job-id", job_id]}]}} if job_id else {}
            response = session.post(f"https://run.googleapis.com/v2/{config.TYRE_JOB}:run", json=payload, timeout=20)
            response.raise_for_status()
        return True
    except Exception as exc:  # noqa: BLE001 — la foto ya está subida y el trabajo encolado
        print(f"No se pudo arrancar {config.TYRE_JOB}: {type(exc).__name__}: {exc}", flush=True)
        return False


def enqueue_photo(plate: str, position: str, file: UploadFile, vehicle=None) -> dict:
    """Escaneo suelto de una foto (/tyres/scans): la sube y crea el trabajo."""
    path = upload_image(f"{plate}/scans/{uuid4()}", position, file)
    return create_job(plate, position, path, vehicle=vehicle)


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
def read_scan(scan_id: UUID):
    job = first(db().table("tyre_jobs").select("*").eq("id", str(scan_id)).limit(1).execute().data)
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
