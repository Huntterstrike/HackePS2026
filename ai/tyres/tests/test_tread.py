import pytest

from ai.tyres.tread import build_depth, measure_tread, tread_status, wear_map, wear_pattern


@pytest.mark.parametrize(
    "mm, status",
    [(1.2, "illegal"), (1.6, "replace"), (2.2, "replace"), (3.0, "plan"), (3.9, "plan"),
     (4.0, "ok"), (8.0, "ok"), (None, None)],
)
def test_semaforo_de_rodi(mm, status):
    assert tread_status(mm) == status


@pytest.mark.parametrize(
    "inner, center, outer, pattern",
    [
        (2.0, 3.0, 2.0, "both_edges"),   # neumático R1 de la sala: presión baja
        (5.0, 4.0, 5.0, "center"),
        (4.0, 4.3, 4.5, "uniform"),
        (2.0, 4.0, 4.5, "inner_edge"),
        (4.5, 4.0, 2.5, "outer_edge"),
    ],
)
def test_patron_de_desgaste(inner, center, outer, pattern):
    assert wear_pattern(inner, center, outer) == pattern


def test_wear_map_va_de_interior_a_exterior():
    grid = wear_map(2.0, 5.0, 8.0)
    assert grid["rows"] == 4 and grid["cols"] == 6 and len(grid["values"]) == 4
    row = grid["values"][0]
    assert row[0] == pytest.approx((8 - 2) / 6.4, abs=0.01)  # interior gastado
    assert row[-1] == 0.0                                     # exterior nuevo
    assert row == sorted(row, reverse=True)


def test_desde_fotos_no_se_inventa_ningun_numero(tmp_path):
    photo = tmp_path / "banda.jpg"
    photo.write_bytes(b"x")
    depth = measure_tread([photo])
    assert depth.inner_mm is None and depth.min_mm is None
    assert depth.warnings == ["depth_from_photo_not_available"]
    assert measure_tread([]).warnings == ["no_images"]


def test_profundidad_completa_r1():
    depth = build_depth(2.0, 3.0, 2.0, confidence=0.7, method="caliper")
    assert depth.min_mm == 2.0 and depth.status == "replace"
    assert depth.wear_pattern == "both_edges"
    assert depth.grade_row("R1")["center_mm"] == 3.0
