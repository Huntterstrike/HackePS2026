"""Contrato v2: la inspección cuelga de la matrícula (docs/CONTRATO.md).

- La inspección vive en la tabla `inspections` de Supabase.
- Cada foto de rueda crea un trabajo en `tyre_jobs`. El estado de la rueda se deriva al leer
  del último trabajo de esa rueda, así las subidas en paralelo no se pisan.
- El vídeo sigue con el mock de `ai/vehicle360` (análisis inmediato, el archivo se descarta).
"""

from datetime import datetime, timezone
from secrets import token_urlsafe
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, File, Header, UploadFile
from pydantic import BaseModel, Field

from ai.vehicle360.mock import mock_walkaround_damage
from backend.app.auth import technician_by_id
from backend.app.common import db, fail, first, normalize_plate
from backend.app.delivery import request_delivery
from backend.app.rules import report_summary, tread_result
from backend.app.tyres import CODES, POSITION_CODES, enqueue_photo, find_vehicle

router = APIRouter(prefix="/api/v1", tags=["inspections"])

TyreCode = Literal["dd", "di", "td", "ti"]
CAPTURE_ORDER = ("di", "dd", "ti", "td")
JOB_FIELDS = "id,position,status,previous_code,new_code,matches,confidence,result,error,created_at"


class CreateInspection(BaseModel):
    plate: str = Field(min_length=1, max_length=20)


class Measurements(BaseModel):
    inner_mm: float = Field(ge=0, le=30)
    center_mm: float = Field(ge=0, le=30)
    outer_mm: float = Field(ge=0, le=30)


class ReviseTyre(BaseModel):
    depth: Measurements


class ReviseDamage(BaseModel):
    confirmed: bool


class ConfirmInspection(BaseModel):
    send: bool = False


# --- Lectura -----------------------------------------------------------------------------

def current_inspection(plate: str) -> dict:
    """La inspección abierta de la matrícula o, si ya se confirmó, la última confirmada."""
    row = first(
        db().table("inspections").select("*").eq("plate", normalize_plate(plate))
        .in_("status", ["draft", "confirmed"]).order("created_at", desc=True).limit(1).execute().data
    )
    if not row:
        fail(404, "inspection_not_found", "No hay inspección abierta para esa matrícula.")
    return row


def editable_inspection(plate: str) -> dict:
    row = current_inspection(plate)
    if row["status"] != "draft":
        fail(409, "inspection_confirmed", "La inspección ya está confirmada.")
    return row


def tyre_view(code: str, job: dict | None, manual: dict | None) -> dict:
    tyre = {
        "code": code, "photo": None, "analysis_status": "pending", "spec": None, "depth": None,
        "previous_code": None, "new_code": None, "matches": None, "error": None,
    }
    if job:
        tyre["photo"] = {"id": job["id"], "url": None}
        tyre["previous_code"] = job["previous_code"]
        if job["status"] in ("pending", "processing"):
            tyre["analysis_status"] = "analysing"
        else:
            # 'failed' también cuenta como terminado: el mecánico completa la rueda a mano en la revisión.
            tyre["analysis_status"] = "done"
            result = job["result"] or {}
            tyre.update(new_code=job["new_code"], matches=job["matches"], error=job["error"])
            spec = result.get("spec") or ({"raw_text": job["new_code"]} if job["new_code"] else None)
            if spec and job["confidence"] is not None:
                spec = {"confidence": job["confidence"], **spec}
            tyre["spec"] = spec
            try:
                tyre["depth"] = tread_result(result["depth"], "auto") if result.get("depth") else None
            except (KeyError, TypeError, ValueError):
                tyre["depth"] = None
    if manual:
        tyre["depth"] = tread_result(manual, "manual")
    return tyre


def inspection_view(row: dict) -> dict:
    jobs = (
        db().table("tyre_jobs").select(JOB_FIELDS).eq("inspection_id", row["id"])
        .order("created_at", desc=True).execute().data
    )
    latest = {}
    for job in jobs:
        latest.setdefault(CODES[job["position"]], job)

    vehicle, history = None, []
    if row["vehicle_id"]:
        vehicle = first(db().table("vehicles").select("make,model").eq("id", row["vehicle_id"]).execute().data)
        history = (
            db().table("vehicle_history").select("date,summary").eq("vehicle_id", row["vehicle_id"])
            .order("date").execute().data
        )

    tyres = [tyre_view(code, latest.get(code), row["depth_manual"].get(code)) for code in CAPTURE_ORDER]
    video = row["video"]
    status = row["status"]
    if status == "draft" and all(t["analysis_status"] == "done" for t in tyres) \
            and video and video["analysis_status"] == "done":
        status = "ready_for_review"

    return {
        "id": row["id"],
        "status": status,
        "vehicle": {
            "plate": row["plate"],
            "make": vehicle["make"] if vehicle else None,
            "model": vehicle["model"] if vehicle else None,
        },
        "history": history,
        "technician": row["technician"],
        "tyres": tyres,
        "video": video,
        "damages": row["damages"],
        "report": {"public_url": f"/r/{row['report_token']}", "pdf_url": None} if row["report_token"] else None,
        "delivery": row.get("delivery"),
    }


def save(row: dict, **changes) -> dict:
    return db().table("inspections").update(changes).eq("id", row["id"]).execute().data[0]


# --- Endpoints ---------------------------------------------------------------------------

@router.post("/inspections", status_code=201)
def create_inspection(payload: CreateInspection, x_technician_id: str | None = Header(default=None)):
    plate = normalize_plate(payload.plate)
    if not plate:
        fail(422, "invalid_plate", "Matrícula no válida.")
    vehicle = find_vehicle(plate)
    # Empezar de nuevo descarta la inspección abierta anterior de esa matrícula.
    db().table("inspections").update({"status": "abandoned"}).eq("plate", plate).eq("status", "draft").execute()
    row = db().table("inspections").insert({
        "plate": plate,
        "vehicle_id": vehicle["id"] if vehicle else None,
        "technician": technician_by_id(x_technician_id),
    }).execute().data[0]
    return inspection_view(row)


@router.get("/vehicles/{plate}/inspection")
def read_inspection(plate: str):
    return inspection_view(current_inspection(plate))


@router.post("/vehicles/{plate}/tyres/{code}", status_code=202)
def upload_tyre_photo(plate: str, code: TyreCode, file: UploadFile = File()):
    row = editable_inspection(plate)
    vehicle = {"id": row["vehicle_id"]} if row["vehicle_id"] else None
    job = enqueue_photo(row["plate"], POSITION_CODES[code], file, vehicle, row["id"])
    return {"photo_id": job["id"]}


@router.post("/vehicles/{plate}/video", status_code=202)
def upload_video(plate: str, file: UploadFile = File()):
    row = editable_inspection(plate)
    if not (file.content_type or "").startswith("video/"):
        fail(415, "invalid_media_type", "Selecciona un vídeo.")
    if not file.file.read(1):
        fail(422, "empty_upload", "El archivo está vacío.")
    video = {"id": token_urlsafe(8), "analysis_status": "done"}
    save(row, video=video, damages=[mock_walkaround_damage()])
    return {"video_id": video["id"]}


@router.patch("/vehicles/{plate}/tyres/{code}")
def revise_tyre(plate: str, code: TyreCode, payload: ReviseTyre):
    row = editable_inspection(plate)
    row = save(row, depth_manual={**row["depth_manual"], code: payload.depth.model_dump()})
    return next(tyre for tyre in inspection_view(row)["tyres"] if tyre["code"] == code)


@router.patch("/vehicles/{plate}/damages/{damage_id}")
def revise_damage(plate: str, damage_id: str, payload: ReviseDamage):
    row = editable_inspection(plate)
    damages = row["damages"]
    damage = next((item for item in damages if item["id"] == damage_id), None)
    if not damage:
        fail(404, "damage_not_found", "Daño no encontrado.")
    damage["confirmed"] = payload.confirmed
    save(row, damages=damages)
    return damage


def confirm_response(row: dict) -> dict:
    return {"public_url": f"/r/{row['report_token']}", "pdf_url": None, "delivery": row.get("delivery")}


@router.post("/vehicles/{plate}/confirm")
def confirm(plate: str, payload: ConfirmInspection, background_tasks: BackgroundTasks):
    """Congela el informe. Con `send: true` además lo envía al cliente por n8n."""
    row = current_inspection(plate)
    if row["status"] != "confirmed":
        view = inspection_view(row)
        if view["status"] != "ready_for_review":
            fail(409, "inspection_incomplete", "Completa las cuatro ruedas y el vídeo.")
        damages = [
            {key: damage.get(key) for key in ("part", "type", "severity", "description")}
            for damage in view["damages"] if damage.get("confirmed")
        ]
        tyres = [{"code": tyre["code"], "depth": tyre["depth"]} for tyre in view["tyres"]]
        report = {
            "vehicle": {key: view["vehicle"][key] for key in ("make", "model")},
            "summary": report_summary(tyres, damages),
            "tyres": tyres,
            "damages": damages,
            "technician": {"name": view["technician"]["name"]} if view["technician"] else None,
        }
        row = save(row, status="confirmed", report_token=token_urlsafe(24), report=report,
                   confirmed_at=datetime.now(timezone.utc).isoformat())
    if payload.send:
        row["delivery"] = request_delivery(row, background_tasks)
    return confirm_response(row)


@router.post("/vehicles/{plate}/send", status_code=202)
def resend(plate: str, background_tasks: BackgroundTasks):
    """Vuelve a enviar el informe confirmado por n8n (aunque ya se hubiera enviado)."""
    row = current_inspection(plate)
    if row["status"] != "confirmed":
        fail(409, "inspection_not_confirmed", "Confirma la inspección antes de enviarla.")
    row["delivery"] = request_delivery(row, background_tasks, force=True)
    return confirm_response(row)


@router.get("/reports/{token}")
def get_report(token: str):
    row = first(db().table("inspections").select("report").eq("report_token", token).limit(1).execute().data)
    if not row:
        fail(404, "report_not_found", "Informe no encontrado.")
    return row["report"]
