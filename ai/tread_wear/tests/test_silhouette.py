"""Medidor de silueta con fotos sintéticas (trazado de rayos de una 205/55 R16, `silsynth.render`).

Cada render tarda ~15 s: se prueban pocos casos. Lo que de verdad valida el método son las ruedas medidas con
profundímetro (`python -m ai.tread_wear.silhouette --input … --truth …`).
"""

import numpy as np
import pytest

from ai.tread_wear.silhouette import measure_silhouette
from ai.tread_wear.silsynth import render


@pytest.fixture(scope="module")
def photo():
    return render([5.0, 3.0, 6.0, 4.0], target=1)


def test_aligned_groove_within_quarter_mm(photo):
    image, truth = photo
    result = measure_silhouette(image)
    assert result["warnings"] == []
    assert abs(result["depth_mm"] - truth) < 0.25


def test_stable_under_crop_rotation_and_shift(photo):
    image, truth = photo
    h, w = image.shape[:2]
    variants = [image[h // 10:-h // 10, w // 10:-w // 10],            # recorte del 20 %
                image[:, w // 10:],                                    # encuadre movido
                np.ascontiguousarray(np.rot90(image, 1))]              # móvil girado 90°
    values = [measure_silhouette(v)["depth_mm"] for v in variants]
    assert all(v is not None and abs(v - truth) < 0.25 for v in values), values


def test_coin_in_front_is_flagged():
    # Con el móvil algo por encima, una moneda 15 mm por delante del punto tangente apoya por debajo del contorno.
    # A la altura exacta de la rueda no se nota (la base baja 0,4 mm) y la escala sale un 5 % grande.
    image, _ = render([5.0, 3.0, 6.0, 4.0], target=1, coin_dx=-15, h=40)
    assert "coin_in_front" in measure_silhouette(image)["warnings"]


def test_without_card_gives_no_reading():
    image, _ = render([5.0, 3.0, 6.0, 4.0], target=1, card=60)
    assert measure_silhouette(image)["depth_mm"] is None
