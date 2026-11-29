"""Revisión automática: modo de revisión, vídeo de la banda → profundidad por paralaje y `video_auto`. Sin
Supabase (todo simulado); el vídeo es la banda 3D sintética de ai/tyres/tests/tread_synthetic.py."""

from copy import deepcopy
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

pytest.importorskip("cv2")

from ai.tyres.tests.tread_synthetic import TYRE_WIDTH_MM, write_video  # noqa: E402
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
              "estimate": {"method": "parallax", "confidence": 0.62, "confidence_label": "medium"}}
    depth = inspections.tyre_view("di", None, manual, PHOTOS)["depth"]
    assert depth["source"] == "video_auto" and depth["status"] == "replace"
    assert depth["estimate"]["confidence_label"] == "medium"
    assert depth["wear_map"]["values"] and depth["wear_pattern"] == "inner_edge"
    public = inspections.report_tyre({"code": "di", "depth": depth})["depth"]["estimate"]
    assert public == {"method": "parallax", "confidence_label": "medium"}


def test_mapa_del_video_conserva_las_franjas_sobre_el_fotograma():
    grid = [[0.9, 0.7, 0.5, 0.3, 0.2, 0.1], [0.8, 0.7, 0.5, 0.3, 0.2, 0.1],
            [0.9, 0.6, 0.5, 0.3, 0.2, 0.1], [0.6, 0.5, 0.4, 0.3, 0.2, 0.1]]
    overlay = {"frame": "straightened", "band": [0.05, 0.95], "inner_side": "right", "rows": 4,
               "grooves": [], "wear_grid": grid}
    manual = {"inner_mm": 2.4, "center_mm": 4.1, "outer_mm": 4.3, "source": "video_auto",
              "estimate": {"method": "parallax", "confidence_label": "medium", "overlay": overlay, "photo_id": "t"}}
    # Aunque el worker haya devuelto el mapa de la foto, manda el del vídeo.
    job = {"status": "done", "previous_code": None, "new_code": None, "matches": None, "error": None, "confidence": None,
           "result": {"wear_map": {"source": "photo", "values": [[0.0] * 6] * 4, "tyre_bbox": [0, 0, 1, 1]}}}
    wear_map = inspections.tyre_view("dd", job, manual, PHOTOS)["depth"]["wear_map"]
    assert wear_map["source"] == "video" and wear_map["inner_side"] == "right"
    assert wear_map["tyre_bbox"] == pytest.approx([0.05, 0.0, 0.9, 1.0])
    values = wear_map["values"]
    assert values[3][0] < values[0][0]  # la franja de abajo, menos gastada en el interior: se conserva
    # Las columnas siguen a los mm guardados (interior 2,4 mm más gastado que exterior 4,3 mm).
    assert all(row[0] > row[-1] for row in values)


def test_medida_del_neumatico_para_la_escala():
    row = {"id": "insp", "vehicle_id": "veh"}
    with patch.object(inspections, "db") as database, patch.object(inspections, "last_code") as last:
        query = database.return_value.table.return_value.select.return_value.eq.return_value.eq.return_value
        jobs = query.order.return_value.limit.return_value.execute.return_value
        jobs.data = [{"status": "done", "new_code": None, "result": {"spec": {"width_mm": 225}}}]
        assert inspections.tyre_width(row, "di") == (225.0, "sidewall")
        jobs.data = [{"status": "processing", "new_code": None, "result": None}]  # el flanco aún no está
        last.return_value = "195/65 R15 91H"
        assert inspections.tyre_width(row, "di") == (195.0, "previous_visit")
        last.return_value = None
        assert inspections.tyre_width(row, "di") == (None, None)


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
    monkeypatch.setattr(inspections, "tyre_width", lambda row, code: (TYRE_WIDTH_MM, "sidewall"))
    monkeypatch.setattr(inspections, "upload_bytes", lambda folder, name, content, kind: f"{folder}/{name}.jpg")
    monkeypatch.setattr(inspections, "store_photo",
                        lambda row, code, view, path: state["photos"].append((code, view, path)) or "photo-1")
    monkeypatch.setattr(inspections, "sign", lambda bucket, path, ttl=None: "https://firmada/" + path)
    monkeypatch.setattr(inspections, "fetch_bundle",
                        lambda inspection_id: {"jobs": [], "photos": [], "vehicle": None, "history": [], "workshop": None})
    return TestClient(main.app), state


def upload(client, path, mime):
    with open(path, "rb") as handle:
        return client.post("/api/v1/vehicles/1234ABC/tyres/di/tread-video", files={"file": ("banda", handle, mime)})


def test_video_de_la_banda_devuelve_y_guarda_la_profundidad(api, tmp_path):
    client, state = api
    # MediaRecorder sube WebM o MP4; el sintético es AVI y se envía como mp4 (OpenCV lo lee por el contenido).
    response = upload(client, write_video(tmp_path / "banda.avi", depths=(1.2, 2.0, 2.5)), "video/mp4")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["method"] == "parallax" and body["photo_id"] == "photo-1"
    assert body["inner_mm"] < body["center_mm"] <= body["outer_mm"] and body["status"] == "illegal"
    saved = state["row"]["depth_manual"]["di"]
    assert saved["source"] == "video_auto" and saved["estimate"]["scale"]["tyre_width_source"] == "sidewall"
    assert state["photos"][0][:2] == ("di", "tread")  # el mejor fotograma hace de foto de banda
    # Interior por debajo de 1,6 mm (umbral legal sin ficha): el fotograma queda como evidencia.
    assert [item["zone"] for item in state["row"]["tyre_evidence"]["di"]] == ["inner"]

    # Desgaste sobre el neumático: fotograma enderezado firmado y las ranuras con sus mm.
    assert body["frame_url"].startswith("https://firmada/1234ABC/insp/di/tread-video-")
    overlay = body["overlay"]
    assert overlay["inner_side"] == "left" and len(overlay["grooves"]) == 4 and len(overlay["wear_grid"]) == 4
    assert saved["estimate"]["overlay"] == overlay

    # «Siguiente» sin tocar los mm: el PATCH conserva la estimación.
    client.patch("/api/v1/vehicles/1234ABC/tyres/di", json={
        "depth": {key: body[key] for key in ("inner_mm", "center_mm", "outer_mm")}, "source": "video_auto"})
    assert state["row"]["depth_manual"]["di"]["estimate"]["method"] == "parallax"


def test_solo_girar_el_movil_es_422(api, tmp_path):
    client, state = api
    response = upload(client, write_video(tmp_path / "giro.avi", slide_mm=0.0, pan_rad=0.12), "video/mp4")
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "tread_not_measured" and "no_parallax" in error["warnings"]
    assert error["photo_id"] == "photo-1" and "di" not in state["row"]["depth_manual"]


def test_video_ilegible_es_422_con_avisos(api, tmp_path):
    client, _ = api
    bad = tmp_path / "roto.webm"
    bad.write_bytes(b"no es un video")
    response = upload(client, bad, "video/webm")
    assert response.status_code == 422 and response.json()["error"]["warnings"] == ["video_unreadable"]


def test_solo_video(api, tmp_path):
    client, _ = api
    image = tmp_path / "foto.jpg"
    image.write_bytes(b"\xff\xd8\xff")
    assert upload(client, image, "image/jpeg").status_code == 415
