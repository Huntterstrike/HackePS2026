"""Mapa de calor en la vista de la rueda: sale de los mm del pie de rey, no de la foto."""

from backend.app.inspections import tyre_view
from backend.app.rules import with_wear_map

PHOTOS = {"sidewall": {"id": "s"}, "tread": {"id": "t"}}
PHOTO_MAP = {  # lo que devuelve el worker: orientativo, baja fiabilidad
    "photo_id": "tread-1", "tyre_bbox": [0.2, 0.1, 0.6, 0.8], "rows": 4, "cols": 6,
    "values": [[0.3] * 6] * 4, "source": "photo", "confidence": "low",
    "photo_level": 0.3, "photo_level_mm": 6.1, "twi_at_surface": "no",
}


def done_job(result):
    return {"status": "done", "previous_code": None, "new_code": "205/55R16 91V", "matches": None,
            "error": None, "confidence": 0.95, "result": result}


def test_sin_mm_no_hay_mapa():
    tyre = tyre_view("di", done_job({"wear_map": PHOTO_MAP, "tread": {"warnings": []}}), None, PHOTOS)
    assert tyre["depth"] is None  # el mapa de la foto sola no se enseña


def test_con_mm_dictados_hay_mapa_y_patron():
    # R1 de la sala: bordes gastados (2,0 / 3,0 / 2,0 mm).
    manual = {"inner_mm": 2.0, "center_mm": 3.0, "outer_mm": 2.0, "source": "caliper_audio"}
    tyre = tyre_view("di", done_job({"wear_map": PHOTO_MAP, "tread": {"warnings": []}}), manual, PHOTOS)
    depth = tyre["depth"]
    assert depth["status"] == "replace" and depth["source"] == "caliper_audio"
    assert depth["wear_pattern"] == "both_edges"
    assert depth["wear_map"]["source"] == "caliper"
    assert depth["wear_map"]["tyre_bbox"] == PHOTO_MAP["tyre_bbox"]   # se pinta donde está la banda
    assert "photo_caliper_mismatch" in depth["wear_map"]["warnings"]   # la foto decía ~6 mm


def test_sin_trabajo_del_worker_tambien_hay_mapa():
    tyre = tyre_view("dd", None, {"inner_mm": 5.0, "center_mm": 5.0, "outer_mm": 5.0}, PHOTOS)
    assert tyre["depth"]["wear_pattern"] == "uniform"
    assert tyre["depth"]["wear_map"]["tyre_bbox"] == [0.0, 0.0, 1.0, 1.0]


def test_alarma_del_testigo_llega_a_los_avisos():
    tyre = tyre_view("di", done_job({"tread": {"received": True, "warnings": ["twi_at_surface"]}}), None, PHOTOS)
    assert "twi_at_surface" in tyre["warnings"]


def test_sin_ai_tyres_en_la_imagen_sale_la_profundidad_sin_mapa(monkeypatch):
    import sys

    monkeypatch.setitem(sys.modules, "ai.tyres.tread_ai", None)  # import → ImportError
    depth = with_wear_map({"inner_mm": 2.0, "center_mm": 3.0, "outer_mm": 2.0, "status": "replace"}, PHOTO_MAP)
    assert depth["status"] == "replace" and "wear_map" not in depth


def test_profundidad_incompleta_no_rompe():
    assert with_wear_map(None, PHOTO_MAP) is None
    assert with_wear_map({"inner_mm": None, "center_mm": 3.0, "outer_mm": 2.0}, None)["inner_mm"] is None
