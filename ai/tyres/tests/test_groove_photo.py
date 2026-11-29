"""Profundidad de una ranura con su testigo de 1,6 mm (ai/tyres/groove_photo.py), solo OpenCV."""

from pathlib import Path

import numpy as np
import pytest

cv2 = pytest.importorskip("cv2")

from ai.tyres.groove_photo import (  # noqa: E402
    IDENTITY, apply_tyre_prior, depth_from_lines, fit_scale, frame_jpeg, measure_groove,
)

PHOTOS = Path(__file__).resolve().parents[3] / "data" / "raw" / "tyres" / "grooves"


def groove_image(patch_px=50, face_px=60, flipped=False, seed=0):
    """Ranura sintética vista de cerca: lado con la cara clara (lo que queda de dibujo), el canto, la cara del
    testigo (1,6 mm, con su marca redonda) y el fondo. `flipped`: foto desde el otro lado (cara del testigo
    arriba, fondo abajo)."""
    rng = np.random.default_rng(seed)
    image = np.full((800, 600), 110, np.float32)            # tacos
    image[:, 230:370] = 70                                    # paredes y fondo de la ranura
    edge = 400
    if not flipped:
        image[edge - patch_px:edge, 250:350] = 200            # cara clara
        image[edge:edge + face_px, 250:350] = 135             # cara del testigo
        cv2.circle(image, (300, edge + face_px // 2), 10, 95, 2)
        image[edge + face_px:, 250:350] = 55                  # fondo
    else:
        image[edge - face_px - patch_px:edge - face_px, 250:350] = 160  # pared hasta la superficie
        image[edge - face_px:edge, 250:350] = 205             # cara del testigo
        cv2.circle(image, (300, edge - face_px // 2), 10, 120, 2)
        image[edge:, 250:350] = 55                            # fondo
    image += rng.normal(0, 2.0, image.shape)
    return cv2.cvtColor(np.clip(image, 0, 255).astype(np.uint8), cv2.COLOR_GRAY2BGR)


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


@pytest.mark.parametrize("patch,face", [(50, 60), (30, 60), (90, 60)])
def test_mide_la_ranura_sintetica(patch, face):
    result = measure_groove(groove_image(patch, face), calibration=IDENTITY)
    expected = 1.6 * (patch + face) / face
    assert result["depth_mm"] == pytest.approx(expected, abs=0.4), result
    lines = result["lines"]
    assert lines["surface"] < lines["twi"] < lines["floor"]
    assert abs(lines["twi"] - 0.5) < 0.02                  # el canto, a media altura
    assert frame_jpeg(result["frame"])[:2] == b"\xff\xd8"


def test_foto_desde_el_otro_lado():
    result = measure_groove(groove_image(40, 60, flipped=True), calibration=IDENTITY)
    assert result["depth_mm"] == pytest.approx(1.6 * 100 / 60, abs=0.5), result
    assert result["lines"]["floor"] == pytest.approx(0.5, abs=0.02)  # el canto es el fondo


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
        assert result["depth_mm"] is not None, row["file"]
        assert abs(result["depth_mm"] - float(row["depth_mm"])) <= 1.5, (row["file"], result["depth_mm"])


def test_prior_de_la_rueda():
    readings = [
        {"groove": 1, "depth_mm": 5.2, "confidence": "high", "warnings": []},
        {"groove": 2, "depth_mm": 8.4, "confidence": "medium", "warnings": []},          # lejos: a 5,2 + 2
        {"groove": 3, "depth_mm": 6.2, "confidence": "medium", "warnings": ["surface_not_found"]},  # supuesta
        {"groove": 4, "depth_mm": 4.0, "confidence": "low", "warnings": []},             # dentro de ±2: igual
    ]
    out = apply_tyre_prior(readings)
    assert [r["depth_mm"] for r in out] == [5.2, 7.2, 5.2, 4.0]
    assert [bool(r.get("prior")) for r in out] == [False, True, True, False]
    assert out[1]["raw_depth_mm"] == 8.4 and readings[1]["depth_mm"] == 8.4  # no toca la entrada


def test_prior_sin_ninguna_ranura_fiable_no_cambia_nada():
    readings = [{"depth_mm": 8.0, "confidence": "low", "warnings": []}, {"depth_mm": 2.0, "confidence": "medium"}]
    assert [r["depth_mm"] for r in apply_tyre_prior(readings)] == [8.0, 2.0]
    # Las líneas que ha colocado el técnico cuentan como fiables.
    assert apply_tyre_prior([{"depth_mm": 3.0, "adjusted": True}, {"depth_mm": 7.5}])[1]["depth_mm"] == 5.0
