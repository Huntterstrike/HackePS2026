"""Profundidad desde el vídeo de la banda por paralaje (solo OpenCV), con una banda 3D sintética: ranuras de
3,0 / 5,5 / 7,0 mm vistas por una cámara que se desliza (ver tread_synthetic.py)."""

import cv2
import numpy as np
import pytest

from ai.tyres.tests.tread_synthetic import TYRE_WIDTH_MM, render, write_video
from ai.tyres.tread_video import (
    fit_calibration, measure_tread_video, measure_tread_video_bytes, orient_zones, read_truth, tread_profile,
)

TRUE = (3.0, 5.5, 7.0)  # izquierda, centro y derecha de la imagen


@pytest.fixture(scope="module")
def videos(tmp_path_factory):
    folder = tmp_path_factory.mktemp("videos")
    return {
        "along": write_video(folder / "along.avi"),                            # desliza a lo largo de la banda
        "across": write_video(folder / "across.avi", across=True),            # desliza a lo ancho
        "pan": write_video(folder / "pan.avi", slide_mm=0.0, pan_rad=0.12),   # solo gira: sin paralaje
        "still": write_video(folder / "still.avi", slide_mm=0.0),             # quieto
        "worn": write_video(folder / "worn.avi", depths=(1.2, 2.0, 2.5)),
        # Protocolo nuevo: móvil en horizontal, deslizándolo de lado a lado.
        "landscape": write_video(folder / "landscape.avi", across=True, slide_mm=35.0, size=(960, 540)),
    }


def zones(result):
    return [result.depth[key] for key in ("inner_mm", "center_mm", "outer_mm")]


def test_perfil_encuentra_banda_y_ranuras():
    profile = tread_profile(cv2.cvtColor(render(), cv2.COLOR_BGR2GRAY))
    assert len(profile["grooves"]) == 4 and profile["edges_visible"]
    assert abs(profile["rotation"]) <= 1
    assert abs((profile["band"][1] - profile["band"][0]) - 443) <= 15  # 160 mm a 260 mm de la cámara


def test_perfil_endereza_ranuras_inclinadas():
    frame = cv2.cvtColor(render(), cv2.COLOR_BGR2GRAY)
    tilted = cv2.warpAffine(frame, cv2.getRotationMatrix2D((270, 480), 12, 1.0), (540, 960), borderMode=cv2.BORDER_REFLECT)
    assert abs(abs(tread_profile(tilted)["rotation"]) - 12) <= 1.5


@pytest.mark.parametrize("name", ["along", "across"])
def test_mm_por_paralaje(videos, name):
    result = measure_tread_video(videos[name], "di", tyre_width_mm=TYRE_WIDTH_MM)
    assert result.estimate["method"] == "parallax" and not result.warnings
    measured = zones(result)
    assert measured[0] < measured[1] < measured[2]
    assert all(abs(m - t) <= 1.0 for m, t in zip(measured, TRUE)), measured
    assert result.estimate["confidence_label"] in ("medium", "high") and result.estimate["pairs_used"] >= 5
    assert result.best_frame_jpeg()[:2] == b"\xff\xd8"  # se guarda como foto de la banda


def test_rueda_gastada(videos):
    result = measure_tread_video(videos["worn"], "di", tyre_width_mm=TYRE_WIDTH_MM)
    assert all(abs(m - t) <= 0.6 for m, t in zip(zones(result), (1.2, 2.0, 2.5)))
    assert result.depth["status"] == "illegal"


def test_rueda_derecha_invierte_los_lados(videos):
    result = measure_tread_video(videos["along"], "dd", tyre_width_mm=TYRE_WIDTH_MM)
    assert result.depth["inner_mm"] > result.depth["outer_mm"]  # derecha: el interior a la derecha de la imagen


def test_solo_girar_no_da_paralaje(videos):
    result = measure_tread_video(videos["pan"], "di", tyre_width_mm=TYRE_WIDTH_MM)
    assert result.depth is None and "no_parallax" in result.warnings


def test_sin_moverse_no_se_mide(videos):
    result = measure_tread_video(videos["still"], "di", tyre_width_mm=TYRE_WIDTH_MM)
    assert result.depth is None and result.warnings == ["too_little_motion"]


def test_sin_medida_del_neumatico_supone_205_y_avisa(videos):
    result = measure_tread_video(videos["along"], "di")
    assert "tyre_width_assumed" in result.warnings and result.estimate["scale"]["tyre_width_mm"] == 205
    assert result.depth is not None


def test_calibracion_se_aplica(videos):
    plain = measure_tread_video(videos["along"], "di", tyre_width_mm=TYRE_WIDTH_MM)
    scaled = measure_tread_video(videos["along"], "di", tyre_width_mm=TYRE_WIDTH_MM,
                                 calibration={"scale": 1.1, "offset_mm": 0.2, "calibrated": True})
    assert scaled.depth["outer_mm"] == pytest.approx(plain.estimate["raw_mm"][2] * 1.1 + 0.2, abs=0.06)


def test_video_ilegible_no_lanza():
    result = measure_tread_video_bytes(b"esto no es un video", "video/webm", "di")
    assert result.depth is None and result.warnings == ["video_unreadable"]


def test_orientacion_y_rueda_desconocida():
    # Delanteras desde delante, traseras desde detrás: el interior a la izquierda en di y td.
    assert orient_zones([1, 2, 3], "front_left") == ([1, 2, 3], [])
    assert orient_zones([1, 2, 3], "dd") == ([3, 2, 1], [])
    assert orient_zones([1, 2, 3], "td") == ([1, 2, 3], [])
    assert orient_zones([1, 2, 3], "ti") == ([3, 2, 1], [])
    assert orient_zones([1, 2, 3], None) == ([1, 2, 3], ["tread_side_unknown"])


def test_movil_en_horizontal_de_lado_a_lado(videos):
    result = measure_tread_video(videos["landscape"], "di", tyre_width_mm=TYRE_WIDTH_MM)
    assert result.depth is not None, result.warnings
    assert all(abs(m - t) <= 1.0 for m, t in zip(zones(result), TRUE)), zones(result)


def test_overlay_pinta_las_ranuras_sobre_el_fotograma(videos):
    result = measure_tread_video(videos["along"], "di", tyre_width_mm=TYRE_WIDTH_MM)
    overlay = result.estimate["overlay"]
    assert overlay["frame"] == "straightened" and overlay["inner_side"] == "left"
    grooves = overlay["grooves"]
    assert len(grooves) == 4 and [g["x"] for g in grooves] == sorted(g["x"] for g in grooves)
    # La banda (160 mm) ocupa el recorte menos el 5 % de margen a cada lado; ranuras a ±17 y ±50 mm.
    x0, x1 = overlay["band"]
    for groove, mm in zip(grooves, (-50.0, -17.0, 17.0, 50.0)):
        expected = x0 + (mm + 80.0) / 160.0 * (x1 - x0)
        assert abs(groove["x"] - expected) <= 0.03, (groove["x"], expected)
    assert [g["zone"] for g in grooves] == ["inner", "center", "center", "outer"]
    for groove, true_mm in zip(grooves, (3.0, 5.5, 5.5, 7.0)):
        assert abs(groove["mm"] - true_mm) <= 1.0
        measured = [s for s in groove["strips"] if s is not None]
        assert len(measured) >= 3 and all(abs(s - true_mm) <= 1.5 for s in measured), groove["strips"]
    grid = overlay["wear_grid"]
    assert len(grid) == 4 and all(len(row) == 6 for row in grid)
    assert all(row[0] > row[-1] for row in grid)  # interior (3 mm) más gastado que el exterior (7 mm)
    frame = result.overlay_frame
    assert frame is not None and frame.shape[1] < frame.shape[0]  # recortado a la banda (vídeo vertical)
    assert result.best_frame_jpeg()[:2] == b"\xff\xd8"


def test_overlay_en_rueda_derecha_tiene_el_interior_a_la_derecha(videos):
    overlay = measure_tread_video(videos["along"], "dd", tyre_width_mm=TYRE_WIDTH_MM).estimate["overlay"]
    assert overlay["inner_side"] == "right"
    assert [g["zone"] for g in overlay["grooves"]] == ["outer", "center", "center", "inner"]
    assert all(row[0] < row[-1] for row in overlay["wear_grid"])  # interior (7 mm, derecha) menos gastado


def test_medidas_del_dataset(tmp_path):
    simple = tmp_path / "medidas.csv"
    simple.write_text("id,width_mm,inner_mm,center_mm,outer_mm\nR1,205,2.1,3,\"2,2\"\nR2,,6.8,7.1,6.9\nR3,195,,,\n",
                      encoding="utf-8")
    assert read_truth(simple) == {"R1": {"mm": [2.1, 3.0, 2.2], "width_mm": 205.0},
                                  "R2": {"mm": [6.8, 7.1, 6.9], "width_mm": None}}  # R3 sin medir
    zones_csv = tmp_path / "gt.csv"
    zones_csv.write_text("tyre,position,zone,depth_mm\nR1,A,exterior,2.0\nR1,A,centro,3.0\nR1,A,interior,2.1\n",
                         encoding="utf-8")
    assert read_truth(zones_csv)["R1"]["mm"] == [2.1, 3.0, 2.0]


def test_ajuste_de_la_recta():
    raw = [1.0, 2.0, 3.0, 4.0, 5.0, 6.0]
    fit = fit_calibration(raw, [1.2 * x + 0.3 for x in raw])
    assert fit["scale"] == pytest.approx(1.2) and fit["offset_mm"] == pytest.approx(0.3) and fit["mae_mm"] < 0.01
    few = fit_calibration([2.0, 4.0], [2.2, 4.4])  # pocas zonas: solo escala
    assert few["scale"] == pytest.approx(1.1) and few["offset_mm"] == 0.0
