"""Mapa de calor de la banda, sin red: respuestas de Gemini simuladas."""

import pytest

from ai.tyres.tread_ai import (
    anchor_wear_map, normalize_grid, orient, pattern_from_grid, wear_map_from_reply, zone_means,
)

# Bordes gastados y centro con dibujo (como R1 de la sala: 2,0 / 3,0 / 2,0 mm).
EDGES = [[0.8, 0.5, 0.2, 0.2, 0.5, 0.8]] * 4
# Solo gastada la izquierda de la imagen.
LEFT_WORN = [[0.9, 0.8, 0.3, 0.2, 0.1, 0.1]] * 4


def reply(grid, **extra):
    return {"visible": True, "tread_box_2d": [100, 200, 900, 800], "wear": grid,
            "twi_at_surface": "no", "notes": "Bordes más gastados", **extra}


def test_rejilla_se_ajusta_a_4x6_y_0_1():
    grid = normalize_grid([[1.5, -0.2, 0.5], [0.3, 0.3, 0.3]])
    assert len(grid) == 4 and all(len(row) == 6 for row in grid)
    assert all(0.0 <= v <= 1.0 for row in grid for v in row)
    assert normalize_grid([]) is None and normalize_grid("nada") is None


def test_orientacion_de_interior_a_exterior():
    # Rueda izquierda: la izquierda de la foto es el interior → sin girar.
    left, how = orient(LEFT_WORN, "front_left")
    assert left[0][0] == 0.9 and how == "image_left_is_inner"
    # Rueda derecha: la izquierda de la foto es el exterior → se da la vuelta.
    right, how = orient(LEFT_WORN, "rear_right")
    assert right[0][0] == 0.1 and right[0][-1] == 0.9 and how == "image_right_is_inner"


def test_el_lado_que_dice_la_foto_manda_sobre_la_posicion():
    # Trasera derecha fotografiada desde detrás: la llanta queda a la derecha, el interior a la izquierda.
    grid, how = orient(LEFT_WORN, "rear_right", "left")
    assert grid[0][0] == 0.9 and how == "image_left_is_inner"
    grid, how = orient(LEFT_WORN, "front_left", "right")
    assert grid[0][0] == 0.1 and how == "image_right_is_inner"
    # La foto no lo sabe: regla por posición; sin posición tampoco, lado desconocido.
    assert orient(LEFT_WORN, "front_left", "unknown")[1] == "image_left_is_inner"
    assert orient(LEFT_WORN, None, None)[1] == "unknown_side"


def test_el_mapa_dice_de_donde_sale_el_lado():
    photo, warnings = wear_map_from_reply(reply(LEFT_WORN, inner_side="right"), "front_left", "t")
    assert photo["inner_side"] == "right" and photo["inner_side_source"] == "photo"
    assert photo["values"][0][0] == 0.1 and "tread_side_unknown" not in warnings
    assert photo["photo_wear_pattern"] == "outer_edge"  # lo gastado (izquierda de la foto) es el exterior
    by_rule, _ = wear_map_from_reply(reply(LEFT_WORN, inner_side="unknown"), "front_right", "t")
    assert by_rule["inner_side"] == "right" and by_rule["inner_side_source"] == "position"
    # Sin posición pero con el lado en la foto: hay patrón; sin ninguno de los dos, no.
    only_photo, warnings = wear_map_from_reply(reply(LEFT_WORN, inner_side="left"), None, "t")
    assert only_photo["photo_wear_pattern"] == "inner_edge" and warnings == []
    unknown, warnings = wear_map_from_reply(reply(LEFT_WORN), None, "t")
    assert unknown["inner_side"] is None and unknown["inner_side_source"] is None
    assert unknown["photo_wear_pattern"] is None and warnings == ["tread_side_unknown"]
    # El mapa final con los mm conserva el lado para pintarlo sobre la foto.
    assert anchor_wear_map(photo, 2.0, 3.0, 2.0)["inner_side"] == "right"


def test_patron_desde_la_foto():
    assert pattern_from_grid(EDGES, "front_left") == "both_edges"
    assert pattern_from_grid(orient(LEFT_WORN, "front_left")[0], "front_left") == "inner_edge"
    assert pattern_from_grid(orient(LEFT_WORN, "front_right")[0], "front_right") == "outer_edge"
    assert pattern_from_grid(EDGES, None) is None  # sin saber el lado no se dice nada


def test_mapa_completo_y_alarma_del_testigo():
    wear_map, warnings = wear_map_from_reply(reply(EDGES, twi_at_surface="yes"), "front_left", "tread-abc")
    assert wear_map["rows"] == 4 and wear_map["cols"] == 6 and wear_map["photo_id"] == "tread-abc"
    assert wear_map["tyre_bbox"] == [0.2, 0.1, 0.6, 0.8]
    assert wear_map["photo_wear_pattern"] == "both_edges"   # solo pista: baja fiabilidad
    assert wear_map["confidence"] == "low"
    assert wear_map["photo_level"] == 0.5 and wear_map["photo_level_mm"] == 4.8
    assert "twi_at_surface" in warnings


def test_foto_sin_banda():
    wear_map, warnings = wear_map_from_reply({"visible": False, "tread_box_2d": [], "wear": [],
                                              "twi_at_surface": "unknown", "notes": ""}, "front_left", None)
    assert wear_map is None and warnings == ["tread_not_visible"]


PHOTO_ROWS = [[0.6, 0.4, 0.3, 0.3, 0.4, 0.7], [0.8, 0.6, 0.3, 0.3, 0.5, 0.9]]


def test_ajuste_con_los_mm_dictados():
    # R1 de la sala: 2,0 / 3,0 / 2,0 mm. Por defecto, los valores salen solo del pie de rey.
    photo_map, _ = wear_map_from_reply(reply(PHOTO_ROWS), "front_left", "t")
    anchored = anchor_wear_map(photo_map, inner_mm=2.0, center_mm=3.0, outer_mm=2.0)
    assert anchored["source"] == "caliper" and anchored["confidence"] == "high"
    assert anchored["wear_pattern"] == "both_edges"
    assert anchored["tyre_bbox"] == photo_map["tyre_bbox"]      # se pinta donde está la banda
    inner, center, outer = zone_means(anchored["values"])
    assert inner == pytest.approx((8 - 2.0) / 6.4, abs=0.06)   # columnas de interior ≈ 2 mm
    assert center < inner and center < outer
    assert anchored["values"][0] == anchored["values"][3]       # sin el ruido de filas de la foto


def test_ajuste_conservando_la_variacion_de_la_foto():
    photo_map, _ = wear_map_from_reply(reply(PHOTO_ROWS), "front_left", "t")
    anchored = anchor_wear_map(photo_map, 2.0, 3.0, 2.0, keep_photo_variation=True)
    assert anchored["source"] == "photo+caliper"
    # La segunda fila de la foto (filas 2–3 tras pasar a 4) sigue más gastada que la primera.
    assert anchored["values"][2][0] > anchored["values"][0][0]


def test_aviso_si_la_foto_y_el_pie_de_rey_no_cuadran():
    nueva_en_foto, _ = wear_map_from_reply(reply([[0.05] * 6] * 4), "front_left", "t")  # ~7,7 mm
    assert "photo_caliper_mismatch" in anchor_wear_map(nueva_en_foto, 2.0, 2.5, 2.0)["warnings"]
    assert anchor_wear_map(nueva_en_foto, 7.0, 7.5, 7.0)["warnings"] == []


def test_ajuste_sin_mapa_de_la_foto():
    anchored = anchor_wear_map(None, 4.0, 5.0, 4.0)
    assert anchored["source"] == "caliper" and len(anchored["values"]) == 4
