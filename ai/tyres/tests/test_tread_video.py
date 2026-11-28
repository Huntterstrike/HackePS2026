"""Profundidad desde el vídeo de la banda con flash, sin red: banda sintética y Gemini simulado.

La banda sintética imita lo que se ve con la linterna: tacos claros con textura y laminillas, cuatro
ranuras longitudinales más oscuras cuanto más profundas, la pared que asoma al inclinar el móvil y la
caída de luz del flash hacia los bordes."""

import numpy as np
import pytest

cv2 = pytest.importorskip("cv2")

from ai.tyres.tread_video import (  # noqa: E402
    _truth, flash_index, gemini_zones, measure_tread_video, measure_tread_video_bytes, orient_zones, tread_profile,
)

GROOVES = (0.18, 0.42, 0.58, 0.82)  # posición en la banda: izquierda, centro (2), derecha


def synthetic_tread(depths=(3.0, 6.0, 7.5), width=480, height=800, tilt=0.0, rotate=0.0, seed=0):
    """Fotograma BGR. `depths` = mm de las ranuras de la izquierda, el centro y la derecha de la imagen."""
    rng = np.random.default_rng(seed)
    image = np.full((height, width), 150.0)
    x0, x1 = int(0.1 * width), int(0.9 * width)
    band = x1 - x0
    image[:, :x0] = image[:, x1:] = 105.0                       # flanco liso a los lados
    for y in range(20, height, 70):                             # surcos transversales de los tacos
        image[y:y + 6, x0:x1] = 122.0
    image[:, x0:x1] += rng.normal(0, 6, (height, band))         # textura de la goma
    per_groove = (depths[0], depths[1], depths[1], depths[2])
    for x, depth in zip(GROOVES, per_groove):
        centre, half = x0 + int(x * band), int(0.03 * band)
        image[:, centre - half:centre + half] = 150.0 * (1 - 0.07 * depth) + rng.normal(0, 3, (height, 2 * half))
        wall = int(abs(tilt) * depth * 1.5)                     # pared que asoma al inclinar el móvil
        if wall:
            side = slice(centre + half, centre + half + wall) if tilt > 0 else slice(centre - half - wall, centre - half)
            image[:, side] = 150.0 * 0.45
    yy, xx = np.mgrid[0:height, 0:width]
    r2 = ((xx - width / 2) / width) ** 2 + ((yy - height / 2) / height) ** 2
    image *= 1.25 - 1.2 * r2                                    # caída de luz del flash
    if rotate:
        matrix = cv2.getRotationMatrix2D((width / 2, height / 2), rotate, 1.0)
        image = cv2.warpAffine(image, matrix, (width, height), borderMode=cv2.BORDER_REFLECT)
    return cv2.cvtColor(np.clip(image, 0, 255).astype(np.uint8), cv2.COLOR_GRAY2BGR)


def write_video(path, depths=(3.0, 6.0, 7.5), frames=30):
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), 15, (480, 800))
    for i in range(frames):
        writer.write(synthetic_tread(depths, tilt=np.sin(i / frames * 2 * np.pi) * 0.6, seed=i))
    writer.release()
    return path


def gemini_reply(left=3.2, center=5.8, right=7.0, **extra):
    return lambda frames: {"visible": True, "left_mm": left, "center_mm": center, "right_mm": right,
                           "twi_visible": True, "twi_flush": "no", "confidence": "medium", "notes": "", **extra}


def test_ranuras_mas_profundas_dan_mas_contraste():
    profile = tread_profile(synthetic_tread((3.0, 6.0, 7.5)))
    assert profile is not None and len(profile["grooves"]) >= 3
    left, center, right = profile["contrast"]
    assert left < center < right


@pytest.mark.parametrize("angle", [15, -20])
def test_ranuras_inclinadas_se_enderezan(angle):
    profile = tread_profile(synthetic_tread((3.0, 6.0, 7.5), rotate=angle))
    assert profile is not None and abs(abs(profile["rotation"]) - abs(angle)) <= 3
    left, center, right = profile["contrast"]
    assert left < right


def test_indice_de_varios_fotogramas_y_paralaje():
    profiles = [tread_profile(synthetic_tread((3.0, 6.0, 7.5), tilt=t, seed=i))
                for i, t in enumerate((-0.6, -0.3, 0.0, 0.3, 0.6))]
    flash = flash_index(profiles)
    assert flash["frames_with_grooves"] == 5
    assert flash["index"][0] < flash["index"][1] < flash["index"][2]
    assert flash["parallax"][2] > flash["parallax"][0]  # la ranura profunda cambia más de anchura
    assert flash_index(profiles[:2]) is None              # menos de 3 fotogramas útiles: no se mide


def test_video_con_gemini_y_flash(tmp_path):
    video = write_video(tmp_path / "banda.avi")
    result = measure_tread_video(video, "di", gemini_fn=gemini_reply())
    depth = result.depth
    assert result.estimate["method"] == "gemini+flash_profile"
    assert depth["inner_mm"] < depth["center_mm"] < depth["outer_mm"]  # izquierda: interior a la izquierda
    assert depth["min_mm"] == depth["inner_mm"] and depth["status"] in ("replace", "plan", "ok")
    assert 1.5 <= depth["inner_mm"] <= 4.5 and 5.5 <= depth["outer_mm"] <= 9.0
    assert 0 < result.estimate["confidence"] <= 1 and result.estimate["frames_used"] >= 3
    assert result.best_frame_jpeg()[:2] == b"\xff\xd8"  # se guarda como foto de la banda


def test_rueda_derecha_invierte_los_lados(tmp_path):
    video = write_video(tmp_path / "banda.avi")
    depth = measure_tread_video(video, "dd", gemini_fn=gemini_reply()).depth
    assert depth["inner_mm"] > depth["outer_mm"]  # derecha: el interior queda a la derecha de la imagen


def test_sin_gemini_usa_la_recta_y_avisa(tmp_path):
    video = write_video(tmp_path / "banda.avi")
    result = measure_tread_video(video, "di", use_gemini=False)
    assert result.estimate["method"] == "flash_profile_uncalibrated"
    assert "tread_video_uncalibrated" in result.warnings
    assert result.estimate["confidence"] <= 0.35 and result.estimate["confidence_label"] == "low"
    assert result.depth["inner_mm"] < result.depth["outer_mm"]


def test_gemini_caido_sigue_con_el_flash(tmp_path):
    def broken(frames):
        raise RuntimeError("sin red")

    result = measure_tread_video(write_video(tmp_path / "banda.avi"), "ti", gemini_fn=broken)
    assert result.depth is not None and "gemini_unavailable" in result.warnings
    assert result.estimate["gemini_status"] == "unavailable"


def test_testigo_a_ras_limita_la_zona_mas_gastada(tmp_path):
    video = write_video(tmp_path / "banda.avi")
    result = measure_tread_video(video, "di", gemini_fn=gemini_reply(left=2.4, twi_flush="yes"))
    assert result.depth["min_mm"] == 1.6 and result.depth["status"] == "replace"  # 1,6 aún es legal
    assert "twi_at_surface" in result.warnings


def test_video_ilegible_no_lanza():
    result = measure_tread_video_bytes(b"esto no es un video", "video/webm", "di", gemini_fn=gemini_reply())
    assert result.depth is None and result.warnings == ["video_unreadable"]


def test_respuesta_de_gemini_se_valida():
    assert gemini_zones({"visible": False}) is None
    assert gemini_zones(gemini_reply(right=15)(None)) is None
    assert gemini_zones(gemini_reply()(None))["mm"] == [3.2, 5.8, 7.0]
    assert gemini_zones(gemini_reply(confidence="altísima")(None))["confidence"] == "low"


def test_orientacion_y_rueda_desconocida():
    assert orient_zones([1, 2, 3], "front_left") == ([1, 2, 3], [])
    assert orient_zones([1, 2, 3], "td") == ([3, 2, 1], [])
    assert orient_zones([1, 2, 3], None) == ([1, 2, 3], ["tread_side_unknown"])


def test_medidas_de_calibracion_en_formato_depth_gt(tmp_path):
    csv = tmp_path / "gt.csv"
    csv.write_text("tyre,position,zone,depth_mm\nR1,A,exterior,2.0\nR1,A,centro,3.0\nR1,A,interior,2.1\n"
                   "R2,A,?,3.3\n", encoding="utf-8")
    assert _truth(csv) == {"R1": [2.1, 3.0, 2.0]}  # R2 no tiene las tres zonas
