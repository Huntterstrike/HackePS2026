from datetime import datetime, timezone
from secrets import token_urlsafe
from typing import Literal
from uuid import uuid4

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from ai.tyres.mock import mock_tread_measurements, mock_tyre_spec
from ai.vehicle360.mock import mock_walkaround_damage
from backend.app.tyres import router as tyres_router


TyrePosition = Literal["front_left", "front_right", "rear_left", "rear_right"]
POSITIONS = ("front_left", "front_right", "rear_left", "rear_right")

app = FastAPI(title="Rodi Vision · API de desarrollo")
app.include_router(tyres_router)
inspections = {}
reports = {}


class Vehicle(BaseModel):
    plate: str = Field(min_length=1, max_length=20, pattern=r"\S")
    make: str = Field(min_length=1, max_length=80, pattern=r"\S")
    model: str = Field(min_length=1, max_length=80, pattern=r"\S")
    year: int | None = Field(default=None, ge=1886, le=2100)
    km: int | None = Field(default=None, ge=0)


class Customer(BaseModel):
    name: str | None = None
    email: str | None = None
    phone: str | None = None


class CreateInspection(BaseModel):
    vehicle: Vehicle
    customer: Customer | None = None
    moment: Literal["check_in", "check_out"] = "check_in"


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


def fail(status, code, message):
    raise HTTPException(status, {"code": code, "message": message, "retryable": False})


@app.exception_handler(HTTPException)
async def api_error(_request, exc):
    detail = exc.detail
    error = detail if isinstance(detail, dict) else {
        "code": "http_error", "message": str(detail), "retryable": False
    }
    return JSONResponse({"error": error}, status_code=exc.status_code, headers=exc.headers)


def get_inspection(inspection_id):
    if inspection_id not in inspections:
        fail(404, "inspection_not_found", "Inspección no encontrada.")
    return inspections[inspection_id]


def get_editable_inspection(inspection_id):
    inspection = get_inspection(inspection_id)
    if inspection["status"] == "confirmed":
        fail(409, "inspection_confirmed", "La inspección ya está confirmada.")
    return inspection


def tread_result(measurements, source):
    minimum = min(measurements.values())
    thresholds = [(1.6, "illegal"), (3, "replace"), (4, "plan")]
    status = next((label for threshold, label in thresholds if minimum < threshold), "ok")
    return {
        **measurements,
        "min_mm": minimum,
        "status": status,
        "wear_pattern": None,
        "confidence": 0.85 if source == "auto" else None,
        "source": source,
        "method": "mock" if source == "auto" else "manual",
        "wear_map": None,
    }


def update_status(inspection):
    if inspection["video"] and all(tyre["spec"] and tyre["depth"] for tyre in inspection["tyres"]):
        inspection["status"] = "ready_for_review"


def validate_upload(file, media_type):
    if not file.size:
        fail(422, "empty_upload", "El archivo está vacío.")
    if not (file.content_type or "").startswith(f"{media_type}/"):
        fail(415, "invalid_media_type", "Selecciona un archivo del tipo indicado.")


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.post("/api/v1/inspections", status_code=201)
async def create_inspection(payload: CreateInspection):
    inspection_id = uuid4().hex
    inspections[inspection_id] = {
        **payload.model_dump(),
        "id": inspection_id,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "status": "draft",
        "tyres": [
            {
                "position": position, "photos": [], "spec": None, "depth": None,
                "analysis_status": "pending", "errors": [],
            }
            for position in POSITIONS
        ],
        "video": None,
        "damages": [],
        "recommendations": [],
        "report": None,
    }
    return {"id": inspection_id, "status": "draft"}


@app.get("/api/v1/inspections/{inspection_id}")
async def read_inspection(inspection_id: str):
    return get_inspection(inspection_id)


@app.post("/api/v1/inspections/{inspection_id}/tyres/{position}/photos", status_code=202)
async def upload_photo(
    inspection_id: str,
    position: TyrePosition,
    file: UploadFile = File(),
    kind: Literal["sidewall", "tread"] = Form(),
    index: int = Form(default=1, ge=1, le=3),
):
    inspection = get_editable_inspection(inspection_id)
    validate_upload(file, "image")
    tyre = inspection["tyres"][POSITIONS.index(position)]
    photo = {"id": uuid4().hex, "kind": kind, "index": index, "url": None}
    tyre["photos"] = [
        item for item in tyre["photos"] if (item["kind"], item["index"]) != (kind, index)
    ]
    tyre["photos"].append(photo)
    if kind == "sidewall":
        tyre["spec"] = mock_tyre_spec()
    elif not tyre["depth"] or tyre["depth"]["source"] == "auto":
        tyre["depth"] = tread_result(mock_tread_measurements(position), "auto")
    if tyre["spec"] and tyre["depth"]:
        tyre["analysis_status"] = "done"
    update_status(inspection)
    return {"photo_id": photo["id"], "url": photo["url"]}


@app.post("/api/v1/inspections/{inspection_id}/video", status_code=202)
async def upload_video(inspection_id: str, file: UploadFile = File()):
    inspection = get_editable_inspection(inspection_id)
    validate_upload(file, "video")
    video_id = uuid4().hex
    inspection["video"] = {"id": video_id, "url": None, "analysis_status": "done"}
    inspection["damages"] = [mock_walkaround_damage()]
    update_status(inspection)
    return {"video_id": video_id}


@app.patch("/api/v1/inspections/{inspection_id}/tyres/{position}")
async def revise_tyre(inspection_id: str, position: TyrePosition, payload: ReviseTyre):
    inspection = get_editable_inspection(inspection_id)
    tyre = inspection["tyres"][POSITIONS.index(position)]
    tyre["depth"] = tread_result(payload.depth.model_dump(), "manual")
    if tyre["spec"]:
        tyre["analysis_status"] = "done"
    update_status(inspection)
    return tyre


@app.patch("/api/v1/inspections/{inspection_id}/damages/{damage_id}")
async def revise_damage(inspection_id: str, damage_id: str, payload: ReviseDamage):
    inspection = get_editable_inspection(inspection_id)
    for damage in inspection["damages"]:
        if damage["id"] == damage_id:
            damage["confirmed"] = payload.confirmed
            return damage
    fail(404, "damage_not_found", "Daño no encontrado.")


@app.post("/api/v1/inspections/{inspection_id}/confirm")
async def confirm(inspection_id: str, _payload: ConfirmInspection):
    inspection = get_inspection(inspection_id)
    if inspection["status"] == "confirmed":
        return inspection["report"]
    if inspection["status"] != "ready_for_review":
        fail(409, "inspection_incomplete", "Completa las cuatro ruedas y el vídeo.")
    token = token_urlsafe(24)
    inspection["status"] = "confirmed"
    inspection["report"] = {"pdf_url": None, "public_url": f"/r/{token}", "status": "confirmed"}
    reports[token] = {
        "vehicle": {key: inspection["vehicle"][key] for key in ("make", "model")},
        "tyres": [
            {
                "position": tyre["position"],
                "depth": {
                    key: tyre["depth"][key]
                    for key in ("inner_mm", "center_mm", "outer_mm", "min_mm", "status")
                },
            }
            for tyre in inspection["tyres"]
        ],
        "damages": [
            {key: damage[key] for key in ("part", "type", "severity", "description")}
            for damage in inspection["damages"] if damage["confirmed"]
        ],
    }
    return inspection["report"]


@app.get("/api/v1/reports/{token}")
async def get_report(token: str):
    if token not in reports:
        fail(404, "report_not_found", "Informe no encontrado.")
    return reports[token]
