"""Revisión automática: modo de revisión, vídeo de la banda → mm y profundidad `video_auto`. Sin Supabase
ni Gemini (todo simulado); el vídeo es la banda sintética de ai/tyres/tests/test_tread_video.py."""

from copy import deepcopy

import pytest
from fastapi.testclient import TestClient

pytest.importorskip("cv2")

from ai.tyres import tread_video  # noqa: E402
from ai.tyres.tests.test_tread_video import gemini_reply, write_video  # noqa: E402
from backend import main  # noqa: E402
from backend.app import config, inspections  # noqa: E402

PHOTOS = {"sidewall": {"id": "s"}, "tread": {"id": "t"}}


def test_modo_de_revision_va_en_conditions_sin_migracion():
    row = {"conditions": {"wet": True, "review_mode": "automatic"}}
    assert inspections.review_mode(row) == "automatic"
    assert inspections.entry_conditions(row) == {"wet": True}  # el informe no lo ve
    assert inspections.review_mode({"conditions": None}) == "semi_manual"  # inspecciones de antes


def test_profundidad_del_video_lleva_su_estimacion_y_mapa():
    manual = {"inner_mm": 2.4, "center_mm": 4.1, "outer_mm": 4.3, "source": "video_auto",
              "estimate": {"method": "gemini+flash_profile", "confidence": 0.62, "confidence_label": "medium"}}
    depth = inspections.tyre_view("di", None, manual, PHOTOS)["depth"]
    assert depth["source"] == "video_auto" and depth["status"] == "replace"
    assert depth["estimate"]["confidence_label"] == "medium"
    assert depth["wear_map"]["values"] and depth["wear_pattern"] == "inner_edge"
    public = inspections.report_tyre({"code": "di", "depth": depth})["depth"]["estimate"]
    assert public == {"method": "gemini+flash_profile", "confidence_label": "medium"}


@pytest.fixture
def api(monkeypatch):
    """Inspección en memoria: `save` y las fotos no tocan Supabase."""
    state = {"row": {"id": "insp", "plate": "1234ABC", "status": "draft", "vehicle_id": None, "created_at": "",
                     "depth_manual": {}, "tyre_evidence": {}, "conditions": {"review_mode": "automatic"},
                     "video": None, "damages": [], "technician": None, "report_token": None},
             "photos": []}

    def save(row, **changes):
        state["row"] = {**deepcopy(row), **changes}
        return state["row"]

    monkeypatch.setattr(config, "REQUIRE_AUTH0", False)
    monkeypatch.setattr(inspections, "editable_inspection", lambda plate: state["row"])
    monkeypatch.setattr(inspections, "save", save)
    monkeypatch.setattr(inspections, "upload_bytes", lambda folder, name, content, kind: f"{folder}/{name}.jpg")
    monkeypatch.setattr(inspections, "store_photo",
                        lambda row, code, view, path: state["photos"].append((code, view, path)) or "photo-1")
    monkeypatch.setattr(inspections, "fetch_bundle",
                        lambda inspection_id: {"jobs": [], "photos": [], "vehicle": None, "history": [], "workshop": None})
    return TestClient(main.app), state


def upload(client, path, mime="video/x-msvideo"):
    with open(path, "rb") as handle:
        return client.post("/api/v1/vehicles/1234ABC/tyres/di/tread-video", files={"file": ("banda.avi", handle, mime)})


def test_video_de_la_banda_devuelve_y_guarda_los_mm(api, tmp_path, monkeypatch):
    client, state = api
    monkeypatch.setattr(tread_video, "ask_gemini", gemini_reply(left=0.0, center=5.8, right=7.0))  # interior ≈ 1,4 mm
    # MediaRecorder sube WebM o MP4; el sintético es AVI y se envía como mp4 (OpenCV lo lee por el contenido).
    response = upload(client, write_video(tmp_path / "banda.avi"), "video/mp4")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["inner_mm"] < body["center_mm"] < body["outer_mm"] and body["photo_id"] == "photo-1"
    assert body["method"] == "gemini+flash_profile" and body["confidence_label"] in ("low", "medium", "high")
    saved = state["row"]["depth_manual"]["di"]
    assert saved["source"] == "video_auto" and saved["estimate"]["photo_id"] == "photo-1"
    assert state["photos"][0][:2] == ("di", "tread")  # el mejor fotograma hace de foto de banda
    # Interior por debajo de 1,6 mm (umbral legal sin ficha): el fotograma queda como evidencia.
    assert [item["zone"] for item in state["row"]["tyre_evidence"]["di"]] == ["inner"]

    # «Siguiente» sin tocar los mm: el PATCH conserva la estimación.
    response = client.patch("/api/v1/vehicles/1234ABC/tyres/di", json={
        "depth": {key: body[key] for key in ("inner_mm", "center_mm", "outer_mm")}, "source": "video_auto"})
    assert state["row"]["depth_manual"]["di"]["estimate"]["method"] == "gemini+flash_profile"


def test_video_ilegible_es_422_con_avisos(api, tmp_path):
    client, _ = api
    bad = tmp_path / "roto.webm"
    bad.write_bytes(b"no es un video")
    response = upload(client, bad, "video/webm")
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "tread_not_measured"
    assert response.json()["error"]["warnings"] == ["video_unreadable"]


def test_solo_video(api, tmp_path):
    client, _ = api
    image = tmp_path / "foto.jpg"
    image.write_bytes(b"\xff\xd8\xff")
    assert upload(client, image, "image/jpeg").status_code == 415
