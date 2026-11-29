"""Profundidad de una ranura con su testigo de 1,6 mm (ai/tyres/groove_photo.py), solo OpenCV."""

from pathlib import Path

import numpy as np
import pytest

cv2 = pytest.importorskip("cv2")

from ai.tyres.groove_photo import (  # noqa: E402
    FACE_SHARE, IDENTITY, apply_tyre_prior, depth_from_lines, fit_scale, frame_jpeg, measure_groove,
)

PHOTOS = Path(__file__).resolve().parents[3] / "data" / "raw" / "tyres" / "grooves"


def groove_image(wall_px=50, twi_px=30, flipped=False, seed=0):
    """Ranura sintética vista de lado, como en la foto etiquetada: la pared de la ranura se ve de lado y las tres
    líneas van a lo largo de la ranura (verticales en la foto):

        taco │ pared (rojo → azul) │ testigo, base a twi_px (azul → verde) │ fondo

    De la base (verde) al canto del testigo (azul) hay 1,6 mm; de la base al borde superior (rojo), la
    profundidad: 1,6 × (wall_px + twi_px) / twi_px. El testigo cruza la ranura más abajo (canto horizontal en
    y = 400). `flipped`: la misma foto en espejo (la pared que se ve, a la derecha)."""
    rng = np.random.default_rng(seed)
    image = np.full((800, 600), 150, np.float32)        # taco
    edge = 300                                            # canto del testigo (azul)
    top, base = edge - wall_px, edge + twi_px             # borde superior (rojo) y nivel base (verde)
    image[:, top:edge] = 70                                # pared de la ranura, en sombra
    image[:, edge:base] = 70
    image[:, base:base + 120] = 115                       # fondo de la ranura
    image[:, base + 120:] = 150                           # taco del otro lado
    # Testigo: de verde a azul hay 1,6 mm, siempre un 34 % de su ancho (FACE_SHARE), como en las fotos reales.
    twi_width = int(round(twi_px / FACE_SHARE))
    image[392:520, edge:edge + twi_width] = 200           # su cara de arriba, clara…
    image[400:520, edge:edge + twi_width] = 95            # …y su cara (el canto, horizontal en y = 400)
    image += rng.normal(0, 2.0, image.shape)
    image = np.clip(image, 0, 255).astype(np.uint8)
    if flipped:
        image = image[:, ::-1].copy()
    return cv2.cvtColor(image, cv2.COLOR_GRAY2BGR)


def test_formula_del_testigo():
    assert depth_from_lines(100, 150, 200, scale=1.0) == 3.2      # caras iguales: 1,6 + 1,6
    assert depth_from_lines(0.40, 0.46, 0.52, scale=1.0) == 3.2   # también en fracciones de la foto
    assert depth_from_lines(100, 150, 200, scale=2.0) == 4.8      # k corrige el ángulo de la foto
    assert depth_from_lines(100, 190, 200, scale=1.0) == 8.5      # prior: nunca más de 8,5 mm
    assert depth_from_lines(130, 125, 200, scale=2.9) == 1.3      # superficie por debajo del testigo: < 1,6 mm
    assert depth_from_lines(160, 125, 200, scale=2.9) == 1.0      # prior: nunca menos de 1 mm
    assert depth_from_lines(100, 200, 200, scale=1.0) is None     # sin cara del testigo no hay regla


def test_ajuste_de_k():
    fit = fit_scale([0.5, 1.0], [1.6 * (1 + 2.5 * 0.5), 1.6 * (1 + 2.5 * 1.0)])
    assert fit["scale"] == pytest.approx(2.5) and fit["mae_mm"] < 0.01


@pytest.mark.parametrize("wall,twi", [(50, 30), (30, 30), (90, 30)])
def test_mide_la_ranura_sintetica(wall, twi):
    result = measure_groove(groove_image(wall, twi), calibration=IDENTITY)
    expected = 1.6 * (wall + twi) / twi
    assert result["depth_mm"] == pytest.approx(min(expected, 8.5), abs=0.5), result
    lines = result["lines"]
    assert lines["axis"] == "x" and lines["surface"] < lines["twi"] < lines["floor"]
    assert lines["twi"] == pytest.approx(300 / 600, abs=0.01)  # el canto del testigo, donde está
    assert lines["twi_y"] == pytest.approx(400 / 800, abs=0.02)
    assert frame_jpeg(result["frame"])[:2] == bytes([0xFF, 0xD8])


def test_la_pared_a_la_derecha_da_lo_mismo():
    result = measure_groove(groove_image(50, 30, flipped=True), calibration=IDENTITY)
    assert result["depth_mm"] == pytest.approx(1.6 * 80 / 30, abs=0.5), result
    lines = result["lines"]
    assert lines["surface"] > lines["twi"] > lines["floor"]  # en espejo: rojo a la derecha


def test_foto_invalida_no_lanza():
    result = measure_groove(b"no es una foto")
    assert result["depth_mm"] is None and result["warnings"] == ["invalid_image"]


@pytest.mark.skipif(not (PHOTOS / "labels.csv").exists(), reason="fotos reales en data/raw (no se suben)")
def test_fotos_reales_dan_algo_cerca_de_lo_medido():
    import csv

    with (PHOTOS / "labels.csv").open(encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    for row in rows:
        result = measure_groove(PHOTOS / row["file"])
        assert result["depth_mm"] is not None and 1.0 <= result["depth_mm"] <= 8.5, row["file"]
    # La foto que está etiquetada (N1_g3, 5,0 mm): las líneas donde las puso el técnico, y cerca de lo medido.
    result = measure_groove(PHOTOS / "N1_g3.webp")
    assert abs(result["depth_mm"] - 5.0) <= 1.0, result["depth_mm"]


def test_prior_de_la_rueda_pondera_por_lo_segura_que_es_cada_foto():
    readings = [
        {"groove": 1, "depth_mm": 5.0, "sigma_mm": 0.3},   # segura: casi no se mueve
        {"groove": 2, "depth_mm": 7.6, "sigma_mm": 2.0},   # insegura: se acerca a la media de la rueda
        {"groove": 3, "depth_mm": None},                    # sin medida: la media de la rueda
    ]
    out = apply_tyre_prior(readings)
    assert abs(out[0]["depth_mm"] - 5.0) <= 0.3 and not out[0].get("prior")
    assert 5.0 <= out[1]["depth_mm"] <= 6.0 and out[1]["prior"] and out[1]["raw_depth_mm"] == 7.6
    assert abs(out[2]["depth_mm"] - out[0]["depth_mm"]) <= 0.5 and out[2]["prior"]
    assert readings[1]["depth_mm"] == 7.6  # no toca la entrada


def test_prior_rango_y_ventana():
    out = apply_tyre_prior([{"depth_mm": 9.5, "sigma_mm": 0.2}])  # una sola ranura: solo el rango
    assert out[0]["depth_mm"] == 8.5
    out = apply_tyre_prior([{"depth_mm": 3.0, "sigma_mm": 0.1}, {"depth_mm": 3.0, "sigma_mm": 0.1},
                            {"depth_mm": 8.0, "sigma_mm": 0.1}])
    mean = (3.0 + 3.0 + 8.0) / 3
    assert all(abs(r["depth_mm"] - mean) <= 2.05 for r in out)  # nunca a más de ±2 mm de la rueda (redondeo a 0,1)


def test_incertidumbre():
    from ai.tyres.groove_photo import confidence_of, sigma_mm

    near = sigma_mm(5.0, face_px=10, wall_px=21, edge_sd_px=1.5, warnings=[])
    far = sigma_mm(5.0, face_px=40, wall_px=85, edge_sd_px=1.5, warnings=[])
    assert near > far  # pocos px entre la base y el canto: más error
    assert sigma_mm(5.0, 40, 85, 1.5, ["surface_not_found"]) == 3.75  # línea supuesta: todo el rango
    assert (confidence_of(0.5), confidence_of(1.2), confidence_of(2.0)) == ("high", "medium", "low")
