"""Revisión automática con la foto del testigo de cada ranura (POST …/groove-photo y PATCH con `photo_auto`).
Sin Supabase: todo simulado; la foto es la ranura sintética de ai/tyres/tests/test_groove_photo.py."""

from copy import deepcopy

import pytest
from fastapi.testclient import TestClient

cv2 = pytest.importorskip("cv2")

from ai.tyres.tests.test_groove_photo import groove_image  # noqa: E402
from backend import main  # noqa: E402
from backend.app import config, inspections  # noqa: E402


@pytest.fixture
def api(monkeypatch):
    state = {"row": {"id": "insp", "plate": "1234ABC", "status": "draft", "vehicle_id": None, "created_at": "",
                     "depth_manual": {}, "tyre_evidence": {}, "conditions": {}, "video": None, "damages": [],
                     "technician": None, "report_token": None},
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
    monkeypatch.setattr(inspections, "sign", lambda bucket, path, ttl=None: "https://firmada/" + path)
    monkeypatch.setattr(inspections, "fetch_bundle",
                        lambda inspection_id: {"jobs": [], "photos": [], "vehicle": None, "history": [], "workshop": None})
    return TestClient(main.app), state


def send(client, image, groove=1, mime="image/jpeg"):
    _, data = cv2.imencode(".jpg", image)
    return client.post("/api/v1/vehicles/1234ABC/tyres/di/groove-photo", data={"groove": str(groove)},
                       files={"file": ("ranura.jpg", data.tobytes(), mime)})


def test_foto_de_la_ranura_da_mm_y_lineas(api):
    client, state = api
    response = send(client, groove_image(50, 60))
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["depth_mm"] is not None and body["confidence"] in ("low", "medium", "high") and body["sigma_mm"] > 0
    assert {"surface", "twi", "floor"} <= set(body["lines"]) and body["lines"]["axis"] == "x"
    assert body["lines"]["surface"] < body["lines"]["twi"] < body["lines"]["floor"]
    assert body["frame_path"].startswith("1234ABC/insp/di/groove-1-")
    assert body["frame_url"] == "https://firmada/" + body["frame_path"]
    assert state["photos"] == [("di", "tread", body["frame_path"])]  # la primera ranura hace de foto de la banda
    send(client, groove_image(40, 60), groove=2)
    assert len(state["photos"]) == 1  # las demás no la sustituyen


def test_solo_fotos(api):
    client, _ = api
    response = client.post("/api/v1/vehicles/1234ABC/tyres/di/groove-photo", data={"groove": "1"},
                           files={"file": ("x.mp4", b"\x00\x00", "video/mp4")})
    assert response.status_code == 415


def test_guardar_la_rueda_con_las_ranuras(api):
    client, state = api
    readings = []
    for groove in (1, 2, 3):
        body = send(client, groove_image(50, 60), groove=groove).json()
        readings.append({"groove": groove, "depth_mm": body["depth_mm"], "lines": body["lines"],
                         "sigma_mm": body["sigma_mm"], "confidence": "medium" if groove == 3 else "high",
                         "frame_path": body["frame_path"]})
    depth = {"inner_mm": 1.2, "center_mm": 3.0, "outer_mm": 3.2}
    response = client.patch("/api/v1/vehicles/1234ABC/tyres/di",
                            json={"depth": depth, "source": "photo_auto", "grooves": readings})
    assert response.status_code == 200, response.text
    saved = state["row"]["depth_manual"]["di"]
    assert saved["source"] == "photo_auto" and saved["estimate"]["method"] == "twi_photo"
    assert saved["estimate"]["confidence_label"] == "medium"  # la de la ranura menos segura
    assert [g["groove"] for g in saved["estimate"]["grooves"]] == [1, 2, 3]
    # Interior por debajo de 1,6 mm: la foto de la primera ranura queda como evidencia.
    evidence = state["row"]["tyre_evidence"]["di"]
    assert [(item["zone"], item["image_path"]) for item in evidence] == [("inner", readings[0]["frame_path"])]
    # El mapa de calor sale de los mm, como en la revisión con pie de rey.
    tyre = response.json()
    assert tyre["depth"]["source"] == "photo_auto" and tyre["depth"]["wear_map"]["source"] == "caliper"


def test_no_se_aceptan_rutas_de_otra_rueda(api):
    client, _ = api
    response = client.patch("/api/v1/vehicles/1234ABC/tyres/di", json={
        "depth": {"inner_mm": 3, "center_mm": 3, "outer_mm": 3}, "source": "photo_auto",
        "grooves": [{"groove": 1, "depth_mm": 3, "frame_path": "OTRA/insp/di/groove-1-x.jpg"}]})
    assert response.status_code == 422 and response.json()["error"]["code"] == "invalid_grooves"
