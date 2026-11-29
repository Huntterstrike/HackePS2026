"""Contrato v2: la inspección cuelga de la matrícula (docs/CONTRATO.md).

- La inspección vive en la tabla `inspections` de Supabase.
- Cada rueda lleva dos fotos (flanco y banda) en `inspection_photos`. Al tener las dos se crea un
  trabajo en `tyre_jobs`. El estado de la rueda se deriva al leer del último trabajo de esa rueda,
  así las subidas en paralelo no se pisan.
- El vídeo se guarda en un bucket privado y se analiza fuera de la petición HTTP.
"""

import hashlib
import json
from copy import deepcopy
from datetime import date, datetime, timezone
from pathlib import PurePosixPath
from secrets import token_urlsafe
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, File, Form, Header, Request, Response, UploadFile
from fastapi.encoders import jsonable_encoder
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field
from storage3.exceptions import StorageApiError

from ai.tyres.code_parser import parse_dot
from ai.vehicle360.gemini_review import DAMAGE_TEXT, LOCATION_TEXT, PART_TEXT
from backend.app import config
from backend.app.auth import technician_by_id
from backend.app.caliper import AUDIO_TYPES, MAX_AUDIO_BYTES, transcribe
from backend.app.gemini_json import classify_body
from backend.app.common import db, fail, first, normalize_document, normalize_plate, valid_dni
from backend.app.delivery import effective_delivery, request_delivery
from backend.app.report_content import bodywork_text, local_date, report_damages, undamaged_groups
from backend.app.signing import sign, sign_many
from backend.app.report_pdf import ensure_pdf, generate_pdf_task, pdf_url, save_thumbnail
from backend.app.rules import below_threshold, report_summary, tread_result, with_wear_map
from backend.app.tyres import CODES, POSITION_CODES, create_job, find_vehicle, last_code, upload_bytes, upload_image
from backend.app.workshops import current_workshop
from backend.app.walkaround import (
    MAX_VIDEO_BYTES, VIDEO_EXTENSIONS, bucket, job_update, launch_cloud_job, publish_evidence, timestamp,
)

router = APIRouter(prefix="/api/v1", tags=["inspections"])

TyreCode = Literal["dd", "di", "td", "ti"]
PhotoView = Literal["sidewall", "tread"]
VIEWS = ("sidewall", "tread")
CAPTURE_ORDER = ("di", "dd", "ti", "td")
LEGAL_MIN_MM = 1.6  # umbral si la ficha del cliente no tiene otro
# Colores del alta de una matrícula nueva (el frontend los traduce).
COLORS = ("white", "black", "grey", "silver", "blue", "red", "green", "yellow", "orange", "brown", "beige", "other")
REVIEW_MODES = ("semi_manual", "automatic")
# Revisión automática: vídeo de la banda con el flash (ai/tyres/tread_video.py).
TREAD_VIDEO_TYPES = {"video/webm", "video/mp4", "video/quicktime"}
MAX_TREAD_VIDEO_BYTES = 60 * 1024 * 1024  # ~15 s a 4 Mbit/s, con margen
ZONE_NAMES = {"inner_mm": "inner", "center_mm": "center", "outer_mm": "outer"}
IMAGE_TYPES = {"image/jpeg", "image/png", "image/webp", "image/heic", "image/heif"}  # foto de la ranura


class Conditions(BaseModel):
    wet: bool | None = None  # inspección con el vehículo mojado


class CreateInspection(BaseModel):
    plate: str = Field(min_length=1, max_length=20)
    country: str = Field(default="ES", pattern="^[A-Z]{2}$")  # ISO del país de la matrícula
    # Ficha del cliente: da de alta una matrícula nueva o corrige la conocida (lo vacío no borra nada).
    owner_dni: str | None = Field(default=None, max_length=20)
    owner_email: str | None = Field(default=None, max_length=120, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    owner_name: str | None = Field(default=None, max_length=80)  # el saludo del correo del informe
    owner_phone: str | None = Field(default=None, max_length=20, pattern=r"^\+?[0-9][0-9 ()-]{5,19}$")
    # Preferencia del cliente para cambiar los neumáticos (mm). Si viene, se guarda aunque sea null
    # (null = sin preferencia: el mínimo legal).
    threshold_mm: float | None = Field(default=None, ge=LEGAL_MIN_MM, le=8)
    make: str | None = Field(default=None, max_length=40)
    color: Literal[*COLORS] | None = None
    year: int | None = Field(default=None, ge=1950, le=datetime.now().year + 1)
    # Datos de la entrada para el informe PDF (docs/INFORME-PDF.md); opcionales.
    model: str | None = Field(default=None, max_length=40)
    odometer_km: int | None = Field(default=None, ge=0, le=2_000_000)
    conditions: Conditions | None = None
    # Recepción: la entrada se asigna a este mecánico, que la verá en su lista y solo hará la revisión.
    assigned_to: str | None = Field(default=None, max_length=40)
    # Semi-manual: foto de la banda y pie de rey. Automática: vídeo de la banda con la linterna → mm.
    review_mode: Literal[*REVIEW_MODES] = "semi_manual"


class VehicleDetails(BaseModel):
    make: str | None = Field(default=None, max_length=40)
    model: str | None = Field(default=None, max_length=40)
    color: Literal[*COLORS] | None = None
    year: int | None = Field(default=None, ge=1950, le=datetime.now().year + 1)


class EntryDetails(BaseModel):
    """PATCH /vehicles/{plate}/inspection: solo cambia lo que viene."""
    odometer_km: int | None = Field(default=None, ge=0, le=2_000_000)
    conditions: Conditions | None = None
    vehicle: VehicleDetails | None = None


class Measurements(BaseModel):
    inner_mm: float = Field(ge=0, le=30)
    center_mm: float = Field(ge=0, le=30)
    outer_mm: float = Field(ge=0, le=30)


class GrooveReading(BaseModel):
    """Una ranura medida con la foto de su testigo (POST …/groove-photo), con las líneas que ha dejado el técnico."""
    groove: int = Field(ge=1, le=3)                 # 1 = interior, 2 = centro, 3 = exterior
    depth_mm: float = Field(ge=0, le=30)
    # {axis: "x", surface, twi, floor (fracción del ancho de la foto), slope, y_measure, twi_y, y: [y0, y1]}
    lines: dict[str, Any] | None = None  # posiciones, tramo, curvas (listas de [x, y]) del detector
    adjusted: bool = False                          # (ya no se usa: las líneas no se mueven)
    raw_depth_mm: float | None = Field(default=None, ge=0, le=30)  # lo de la foto, antes del prior de la rueda
    sigma_mm: float | None = Field(default=None, ge=0, le=10)      # incertidumbre de la foto
    confidence: Literal["low", "medium", "high"] | None = None
    frame_path: str = Field(max_length=300)


class ReviseTyre(BaseModel):
    depth: Measurements
    # escrita, dictada con el pie de rey, estimada con el vídeo de la banda o medida con la foto del testigo de
    # cada ranura (revisión automática)
    source: Literal["manual", "caliper_audio", "video_auto", "photo_auto"] = "manual"
    grooves: list[GrooveReading] | None = Field(default=None, max_length=3)  # con `photo_auto`


class ManualSpec(BaseModel):
    """Lo que la IA no ha leído ni repitiendo la foto: la medida y el DOT, escritos por el mecánico."""
    size: str | None = Field(default=None, max_length=40)
    dot: str | None = Field(default=None, pattern=r"^\d{4}$")  # semana y año: «3423»


class SidewallReview(BaseModel):
    """El mecánico confirma (sale en el informe) o descarta lo que la IA ha visto en el flanco."""
    confirmed: bool


class VideoUpload(BaseModel):
    content_type: str
    size: int = Field(gt=0, le=MAX_VIDEO_BYTES)


class ReviseDamage(BaseModel):
    confirmed: bool | None = None
    status: Literal["pending", "confirmed", "discarded"] | None = None
    part: str | None = Field(default=None, max_length=80)
    description: str | None = Field(default=None, max_length=300)
    description_generated: bool = False
    description_type: str | None = Field(default=None, max_length=32)
    description_location: str | None = Field(default=None, max_length=32)


class ReviewWithGemini(BaseModel):
    view_id: str = Field(min_length=1, max_length=96)


class ConfirmInspection(BaseModel):
    send: bool = False


# --- Lectura -----------------------------------------------------------------------------

def fetch_bundle(inspection_id: str) -> dict:
    """Inspección, último trabajo por rueda, fotos, vehículo, histórico y taller en una sola petición
    (RPC `inspection_bundle`, migración 15)."""
    return db().rpc("inspection_bundle", {"p_inspection_id": inspection_id}).execute().data


def current_bundle(plate: str) -> dict:
    """Bundle de la inspección abierta de la matrícula o, si ya se confirmó, de la última confirmada."""
    bundle = db().rpc("current_inspection_bundle", {"p_plate": normalize_plate(plate)}).execute().data
    if not bundle:
        fail(404, "inspection_not_found", "No hay inspección abierta para esa matrícula.")
    return bundle


def current_inspection(plate: str) -> dict:
    """La inspección abierta de la matrícula o, si ya se confirmó, la última confirmada."""
    return current_bundle(plate)["inspection"]


def editable_inspection(plate: str) -> dict:
    row = current_inspection(plate)
    if row["status"] != "draft":
        fail(409, "inspection_confirmed", "La inspección ya está confirmada.")
    return row


def tyre_view(code: str, job: dict | None, manual: dict | None, photos: dict | None = None,
              evidence: list | None = None) -> dict:
    tyre = {
        "code": code,
        "photos": {view: (photos or {}).get(view) for view in VIEWS},
        "analysis_status": "pending", "spec": None, "depth": None,
        "evidence": [{"zone": item["zone"], "photo_id": item["photo_id"]} for item in evidence or []],
        "previous_code": None, "new_code": None, "matches": None, "error": None, "warnings": [],
        "sidewall_condition": None, "sidewall_review": None, "text_bbox": None, "dot_bbox": None, "simulated": False,
    }
    photo_map = None  # mapa de la foto de banda (orientativo); el que se enseña sale de los mm
    if job:
        tyre["previous_code"] = job["previous_code"]
        if job["status"] in ("pending", "processing"):
            tyre["analysis_status"] = "analysing"
        else:
            # 'failed' también cuenta como terminado: el mecánico completa la rueda a mano en la revisión.
            tyre["analysis_status"] = "done"
            result = job["result"] or {}
            # Resultado de una copia antigua del worker falso: el front puede avisar de que no es real.
            tyre["simulated"] = result.get("worker") == "fake"
            tyre.update(new_code=job["new_code"], matches=job["matches"], error=job["error"])
            spec = result.get("spec") or ({"raw_text": job["new_code"]} if job["new_code"] else None)
            if spec and job["confidence"] is not None:
                spec = {"confidence": job["confidence"], **spec}
            tyre["spec"] = spec
            # Worker real (ai/tyres): estado del flanco y dónde están la medida y el DOT en la foto.
            tyre.update(sidewall_condition=result.get("sidewall_condition"),
                        text_bbox=result.get("text_bbox"), dot_bbox=result.get("dot_bbox"))
            photo_map = result.get("wear_map") if isinstance(result.get("wear_map"), dict) else None
            # Avisos del worker para que el front pida repetir la foto o revise el DOT
            # (p. ej. "low_quality_image", "size_not_read", "dot_unverified") y de la banda
            # ("twi_at_surface": testigo de 1,6 mm a ras, posible rueda bajo el mínimo legal).
            for part in (result.get("spec"), result.get("depth"), result.get("sidewall_condition"),
                         result.get("tread")):
                if isinstance(part, dict) and isinstance(part.get("warnings"), list):
                    tyre["warnings"] += [w for w in part["warnings"] if w not in tyre["warnings"]]
            try:
                # Si el worker no midió (zonas a null), la profundidad queda a null y se mete a mano.
                tyre["depth"] = tread_result(result["depth"], "auto") if result.get("depth") else None
            except (KeyError, TypeError, ValueError):
                tyre["depth"] = None
    if manual:
        tyre["depth"] = tread_result(manual, manual.get("source", "manual"))
        if manual.get("estimate"):  # revisión automática: método, confianza y avisos del vídeo
            tyre["depth"]["estimate"] = manual["estimate"]
            photo_map = video_wear_map(manual["estimate"]) or photo_map
        if all((photos or {}).get(view) for view in VIEWS):
            tyre["analysis_status"] = "done"
    tyre["depth"] = with_wear_map(tyre["depth"], photo_map)
    return tyre


def video_wear_map(estimate: dict) -> dict | None:
    """Mapa de calor del vídeo de la banda (ai/tyres/tread_video.py, `overlay`): franjas medidas a lo largo de
    la banda sobre el fotograma enderezado, que es la foto de la banda. `with_wear_map` conserva esa variación
    y ajusta las columnas a los mm guardados (así una corrección a mano mueve el mapa entero)."""
    overlay = estimate.get("overlay")
    if not isinstance(overlay, dict) or not overlay.get("wear_grid"):
        return None
    x0, x1 = overlay.get("band") or (0.0, 1.0)
    return {"source": "video", "photo_id": estimate.get("photo_id"), "values": overlay["wear_grid"],
            "tyre_bbox": [x0, 0.0, x1 - x0, 1.0], "inner_side": overlay.get("inner_side"),
            "inner_side_source": "position" if overlay.get("inner_side") else None}


def inspection_view(row: dict, *, with_evidence=False, bundle: dict | None = None) -> dict:
    """Inspección del contrato v2. Los datos de la inspección salen de `row` (puede ser más reciente que el
    bundle, p. ej. tras un `save`); el resto, del bundle (una sola petición a Supabase)."""
    bundle = bundle or fetch_bundle(row["id"])
    latest = {CODES[job["position"]]: job for job in bundle["jobs"]}
    photos = {}
    for photo in bundle["photos"]:
        photos.setdefault(photo["code"], {})[photo["view"]] = {"id": photo["id"], "url": None}
    vehicle = bundle["vehicle"] if row["vehicle_id"] else None
    history = bundle["history"] if row["vehicle_id"] else []

    # Umbral de cambio de la ficha del cliente (null = sin preferencia, se usa el legal).
    customer_threshold = float(vehicle["threshold_mm"]) if vehicle and vehicle.get("threshold_mm") is not None else None
    threshold = customer_threshold or LEGAL_MIN_MM
    tyres = [
        tyre_view(code, latest.get(code), row["depth_manual"].get(code), photos.get(code),
                  (row.get("tyre_evidence") or {}).get(code))
        for code in CAPTURE_ORDER
    ]
    reviews = sidewall_reviews(row)
    specs = manual_specs(row)
    for tyre in tyres:
        apply_manual_spec(tyre, specs.get(tyre["code"]))
        # El semáforo (depth.status) sigue la tabla fija; esto solo marca la preferencia del cliente.
        if tyre["depth"]:
            tyre["depth"]["below_threshold"] = below_threshold(tyre["depth"], threshold)
        tyre["sidewall_review"] = reviews.get(tyre["code"])
    video = row["video"]
    status = row["status"]
    if status == "draft" and all(t["analysis_status"] == "done" for t in tyres) \
            and video and video["analysis_status"] in {"done", "failed"}:
        status = "ready_for_review"

    return {
        "id": row["id"],
        "status": status,
        "created_at": row["created_at"],
        "vehicle": {
            "plate": row["plate"],
            "make": vehicle["make"] if vehicle else None,
            "model": vehicle["model"] if vehicle else None,
            "color": vehicle["color"] if vehicle else None,
            "year": vehicle["year"] if vehicle else None,
            "country": row.get("country", "ES"),
        },
        "order_number": row.get("order_number"),
        "odometer_km": row.get("odometer_km"),
        "conditions": entry_conditions(row),
        "review_mode": review_mode(row),
        "centre": centre_of(row.get("technician"), bundle.get("workshop")),
        # Sugerencias del 360 (Gemini sobre la foto de portada) para prerrellenar; null si no hay.
        "suggestions": (video or {}).get("suggestions"),
        "history": history,
        "technician": row["technician"],
        "threshold_mm": threshold,
        "customer_threshold_mm": customer_threshold,
        "tyres": tyres,
        "video": {"id": video["id"], "analysis_status": video["analysis_status"],
                  "gemini_available": config.GEMINI_AVAILABLE, "gemini_status": video.get("gemini_status")} if video else None,
        "damages": publish_evidence(row["damages"]) if with_evidence else row["damages"],
        "report": {"public_url": f"/r/{row['report_token']}", "pdf_url": pdf_url(row)} if row["report_token"] else None,
        "delivery": effective_delivery(row.get("delivery")),
    }


def review_mode(row: dict) -> str:
    """El modo viaja en `conditions` (jsonb) para no necesitar migración: ver docs/DEUDA.md."""
    return (row.get("conditions") or {}).get("review_mode", "semi_manual")


def sidewall_reviews(row: dict) -> dict:
    """{code: "confirmed" | "dismissed"}: lo que el mecánico ha decidido del flanco que marcó la IA.
    Va en `conditions` (jsonb) como el modo de revisión, para no necesitar migración (docs/DEUDA.md)."""
    return (row.get("conditions") or {}).get("sidewall_review") or {}


def manual_specs(row: dict) -> dict:
    """{code: {size, dot}} escritos a mano en la revisión; en `conditions` como sidewall_review (docs/DEUDA.md)."""
    return (row.get("conditions") or {}).get("spec_manual") or {}


def apply_manual_spec(tyre: dict, manual: dict | None, today: date | None = None):
    """Lo escrito por el mecánico manda sobre la lectura de la IA y quita sus avisos de «no leído»."""
    if not manual:
        return
    spec = dict(tyre.get("spec") or {})
    drop = set()
    if manual.get("size"):
        spec["raw_text"] = manual["size"]
        drop |= {"size_not_read"}
    if manual.get("dot"):
        dot = parse_dot(manual["dot"], today or date.today(), [])
        if dot:
            spec["dot"] = dot.model_dump()
            drop |= {"dot_not_found", "dot_from_ai"}
    spec["source"] = "manual"
    tyre["spec"] = spec
    tyre["warnings"] = [w for w in tyre.get("warnings") or [] if w not in drop]


def forget_sidewall_review(row: dict, code: str) -> dict:
    """Foto del flanco nueva = lectura de la IA nueva: lo que el mecánico decidió de la anterior ya no vale."""
    reviews = sidewall_reviews(row)
    if code not in reviews:
        return row
    rest = {key: value for key, value in reviews.items() if key != code}
    return save(row, conditions={**(row.get("conditions") or {}), "sidewall_review": rest})


def entry_conditions(row: dict) -> dict:
    """Condiciones de la entrada para el informe, sin el modo de revisión, la revisión del flanco ni la medida a mano."""
    return {key: value for key, value in (row.get("conditions") or {}).items()
            if key not in ("review_mode", "sidewall_review", "spec_manual")}


def vehicle_fields(payload: "CreateInspection") -> dict:
    """Campos de la ficha (`vehicles`) que trae el alta. Los vacíos salen a None."""
    dni = normalize_document(payload.owner_dni) if payload.owner_dni else None
    text = lambda value: value.strip() or None if value else None  # noqa: E731
    fields = {
        "make": text(payload.make), "model": text(payload.model), "color": payload.color, "year": payload.year,
        "owner_dni": dni, "owner_email": payload.owner_email.strip().lower() if payload.owner_email else None,
        "owner_name": text(payload.owner_name),
        "owner_phone": " ".join(payload.owner_phone.split()) if payload.owner_phone else None,
    }
    return fields


def vehicle_changes(payload: "CreateInspection") -> dict:
    """Qué se guarda en una ficha conocida: lo que viene relleno (lo vacío no borra nada) y la preferencia
    de cambio siempre que venga, también a null (el cliente vuelve al mínimo legal)."""
    changes = {key: value for key, value in vehicle_fields(payload).items() if value is not None}
    if "threshold_mm" in payload.model_fields_set:
        changes["threshold_mm"] = payload.threshold_mm
    return changes


def centre_of(technician: dict | None, workshop: str | None = None) -> str | None:
    """Taller del técnico: lo lleva la inspección desde que se crea; para las antiguas viene en el bundle."""
    if not technician:
        return None
    return technician.get("workshop") or (workshop if technician.get("id") else None)


def save(row: dict, **changes) -> dict:
    return db().table("inspections").update(changes).eq("id", row["id"]).execute().data[0]


# --- Endpoints ---------------------------------------------------------------------------

@router.post("/inspections", status_code=201)
def create_inspection(payload: CreateInspection, request: Request, x_technician_id: str | None = Header(default=None)):
    plate = normalize_plate(payload.plate)
    if not plate:
        fail(422, "invalid_plate", "Matrícula no válida.")
    vehicle = find_vehicle(plate)
    fields = vehicle_fields(payload)
    dni = fields["owner_dni"]
    if dni and not (valid_dni(dni) if payload.country == "ES" else 5 <= len(dni) <= 20):
        fail(422, "invalid_dni", "DNI o NIE no válido: revisa los números y la letra.")
    if not vehicle:  # matrícula nueva: se da de alta para guardar su histórico desde esta visita
        vehicle = db().table("vehicles").upsert({"plate": plate, **fields, "threshold_mm": payload.threshold_mm},
                                                on_conflict="plate").execute().data[0]
    else:  # conocida: el técnico ha comprobado la ficha; se guarda lo que haya cambiado (lo vacío no borra nada)
        changes = vehicle_changes(payload)
        if changes:
            db().table("vehicles").update(changes).eq("id", vehicle["id"]).execute()
    # Empezar de nuevo descarta la inspección abierta anterior de esa matrícula.
    db().table("inspections").update({"status": "abandoned"}).eq("plate", plate).eq("status", "draft").execute()
    workshop = current_workshop(request)
    technician = technician_by_id(x_technician_id)
    received_by = None
    if payload.assigned_to:  # la registra recepción y la hace el mecánico asignado (de su mismo centro)
        received_by = technician
        technician = technician_by_id(payload.assigned_to) or fail(422, "unknown_technician", "Mecánico no encontrado.")
        if technician["workshop_id"] != workshop["id"]:
            fail(422, "other_workshop", "Ese mecánico es de otro centro.")
    elif config.REQUIRE_AUTH0:
        technician = {**(technician or {"name": "Taller"}), "auth_subject": request.state.auth_subject}
    row = db().table("inspections").insert({
        "plate": plate,
        "country": payload.country,
        "vehicle_id": vehicle["id"] if vehicle else None,
        "technician": technician,
        "received_by": received_by,
        "workshop_id": workshop["id"],
        "odometer_km": payload.odometer_km,
        "conditions": {**(payload.conditions.model_dump(exclude_none=True) if payload.conditions else {}),
                       "review_mode": payload.review_mode},
    }).execute().data[0]
    return inspection_view(row)


@router.get("/vehicles/{plate}")
def read_vehicle(plate: str):
    """Ficha de una matrícula conocida para que el técnico la compruebe sin teclearla otra vez: datos del
    cliente y del coche, su preferencia de cambio y los km de la última visita. El DNI, solo con sus
    últimos caracteres."""
    plate = normalize_plate(plate)
    vehicle = first(db().table("vehicles")
                    .select("plate,make,model,color,year,owner_email,owner_dni,owner_name,owner_phone,threshold_mm")
                    .eq("plate", plate).limit(1).execute().data)
    if not vehicle:
        fail(404, "vehicle_not_found", "Matrícula no encontrada.")
    dni = vehicle.pop("owner_dni") or ""
    # Última visita confirmada con km apuntados (gte descarta los null), para comprobar el cuentakilómetros.
    # Solo las confirmadas: un borrador a medias (km mal tecleados) no es una visita.
    last = first(db().table("inspections").select("odometer_km,created_at").eq("plate", plate)
                 .eq("status", "confirmed").gte("odometer_km", 0)
                 .order("created_at", desc=True).limit(1).execute().data)
    return {
        **vehicle,
        "threshold_mm": float(vehicle["threshold_mm"]) if vehicle.get("threshold_mm") is not None else None,
        "owner_dni_hint": "•" * max(len(dni) - 4, 0) + dni[-4:] if dni else None,
        "last_visit": {"odometer_km": last["odometer_km"], "date": local_date(last["created_at"])} if last else None,
    }


@router.patch("/vehicles/{plate}/inspection")
def update_entry(plate: str, payload: EntryDetails):
    """Datos de la entrada del informe PDF (km, condiciones, ficha del coche), hasta confirmar."""
    row = editable_inspection(plate)
    changes = {}
    if payload.odometer_km is not None:
        changes["odometer_km"] = payload.odometer_km
    if payload.conditions is not None:
        changes["conditions"] = {**(row.get("conditions") or {}), **payload.conditions.model_dump(exclude_none=True)}
    if changes:
        row = save(row, **changes)
    vehicle = payload.vehicle.model_dump(exclude_none=True) if payload.vehicle else {}
    # El año es un número: solo se recortan los textos (antes un año en el PATCH daba error 500).
    vehicle = {key: value.strip() or None if isinstance(value, str) else value for key, value in vehicle.items()}
    if vehicle and row["vehicle_id"]:
        db().table("vehicles").update(vehicle).eq("id", row["vehicle_id"]).execute()
    return inspection_view(row)


@router.get("/vehicles/{plate}/inspection")
def read_inspection(plate: str, if_none_match: str | None = Header(default=None)):
    """Una petición a Supabase (más una firma de Storage si hay capturas nuevas). Con ETag: si la
    inspección no ha cambiado desde la última consulta, `304` sin cuerpo (el front la pide cada 2 s)."""
    bundle = current_bundle(plate)
    body = json.dumps(jsonable_encoder(inspection_view(bundle["inspection"], with_evidence=True, bundle=bundle)),
                      ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    etag = '"' + hashlib.blake2b(body, digest_size=12).hexdigest() + '"'
    headers = {"ETag": etag, "Cache-Control": "private, no-cache"}
    if if_none_match and etag in {tag.strip() for tag in if_none_match.split(",")}:
        return Response(status_code=304, headers=headers)
    return Response(body, media_type="application/json", headers=headers)


@router.get("/inspections")
def list_today(request: Request, x_technician_id: str | None = Header(default=None)):
    """Inspecciones de hoy (Europe/Madrid) del técnico de la cabecera, la más reciente primero.
    Una sola petición (RPC `today_inspections`): los borradores traen su bundle para saber si están listos."""
    # Sin cabecera (p. ej. herramientas internas) o desde recepción, todas las del taller.
    requester = first(db().table("technicians").select("role").eq("id", x_technician_id).limit(1).execute().data) \
        if x_technician_id else None
    everyone = not requester or requester["role"] == "recepcion"
    rows = db().rpc("today_inspections", {"p_technician_id": None if everyone else x_technician_id,
                                          "p_workshop_id": current_workshop(request)["id"]}).execute().data or []
    items = []
    for row in rows:
        bundle = row.get("bundle")
        # Solo los borradores necesitan calcular si ya están listos para revisar.
        status = inspection_view(bundle["inspection"], bundle=bundle)["status"] if bundle else row["status"]
        items.append({
            "id": row["id"],
            "plate": row["plate"],
            "country": row.get("country", "ES"),
            "make": row.get("make"),
            "model": row.get("model"),
            "status": status,
            "created_at": row["created_at"],
            "report_url": f"/r/{row['report_token']}" if row["report_token"] else None,
            "technician": {"id": (row.get("technician") or {}).get("id"), "name": (row.get("technician") or {}).get("name")},
            "received": bool(row.get("received_by")),  # la registró recepción: el mecánico la ve como asignada
        })
    return items


@router.post("/vehicles/{plate}/tyres/{code}/sidewall", status_code=202)
def upload_sidewall(plate: str, code: TyreCode, background_tasks: BackgroundTasks, file: UploadFile = File()):
    return upload_tyre_photo(plate, code, background_tasks, file, "sidewall")


@router.post("/vehicles/{plate}/tyres/{code}/tread", status_code=202)
def upload_tread(plate: str, code: TyreCode, background_tasks: BackgroundTasks, file: UploadFile = File()):
    return upload_tyre_photo(plate, code, background_tasks, file, "tread")


@router.post("/vehicles/{plate}/tyres/{code}/evidence", status_code=202)
def upload_evidence(plate: str, code: TyreCode, file: UploadFile = File(),
                    zone: Literal["inner", "center", "outer"] = Form()):
    """Foto del pie de rey en una zona bajo el umbral del cliente. Repetir una zona la sustituye."""
    row = editable_inspection(plate)
    path = upload_image(f"{row['plate']}/{row['id']}/{code}", f"evidence-{zone}-{token_urlsafe(4)}", file)
    photo = {"zone": zone, "photo_id": token_urlsafe(8), "image_path": path}
    evidence = deepcopy(row.get("tyre_evidence") or {})
    evidence[code] = [item for item in evidence.get(code, []) if item["zone"] != zone] + [photo]
    save(row, tyre_evidence=evidence)
    return {"photo_id": photo["photo_id"]}


@router.post("/vehicles/{plate}/tyres/{code}/caliper")
def dictate_caliper(plate: str, code: TyreCode, file: UploadFile = File()):
    """Dictado del pie de rey: devuelve los mm de cada zona para que el mecánico los revise (no guarda nada)."""
    editable_inspection(plate)
    mime = (file.content_type or "").split(";")[0]
    if mime not in AUDIO_TYPES:
        fail(415, "invalid_media_type", "El dictado debe ser audio (WebM, MP4, OGG…).")
    audio = file.file.read(MAX_AUDIO_BYTES + 1)
    if not audio:
        fail(422, "empty_upload", "El audio está vacío.")
    if len(audio) > MAX_AUDIO_BYTES:
        fail(413, "audio_too_large", "El dictado es demasiado largo.")
    try:
        result = transcribe(audio, mime)
    except ValueError:
        fail(503, "dictation_unavailable", "El dictado no está disponible. Escribe las medidas a mano.", retryable=True)
    if all(result[zone] is None for zone in ("inner_mm", "center_mm", "outer_mm")):
        fail(422, "dictation_not_understood", "No se han entendido las medidas. Repite el dictado o escríbelas.")
    return result


@router.post("/vehicles/{plate}/tyres/{code}", status_code=202)
def upload_tyre_photo(plate: str, code: TyreCode, background_tasks: BackgroundTasks, file: UploadFile = File(),
                      view: PhotoView = Form()):
    """Guarda la foto del flanco o de la banda. Con las dos, encola el análisis de la rueda."""
    row = editable_inspection(plate)
    path = upload_image(f"{row['plate']}/{row['id']}/{code}", f"{view}-{token_urlsafe(4)}", file)
    if view == "sidewall":  # miniatura para el PDF, en segundo plano
        file.file.seek(0)
        background_tasks.add_task(save_thumbnail, path, file.file.read())
        row = forget_sidewall_review(row, code)
    return {"photo_id": store_photo(row, code, view, path)}


def store_photo(row: dict, code: str, view: str, path: str) -> str:
    """Guarda la foto de la rueda (repetir una vista la sustituye) y, con las dos vistas, encola el análisis."""
    photo = db().table("inspection_photos").upsert(
        {"inspection_id": row["id"], "code": code, "view": view, "image_path": path},
        on_conflict="inspection_id,code,view",
    ).execute().data[0]

    paths = {
        item["view"]: item["image_path"]
        for item in db().table("inspection_photos").select("view,image_path")
        .eq("inspection_id", row["id"]).eq("code", code).execute().data
    }
    if all(view_name in paths for view_name in VIEWS):
        vehicle = {"id": row["vehicle_id"]} if row["vehicle_id"] else None
        create_job(row["plate"], POSITION_CODES[code], paths["sidewall"], paths["tread"], vehicle, row["id"])
    return photo["id"]


@router.post("/vehicles/{plate}/tyres/{code}/tread-video")
def measure_tread_from_video(plate: str, code: TyreCode, file: UploadFile = File()):
    """Revisión automática: vídeo de la banda con la linterna → profundidad (mm) de interior, centro y
    exterior por paralaje, solo con OpenCV (ai/tyres/tread_video.py, sin Gemini).

    Síncrono (unos segundos, como el dictado). La escala sale de la medida del neumático (la del flanco ya
    leída o la de la visita anterior; si no, 205 mm con aviso). El mejor fotograma se guarda como foto de
    la banda, así el worker y el mapa de calor siguen igual; el vídeo se descarta. Los mm quedan guardados
    con `source: "video_auto"` y el operario puede corregirlos con el `PATCH` de siempre. Las zonas bajo el
    umbral del cliente llevan como evidencia ese fotograma (no hace falta la foto del pie de rey)."""
    row = editable_inspection(plate)
    mime = (file.content_type or "").split(";")[0]
    if mime not in TREAD_VIDEO_TYPES:
        fail(415, "invalid_media_type", "El vídeo de la banda debe ser WebM, MP4 o MOV.")
    video = file.file.read(MAX_TREAD_VIDEO_BYTES + 1)
    if not video:
        fail(422, "empty_upload", "El vídeo está vacío.")
    if len(video) > MAX_TREAD_VIDEO_BYTES:
        fail(413, "video_too_large", "El vídeo de la banda es demasiado largo: graba unos 10 segundos.")
    try:
        from ai.tyres.tread_video import measure_tread_video_bytes
    except ImportError:  # imagen sin OpenCV
        fail(503, "tread_video_unavailable", "La medición por vídeo no está disponible. Mide con el pie de rey.")
    width_mm, width_source = tyre_width(row, code)
    result = measure_tread_video_bytes(video, mime, code, tyre_width_mm=width_mm)

    frame = result.best_frame_jpeg()
    photo_id, frame_path = None, None
    if frame:
        frame_path = upload_bytes(f"{row['plate']}/{row['id']}/{code}", f"tread-video-{token_urlsafe(4)}",
                                  frame, "image/jpeg")
        photo_id = store_photo(row, code, "tread", frame_path)
    if result.depth is None:
        fail(422, "tread_not_measured", "No se ha podido medir la banda en el vídeo. Repítelo con la linterna "
             "encendida y la banda entera en la imagen, deslizando el móvil 5–10 cm a lo largo de la banda sin "
             "girarlo, o mide con el pie de rey.", retryable=True, warnings=result.warnings, photo_id=photo_id)

    measured = {zone: result.depth[zone] for zone in ZONE_NAMES}
    estimate = {key: result.estimate.get(key) for key in
                ("method", "confidence", "confidence_label", "frames_used", "pairs_used", "raw_mm", "spread_mm",
                 "scale", "calibration", "overlay")}
    estimate["scale"] = {**(estimate["scale"] or {}), "tyre_width_source": width_source or "assumed"}
    estimate.update(warnings=result.warnings, photo_id=photo_id)
    row = save(row, depth_manual={**row["depth_manual"], code: {**measured, "source": "video_auto", "estimate": estimate}})
    if frame_path:
        attach_video_evidence(row, code, measured, frame_path)
    # Para pintar el desgaste sobre el fotograma en la pantalla de captura (enderezado y recortado a la banda).
    frame_url = None
    if frame_path and estimate.get("overlay"):
        try:
            frame_url = sign(config.TYRE_BUCKET, frame_path, config.SIGNED_URL_TTL)
        except Exception:  # noqa: BLE001 — sin URL se enseñan solo los mm
            frame_url = None
    return {**measured, "min_mm": result.depth["min_mm"], "status": result.depth["status"],
            "wear_pattern": result.depth["wear_pattern"],
            "confidence": estimate["confidence"], "confidence_label": estimate["confidence_label"],
            "method": estimate["method"], "warnings": result.warnings, "photo_id": photo_id,
            "overlay": estimate.get("overlay"), "frame_url": frame_url}


def tyre_width(row: dict, code: str) -> tuple[float | None, str | None]:
    """Medida del neumático (205 en 205/55 R16) para la escala del vídeo: la que ya ha leído el worker en el
    flanco de esta inspección o, si aún no ha terminado, la de la visita anterior. (None, None) si no hay."""
    from ai.tyres.code_parser import parse_code

    position = POSITION_CODES[code]
    job = first(db().table("tyre_jobs").select("status,new_code,result").eq("inspection_id", row["id"])
                .eq("position", position).order("created_at", desc=True).limit(1).execute().data)
    texts = []
    if job and job.get("status") == "done":
        spec = (job.get("result") or {}).get("spec") or {}
        if spec.get("width_mm"):
            return float(spec["width_mm"]), "sidewall"
        texts.append((job.get("new_code"), "sidewall"))
    if row.get("vehicle_id"):
        texts.append((last_code(row["vehicle_id"], position), "previous_visit"))
    for text, source in texts:
        width = parse_code(text).width_mm if text else None
        if width:
            return float(width), source
    return None, None


def attach_video_evidence(row: dict, code: str, measured: dict, frame_path: str | dict) -> None:
    """Zonas por debajo del umbral del cliente: el fotograma del vídeo (o la foto de la ranura de cada zona,
    `{inner_mm: ruta, …}`) hace de evidencia."""
    threshold = LEGAL_MIN_MM
    if row["vehicle_id"]:
        vehicle = first(db().table("vehicles").select("threshold_mm").eq("id", row["vehicle_id"]).limit(1).execute().data)
        if vehicle and vehicle.get("threshold_mm") is not None:
            threshold = float(vehicle["threshold_mm"])
    below = [key for key, value in measured.items() if key in ZONE_NAMES and value < threshold]
    zones = [ZONE_NAMES[key] for key in below]
    paths = frame_path if isinstance(frame_path, dict) else {key: frame_path for key in below}
    evidence = deepcopy(row.get("tyre_evidence") or {})
    kept = [item for item in evidence.get(code, []) if item["zone"] not in zones and item.get("source") != "video"]
    evidence[code] = kept + [{"zone": ZONE_NAMES[key], "photo_id": token_urlsafe(8), "image_path": paths[key],
                              "source": "video"} for key in below]
    if evidence != (row.get("tyre_evidence") or {}):
        save(row, tyre_evidence=evidence)


@router.post("/vehicles/{plate}/video/upload", status_code=201)
def prepare_video_upload(plate: str, payload: VideoUpload):
    row = editable_inspection(plate)
    if not config.WALKAROUND_JOB and not config.WALKAROUND_LOCAL:
        fail(503, "video_worker_unavailable", "El análisis de vídeo no está configurado.")
    if payload.content_type not in VIDEO_EXTENSIONS:
        fail(415, "invalid_media_type", "Selecciona un vídeo MP4, MOV o WebM.")
    previous = row.get("video") or {}
    if previous.get("analysis_status") in {"queued", "analysing"}:
        fail(409, "video_analysis_running", "Ya se está analizando un vídeo.")
    video_id = token_urlsafe(12)
    path = f"{row['id']}/{video_id}/source.{VIDEO_EXTENSIONS[payload.content_type]}"
    upload = bucket().create_signed_upload_url(path)
    video = {"id": video_id, "analysis_status": "uploading", "storage_path": path,
             "size": payload.size, "updated_at": timestamp()}
    changed = db().table("inspections").update({"video": video, "damages": []}).eq("id", row["id"]).eq("status", "draft")
    changed = changed.eq("video->>id", previous["id"]) if previous else changed.is_("video", "null")
    if not changed.execute().data:
        fail(409, "video_changed", "La inspección ha cambiado. Vuelve a intentarlo.")
    return {"video_id": video_id, "upload_url": upload["signed_url"]}


@router.post("/vehicles/{plate}/video/{video_id}/complete", status_code=202)
def complete_video_upload(plate: str, video_id: str, background_tasks: BackgroundTasks):
    row = editable_inspection(plate)
    video = row.get("video") or {}
    if video.get("id") != video_id:
        fail(404, "video_not_found", "No se ha encontrado esa subida.")
    if video["analysis_status"] != "uploading":
        return {"video_id": video_id, "analysis_status": video["analysis_status"]}
    try:
        info = bucket().info(video["storage_path"])
    except StorageApiError:
        fail(409, "video_upload_incomplete", "La subida del vídeo no ha terminado.", retryable=True)
    metadata = info.get("metadata") or {}
    if info.get("size", metadata.get("size")) != video["size"]:
        fail(422, "video_incomplete", "El archivo guardado no coincide con el vídeo seleccionado.")
    queued = {**video, "analysis_status": "queued", "updated_at": timestamp()}
    if job_update(row["id"], queued, "uploading"):
        try:
            if config.WALKAROUND_JOB:
                launch_cloud_job(row["id"], video_id)
            else:
                from backend.tools.walkaround_worker import run

                background_tasks.add_task(run, row["id"], video_id)
        except Exception:
            job_update(row["id"], {**queued, "analysis_status": "failed"}, "queued")
            fail(503, "video_worker_unavailable", "No se pudo iniciar el análisis.", retryable=True)
    return {"video_id": video_id, "analysis_status": "queued"}


@router.patch("/vehicles/{plate}/tyres/{code}")
def revise_tyre(plate: str, code: TyreCode, payload: ReviseTyre):
    row = editable_inspection(plate)
    entry = {**payload.depth.model_dump(), "source": payload.source}
    previous = row["depth_manual"].get(code) or {}
    if payload.source == "video_auto" and previous.get("estimate"):  # «Siguiente» sin tocar los mm del vídeo
        entry["estimate"] = previous["estimate"]
    zone_paths = None
    if payload.source == "photo_auto":
        grooves = sorted(payload.grooves or [], key=lambda g: g.groove)
        prefix = f"{row['plate']}/{row['id']}/{code}/groove-"
        if not grooves or any(not g.frame_path.startswith(prefix) for g in grooves):
            fail(422, "invalid_grooves", "Faltan las fotos de las ranuras de esta rueda.")
        entry["estimate"] = {
            "method": "twi_photo",
            # La de la ranura menos segura (la rueda vale lo que su peor medida).
            "confidence_label": min((g.confidence or "medium" for g in grooves), key=["low", "medium", "high"].index),
            "grooves": [g.model_dump() for g in grooves],
        }
        # Evidencia de cada zona: la foto de su ranura (interior = la primera, exterior = la última).
        middle = grooves[len(grooves) // 2]
        zone_paths = {"inner_mm": grooves[0].frame_path, "center_mm": middle.frame_path,
                      "outer_mm": grooves[-1].frame_path}
    row = save(row, depth_manual={**row["depth_manual"], code: entry})
    if zone_paths:
        attach_video_evidence(row, code, payload.depth.model_dump(), zone_paths)
    return next(tyre for tyre in inspection_view(row)["tyres"] if tyre["code"] == code)


MAX_GROOVE_PHOTO_BYTES = 25 * 1024 * 1024


@router.post("/vehicles/{plate}/tyres/{code}/groove-photo")
def measure_groove_photo(plate: str, code: TyreCode, file: UploadFile = File(), groove: int = Form(ge=1, le=3)):
    """Revisión automática: foto de cerca del testigo de una ranura → mm de esa ranura, solo con OpenCV
    (ai/tyres/groove_photo.py, el testigo de 1,6 mm hace de regla). Síncrono (< 1 s).

    Devuelve las tres líneas (superficie, canto del testigo y fondo) sobre la foto enderezada para que el
    técnico las compruebe y las mueva; los mm finales de la rueda se guardan con el `PATCH …/tyres/{code}` de
    siempre (`source: "photo_auto"` y `grooves`). La primera ranura hace además de foto de la banda."""
    row = editable_inspection(plate)
    if (file.content_type or "").split(";")[0] not in IMAGE_TYPES:
        fail(415, "invalid_media_type", "La foto de la ranura debe ser JPEG, PNG, WebP o HEIC.")
    data = file.file.read(MAX_GROOVE_PHOTO_BYTES + 1)
    if not data:
        fail(422, "empty_upload", "La foto está vacía.")
    if len(data) > MAX_GROOVE_PHOTO_BYTES:
        fail(413, "photo_too_large", "La foto es demasiado grande.")
    try:
        from ai.tyres.groove_photo import frame_jpeg, measure_groove
    except ImportError:  # imagen sin OpenCV
        fail(503, "groove_photo_unavailable", "La medición por foto no está disponible. Mide con el pie de rey.")
    result = measure_groove(data, zone=None)
    frame = frame_jpeg(result.pop("frame"))
    if frame is None:
        fail(422, "invalid_image", "No se ha podido leer la foto. Repítela.", retryable=True)
    frame_path = upload_bytes(f"{row['plate']}/{row['id']}/{code}", f"groove-{groove}-{token_urlsafe(4)}",
                              frame, "image/jpeg")
    if groove == 1:
        store_photo(row, code, "tread", frame_path)
    try:
        frame_url = sign(config.TYRE_BUCKET, frame_path, config.SIGNED_URL_TTL)
    except Exception:  # noqa: BLE001 — sin URL el técnico no puede mover las líneas, pero los mm valen
        frame_url = None
    return {"groove": groove, "depth_mm": result["depth_mm"], "sigma_mm": result["sigma_mm"],
            "lines": result["lines"], "band": result["groove"],
            "scale": result["scale"],  # k de la calibración: el front recalcula los mm al mover las líneas
            "confidence": result["confidence"], "warnings": result["warnings"], "frame_path": frame_path,
            "frame_url": frame_url}


@router.patch("/vehicles/{plate}/tyres/{code}/spec")
def revise_spec(plate: str, code: TyreCode, payload: ManualSpec):
    """Medida y DOT a mano cuando la IA no los lee (ni repitiendo la foto)."""
    if payload.dot and not parse_dot(payload.dot, date.today(), []):
        fail(422, "invalid_dot", "DOT no válido: semana (01-53) y año, p. ej. 3423.")
    row = editable_inspection(plate)
    conditions = row.get("conditions") or {}
    entry = {key: value.strip() for key, value in payload.model_dump().items() if value and value.strip()}
    row = save(row, conditions={**conditions, "spec_manual": {**manual_specs(row), code: entry}})
    return next(tyre for tyre in inspection_view(row)["tyres"] if tyre["code"] == code)


@router.patch("/vehicles/{plate}/tyres/{code}/sidewall")
def review_sidewall(plate: str, code: TyreCode, payload: SidewallReview):
    """El mecánico confirma (sale en el informe del cliente) o descarta lo que la IA vio en el flanco."""
    row = editable_inspection(plate)
    conditions = row.get("conditions") or {}
    reviews = {**sidewall_reviews(row), code: "confirmed" if payload.confirmed else "dismissed"}
    row = save(row, conditions={**conditions, "sidewall_review": reviews})
    return next(tyre for tyre in inspection_view(row)["tyres"] if tyre["code"] == code)


@router.patch("/vehicles/{plate}/damages/{damage_id}")
def revise_damage(plate: str, damage_id: str, payload: ReviseDamage, request: Request):
    row = editable_inspection(plate)
    damages = deepcopy(row["damages"])
    damage = next((item for item in damages if item["id"] == damage_id), None)
    if not damage:
        fail(404, "damage_not_found", "Daño no encontrado.")
    if payload.status is not None or payload.confirmed is not None:
        status = payload.status or ("confirmed" if payload.confirmed else "pending")
        damage["review_status"] = status
        damage["confirmed"] = status == "confirmed"
        damage["reviewed_by"] = getattr(request.state, "auth_subject", None)
    if "part" in payload.model_fields_set:
        if payload.part is not None and payload.part not in PART_TEXT:
            fail(422, "invalid_part", "Selecciona una pieza reconocida.")
        damage["part"] = payload.part
    if payload.description is not None:
        damage["description"] = payload.description.strip()
        damage["description_generated"] = payload.description_generated
        damage["description_type"] = payload.description_type if payload.description_generated and payload.description_type in DAMAGE_TEXT else None
        damage["description_location"] = (
            payload.description_location if payload.description_generated and payload.description_location in LOCATION_TEXT else None
        )
    if damage.get("confirmed") and not damage.get("description"):
        fail(422, "missing_description", "Escribe una descripción antes de confirmar.")
    save_damages(row, damages)
    return damage


def save_damages(row, damages):
    changed = (
        db().table("inspections").update({"damages": damages})
        .eq("id", row["id"]).eq("status", "draft")
        .eq("damages", json.dumps(row["damages"], separators=(",", ":"), ensure_ascii=False))
        .execute().data
    )
    if not changed:
        fail(409, "damages_changed", "La revisión ha cambiado. Recarga y vuelve a intentarlo.", retryable=True)


@router.post("/vehicles/{plate}/damages/{damage_id}/gemini")
def review_damage_with_gemini(plate: str, damage_id: str, payload: ReviewWithGemini):
    from backend.app.gemini import review_candidate

    row = editable_inspection(plate)
    damages = deepcopy(row["damages"])
    damage = next((item for item in damages if item["id"] == damage_id), None)
    if not damage or damage.get("review_status") != "pending":
        fail(409, "damage_not_pending", "El candidato ya no está pendiente de revisión.")
    view = next((view for view in damage.get("evidence_views", [])
                 if PurePosixPath(view["storage_path"]).stem == payload.view_id), None)
    if not view:
        fail(404, "view_not_found", "No se ha encontrado el fotograma seleccionado.")
    try:
        proposal = review_candidate(damage, view)
    except (ValueError, RuntimeError, OSError):
        fail(502, "gemini_unavailable", "Gemini no ha podido revisar este fotograma.", retryable=True)
    damage["gemini_review"] = proposal
    save_damages(row, damages)
    return proposal


def body_type(damages: list) -> dict:
    """Carrocería y color para el coche 3D del informe: Gemini mira un fotograma del vídeo 360° (el de la primera
    captura de un daño). Sin capturas o si Gemini falla, compacto sin color, el coche más habitual."""
    path = next((view["storage_path"] for damage in damages or [] for view in damage.get("evidence_views") or []
                 if view.get("storage_path")), None)
    if not path:
        return {"body_type": "hatchback", "color": None}
    try:
        return classify_body(bucket().download(path))
    except (ValueError, StorageApiError, OSError):
        return {"body_type": "hatchback", "color": None}


def vehicle_for_report(vehicle: dict, damages: list) -> dict:
    """Ficha del coche en el informe, con la carrocería del vídeo y su color si la ficha no lo tiene."""
    seen = body_type(damages)
    return {**{key: vehicle[key] for key in ("make", "model", "year")},
            "color": vehicle["color"] or seen["color"], "body_type": seen["body_type"]}


def report_tyre(tyre: dict) -> dict:
    """Rueda tal como sale en el informe del cliente: profundidad, medida/marca y estado del flanco.
    El flanco solo si el mecánico ha confirmado lo que vio la IA: probada con fotos validadas a mano, no
    detecta bien los daños (ai/tyres/README.md), así que sin confirmar no se le dice nada al cliente."""
    spec = tyre.get("spec") or {}
    sidewall = (tyre.get("sidewall_condition") or None) if tyre.get("sidewall_review") == "confirmed" else None
    depth = tyre["depth"]
    if depth and depth.get("estimate"):  # al cliente solo le llega que se estimó por vídeo y con qué confianza
        depth = {**depth, "estimate": {key: depth["estimate"].get(key) for key in ("method", "confidence_label")}}
    return {
        "code": tyre["code"],
        "depth": depth,
        "spec": {key: spec.get(key) for key in ("raw_text", "brand", "model", "dot")} if spec else None,
        "sidewall_condition": {
            "status": sidewall.get("status", "unknown"),
            "findings": [{key: f.get(key) for key in ("type", "severity", "description")}
                         for f in sidewall.get("findings") or []],
        } if isinstance(sidewall, dict) else None,
    }


def confirm_response(row: dict) -> dict:
    return {"public_url": f"/r/{row['report_token']}", "pdf_url": pdf_url(row),
            "delivery": effective_delivery(row.get("delivery"))}


@router.post("/vehicles/{plate}/confirm")
def confirm(plate: str, payload: ConfirmInspection, background_tasks: BackgroundTasks):
    """Congela el informe. Con `send: true` además lo envía al cliente por n8n."""
    row = current_inspection(plate)
    if row["status"] != "confirmed":
        view = inspection_view(row)
        if view["status"] != "ready_for_review":
            fail(409, "inspection_incomplete", "Completa las cuatro ruedas y el vídeo.")
        # Confirmados + pendientes principales (docs/INFORME-PDF.md); nunca los descartados.
        # Cada daño lleva su primera captura (`evidence`) para el modelo 3D y el PDF.
        damages = report_damages(row["damages"])
        tyres = [report_tyre(tyre) for tyre in view["tyres"]]
        # Foto de la banda de cada rueda, para el mapa de calor del informe interactivo (se firma al abrirlo).
        treads = {photo["code"]: photo["image_path"] for photo in db().table("inspection_photos")
                  .select("code,image_path").eq("inspection_id", row["id"]).eq("view", "tread").execute().data}
        tyres = [{**tyre, "tread_photo": treads.get(tyre["code"])} for tyre in tyres]
        video_status = view["video"]["analysis_status"]
        wet = bool(view["conditions"].get("wet"))
        summary = report_summary(tyres, damages, view["customer_threshold_mm"])
        summary["bodywork_text"] = bodywork_text(damages, wet, video_status)
        confirmed_at = datetime.now(timezone.utc).isoformat()
        report = {
            "order_number": view["order_number"],
            "date": local_date(confirmed_at),
            "odometer_km": view["odometer_km"],
            "centre": view["centre"],
            "conditions": view["conditions"],
            "vehicle": vehicle_for_report(view["vehicle"], row["damages"]),
            "summary": summary,
            "threshold_mm": view["customer_threshold_mm"],
            "tyres": tyres,
            "damages": damages,
            "undamaged_groups": undamaged_groups(damages),
            "video_analysis_status": video_status,
            "technician": {"name": view["technician"]["name"]} if view["technician"] else None,
        }
        row = save(row, status="confirmed", report_token=token_urlsafe(24), report=report, confirmed_at=confirmed_at)
    if payload.send:
        # El envío genera el PDF antes de llamar a n8n (delivery.send_report).
        row["delivery"] = request_delivery(row, background_tasks)
    elif not (row.get("report") or {}).get("pdf_path"):
        background_tasks.add_task(generate_pdf_task, row["id"])
    return confirm_response(row)


@router.post("/vehicles/{plate}/send", status_code=202)
def resend(plate: str, background_tasks: BackgroundTasks):
    """Vuelve a enviar el informe confirmado por n8n (aunque ya se hubiera enviado)."""
    row = current_inspection(plate)
    if row["status"] != "confirmed":
        fail(409, "inspection_not_confirmed", "Confirma la inspección antes de enviarla.")
    row["delivery"] = request_delivery(row, background_tasks, force=True)
    return confirm_response(row)


def confirmed_for_operator(inspection_id, request):
    row = first(db().table("inspections").select("*").eq("id", str(inspection_id)).limit(1).execute().data)
    technician = (row or {}).get("technician") or {}
    subject = getattr(request.state, "auth_subject", None)
    owner = technician.get("auth_subject")
    if config.REQUIRE_AUTH0 and not owner and technician.get("id"):
        matched = first(db().table("technicians").select("id").eq("auth0_sub", subject).limit(1).execute().data)
        if matched and matched["id"] == technician["id"]:
            owner = subject
    # Con la cuenta del taller compartida, cualquier cuenta autorizada del taller vale (p. ej. las asignadas por recepción).
    allowed = subject and (subject == owner or subject in config.AUTH0_OPERATOR_SUBJECTS)
    if not row or row["status"] != "confirmed" or (config.REQUIRE_AUTH0 and not allowed):
        fail(404, "inspection_not_found", "No se encontró el informe de esta inspección.")
    return row


@router.get("/inspections/{inspection_id}/email")
def read_report_email(inspection_id: UUID, request: Request):
    return confirm_response(confirmed_for_operator(inspection_id, request))


@router.post("/inspections/{inspection_id}/email", status_code=202)
def send_report_email(inspection_id: UUID, request: Request, background_tasks: BackgroundTasks):
    row = confirmed_for_operator(inspection_id, request)
    row["delivery"] = request_delivery(row, background_tasks, email_only=True)
    return confirm_response(row)


@router.get("/reports/{token}")
def get_report(token: str):
    row = first(db().table("inspections").select("id,report,plate,country").eq("report_token", token).limit(1)
                .execute().data)
    if not row:
        fail(404, "report_not_found", "Informe no encontrado.")
    # Sin la ruta interna del PDF (bucket privado). Con el id, el técnico puede enviarlo por correo desde el
    # informe (POST /inspections/{id}/email, que exige sesión de técnico).
    report = {key: value for key, value in row["report"].items() if key not in ("pdf_path", "pdf_base_url")}
    report["inspection_id"] = row["id"]
    # La matrícula, para que el cliente vea de un vistazo que es su coche (también en informes ya confirmados).
    report["plate"], report["country"] = row["plate"], row.get("country") or "ES"
    # Las capturas de los daños están en un bucket privado: se firman al abrir el informe (caducan).
    paths = sorted({d["evidence"]["storage_path"] for d in report.get("damages", []) if d.get("evidence")})
    urls = {}
    if paths:
        try:
            urls = sign_many(config.WALKAROUND_BUCKET, paths)
        except StorageApiError:
            urls = {}  # sin fotos, el informe se sigue viendo
    report["damages"] = [
        {**damage, "evidence": {"url": urls.get(damage["evidence"]["storage_path"]), "bbox": damage["evidence"]["bbox"]}
         if damage.get("evidence") else None}
        for damage in report.get("damages", [])
    ]
    # Fotos de banda (bucket de neumáticos) para el mapa de calor: misma idea, sin la ruta interna.
    tread_paths = sorted({tyre["tread_photo"] for tyre in report.get("tyres", []) if tyre.get("tread_photo")})
    tread_urls = {}
    if tread_paths:
        try:
            tread_urls = {item["path"]: item.get("signedURL") or item.get("signedUrl") for item in
                          db().storage.from_(config.TYRE_BUCKET).create_signed_urls(tread_paths, config.SIGNED_URL_TTL)}
        except StorageApiError:
            tread_urls = {}
    report["tyres"] = [{**{key: value for key, value in tyre.items() if key != "tread_photo"},
                        "tread_photo_url": tread_urls.get(tyre.get("tread_photo"))} for tyre in report.get("tyres", [])]
    return report


@router.get("/reports/{token}/pdf")
def get_report_pdf(token: str):
    """Redirige a la URL firmada del PDF; si aún no existe, lo genera en el momento."""
    row = first(db().table("inspections").select("*").eq("report_token", token).limit(1).execute().data)
    if not row or row["status"] != "confirmed":
        fail(404, "report_not_found", "Informe no encontrado.")
    try:
        ensure_pdf(row)
    except Exception:  # noqa: BLE001
        fail(503, "pdf_unavailable", "No se ha podido generar el PDF. Inténtalo de nuevo.", retryable=True)
    url = pdf_url(row)
    if not url:
        fail(503, "pdf_unavailable", "No se ha podido generar el PDF. Inténtalo de nuevo.", retryable=True)
    return RedirectResponse(url, status_code=302)
