"""Ficha del cliente (matrícula conocida) y revisión del flanco por el mecánico. Sin Supabase: todo simulado."""

from copy import deepcopy
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from backend import main
from backend.app import config, inspections
from backend.app.inspections import CreateInspection, report_tyre, vehicle_changes, vehicle_fields

CRACK = {"status": "warning", "findings": [{"type": "crack", "severity": "low", "description": "Cuarteado"}]}


def test_alta_con_nombre_telefono_modelo_y_preferencia():
    payload = CreateInspection(plate="1234ABC", owner_name="  Laura  ", owner_phone="+34 600  123 456",
                               model=" León ", owner_email="Laura@Example.com", threshold_mm=3)
    fields = vehicle_fields(payload)
    assert fields["owner_name"] == "Laura" and fields["owner_phone"] == "+34 600 123 456"
    assert fields["model"] == "León" and fields["owner_email"] == "laura@example.com"
    assert vehicle_changes(payload)["threshold_mm"] == 3


def test_ficha_conocida_lo_vacio_no_borra_pero_la_preferencia_si():
    # Sin preferencia en el formulario: no se toca la guardada.
    assert "threshold_mm" not in vehicle_changes(CreateInspection(plate="1234ABC", owner_name=""))
    assert "owner_name" not in vehicle_changes(CreateInspection(plate="1234ABC", owner_name=""))
    # El cliente vuelve al mínimo legal: null se guarda.
    assert vehicle_changes(CreateInspection(plate="1234ABC", threshold_mm=None)) == {"threshold_mm": None}


@pytest.mark.parametrize("field,value", [("owner_phone", "llámame"), ("threshold_mm", 1.0), ("threshold_mm", 12)])
def test_valores_no_validos(field, value):
    with pytest.raises(ValidationError):
        CreateInspection(plate="1234ABC", **{field: value})


def test_matricula_conocida_trae_la_ficha_y_la_ultima_visita():
    vehicle = {"plate": "1234ABC", "make": "SEAT", "model": "León", "color": "white", "year": 2019,
               "owner_email": "c@example.com", "owner_dni": "12345678Z", "owner_name": "Laura",
               "owner_phone": "600123456", "threshold_mm": "3.0"}
    visit = {"odometer_km": 45200, "created_at": "2026-05-12T09:30:00+00:00"}
    with patch.object(inspections, "db") as database:
        table = database.return_value.table
        table.side_effect = lambda name: MagicMock(**{
            "select.return_value.eq.return_value.limit.return_value.execute.return_value.data": [dict(vehicle)],
            "select.return_value.eq.return_value.eq.return_value.gte.return_value.order.return_value"
            ".limit.return_value.execute.return_value.data": [visit],
        })
        record = inspections.read_vehicle("1234 abc")
    assert record["owner_name"] == "Laura" and record["owner_phone"] == "600123456"
    assert record["threshold_mm"] == 3.0 and record["owner_dni_hint"] == "•••••678Z"
    assert record["last_visit"] == {"odometer_km": 45200, "date": "2026-05-12"}
    assert "owner_dni" not in record


def test_el_flanco_solo_llega_al_cliente_si_el_mecanico_lo_confirma():
    tyre = {"code": "di", "depth": None, "spec": {"raw_text": "205/55R16 91V"}, "sidewall_condition": CRACK}
    assert report_tyre({**tyre, "sidewall_review": None})["sidewall_condition"] is None
    assert report_tyre({**tyre, "sidewall_review": "dismissed"})["sidewall_condition"] is None
    confirmed = report_tyre({**tyre, "sidewall_review": "confirmed"})["sidewall_condition"]
    assert confirmed["status"] == "warning" and confirmed["findings"][0]["type"] == "crack"


def test_la_revision_del_flanco_no_sale_en_las_condiciones_del_informe():
    row = {"conditions": {"wet": True, "review_mode": "automatic", "sidewall_review": {"di": "confirmed"}}}
    assert inspections.entry_conditions(row) == {"wet": True}
    assert inspections.sidewall_reviews(row) == {"di": "confirmed"}
    assert inspections.sidewall_reviews({"conditions": None}) == {}


@pytest.fixture
def api(monkeypatch):
    """Inspección en memoria: `save` y la lectura del bundle no tocan Supabase."""
    state = {"row": {"id": "insp", "plate": "1234ABC", "status": "draft", "vehicle_id": None, "created_at": "",
                     "depth_manual": {}, "tyre_evidence": {}, "conditions": {"wet": True},
                     "video": None, "damages": [], "technician": None, "report_token": None}}

    def save(row, **changes):
        state["row"] = {**deepcopy(row), **changes}
        return state["row"]

    job = {"position": "front_left", "status": "done", "previous_code": None, "new_code": "205/55R16 91V",
           "matches": None, "error": None, "confidence": 0.95, "result": {"sidewall_condition": CRACK}}
    monkeypatch.setattr(config, "REQUIRE_AUTH0", False)
    monkeypatch.setattr(inspections, "editable_inspection", lambda plate: state["row"])
    monkeypatch.setattr(inspections, "save", save)
    monkeypatch.setattr(inspections, "fetch_bundle",
                        lambda inspection_id: {"jobs": [job], "photos": [], "vehicle": None, "history": []})
    return TestClient(main.app), state


def test_el_mecanico_confirma_o_descarta_el_flanco(api):
    client, state = api
    response = client.patch("/api/v1/vehicles/1234ABC/tyres/di/sidewall", json={"confirmed": True})
    assert response.status_code == 200, response.text
    assert response.json()["sidewall_review"] == "confirmed"
    assert state["row"]["conditions"] == {"wet": True, "sidewall_review": {"di": "confirmed"}}
    client.patch("/api/v1/vehicles/1234ABC/tyres/dd/sidewall", json={"confirmed": False})
    assert state["row"]["conditions"]["sidewall_review"] == {"di": "confirmed", "dd": "dismissed"}
    assert client.patch("/api/v1/vehicles/1234ABC/tyres/xx/sidewall", json={"confirmed": True}).status_code == 422


def test_la_ultima_visita_solo_cuenta_las_confirmadas():
    with patch.object(inspections, "db") as database:
        query = MagicMock()
        query.select.return_value.eq.return_value.limit.return_value.execute.return_value.data = [
            {"plate": "1234ABC", "owner_dni": None, "threshold_mm": None}]
        query.select.return_value.eq.return_value.eq.return_value.gte.return_value.order.return_value \
            .limit.return_value.execute.return_value.data = []
        database.return_value.table.return_value = query
        inspections.read_vehicle("1234ABC")
    query.select.return_value.eq.return_value.eq.assert_called_with("status", "confirmed")


def test_repetir_la_foto_del_flanco_olvida_la_revision_de_esa_rueda():
    row = {"id": "i1", "conditions": {"wet": True, "sidewall_review": {"di": "confirmed", "dd": "dismissed"}}}
    with patch.object(inspections, "save", side_effect=lambda r, **c: {**r, **c}) as save:
        row = inspections.forget_sidewall_review(row, "di")
        assert row["conditions"] == {"wet": True, "sidewall_review": {"dd": "dismissed"}}
        inspections.forget_sidewall_review(row, "ti")  # sin revisión: no escribe
    assert save.call_count == 1


def test_el_informe_del_cliente_lleva_la_matricula():
    row = {"id": "insp", "plate": "1234ABC", "country": None,
           "report": {"tyres": [], "damages": [], "pdf_path": "interno.pdf", "date": "2026-11-29"}}
    with patch.object(inspections, "db") as database:
        query = database.return_value.table.return_value.select.return_value.eq.return_value.limit.return_value
        query.execute.return_value.data = [row]
        report = inspections.get_report("tok")
    assert report["plate"] == "1234ABC" and report["country"] == "ES"
    assert "pdf_path" not in report and report["date"] == "2026-11-29"
