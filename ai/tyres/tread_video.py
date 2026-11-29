"""Profundidad del dibujo (interior, centro y exterior) desde un vídeo de la banda, solo con OpenCV.

Revisión automática: el operario graba la banda con la linterna encendida y DESLIZA el móvil 5–10 cm a lo
largo de la banda, sin girarlo. No hay IA: es geometría del movimiento (paralaje), como un par estéreo
hecho con una sola cámara que se mueve.

Por qué funciona: al desplazar la cámara B mm, cada punto se mueve en la imagen en proporción inversa a
su distancia. El fondo de una ranura está d mm más lejos que la superficie de los tacos, así que se mueve
un poco menos:

    tacos: D_s = f·B / Z        fondo: D_b = f·B / (Z + d)        →        d = Z · (D_s − D_b) / D_b

Cada ranura se compara con los tacos de su misma fila, a los dos lados, así que la curvatura del
neumático y la inclinación del móvil se cancelan. La distancia Z sale del ancho de la banda en la imagen
y su ancho real (≈ 78 % de la medida del neumático: 205 mm → 160 mm), con la focal típica de la cámara
principal de un móvil. La recta de `calibrate` corrige la focal real y lo que el flujo óptico se quede
corto.

Pasos:
1. Fotogramas en gris a ~960 px; se descartan los movidos (varianza del laplaciano, idea tomada de
   github.com/Ishan-Bhargava/nsd_tbr_depth) y se sigue el desplazamiento global con correlación de fase
   para emparejar fotogramas que se han movido entre 18 y 90 px.
2. Ranuras: se quita la caída de luz de la linterna, se enderezan las ranuras longitudinales y en el
   perfil transversal (mediana por filas) cada valle es una ranura; la zona con textura es la banda.
3. En cada par, flujo óptico denso (DIS). Por ranura y franja de filas: flujo del centro de la ranura
   frente al de los tacos de los dos lados → d. Mediana por ranura, por zona (tercio de la banda) y entre
   pares; la dispersión entre pares da la confianza.

Lo que necesita el vídeo: la linterna (el fondo de la ranura tiene que tener luz y textura que seguir), la
banda entera en el encuadre de lado a lado (escala) y desplazamiento, no giro: un giro puro no da
paralaje (`no_parallax`) y un giro mezclado hace que la medida se quede corta.

Protocolo (revisión automática): móvil en horizontal a ras de suelo, a un palmo de la parte baja de la banda
(la que siempre se ve, entre el suelo y el paso de rueda), deslizándolo 5–10 cm de lado a lado. La distancia
no tiene que ser exacta: la escala sale del ancho de la banda en la imagen y la medida del neumático.
Delanteras desde delante (con el volante girado), traseras desde detrás: por eso el interior queda a la
izquierda de la imagen en la delantera izquierda y en la trasera derecha (`orient_zones`).

Además de los mm devuelve el fotograma de referencia enderezado (ranuras en vertical) y recortado a la banda,
con dónde cae cada ranura y sus mm por franjas a lo largo de la banda (`overlay`), para pintar el desgaste
sobre el neumático real.

Uso:
    python -m ai.tyres.tread_video measure banda.mp4 --position di --width-mm 205 [--debug carpeta/]
    python -m ai.tyres.tread_video calibrate --input videos/ --truth medidas.csv [--write]
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from .tread import LEGAL_MIN_MM, NEW_DEPTH_MM, WEAR_MAP_COLS, WEAR_MAP_ROWS, tread_status, wear_pattern

ZONES = ("inner_mm", "center_mm", "outer_mm")
CALIBRATION_FILE = Path(__file__).resolve().parent / "data" / "tread_video_calibration.json"
IDENTITY = {"scale": 1.0, "offset_mm": 0.0, "calibrated": False}

ANALYSIS_SIDE = 960         # lado mayor de los fotogramas que se analizan
FRAME_SIDE = 1280           # lado mayor del mejor fotograma, que se guarda como foto de la banda
MAX_FRAMES = 90             # fotogramas que se leen como mucho (repartidos por el vídeo)
FOCAL_RATIO = 0.75          # focal en px / lado mayor: cámara principal (~26 mm equivalentes), vídeo 16:9
TREAD_WIDTH_RATIO = 0.78    # ancho de la banda / medida del neumático (205 mm → ~160 mm)
DEFAULT_TYRE_WIDTH_MM = 205.0
DEFAULT_DISTANCE_MM = 260.0  # si no se ven los dos bordes de la banda (a un palmo)
MIN_SHIFT_PX, MAX_SHIFT_PX = 18.0, 90.0   # desplazamiento entre los dos fotogramas de un par
MAX_PAIRS, MIN_PAIRS = 12, 3
STRIP_ROWS = 64             # alto de cada tira que se sigue (fondo de la ranura y tacos de los lados)
SEARCH_PX, BOTTOM_SEARCH_PX = 8, 4   # margen de búsqueda alrededor del desplazamiento esperado
MIN_MATCH = 0.5             # correlación mínima para fiarse de una tira
MIN_FLOW_PX = 6.0           # por debajo, la tira no se ha movido lo bastante
MIN_CONTRAST, MIN_WIDTH, MAX_WIDTH = 0.06, 0.012, 0.25
NO_PARALLAX_MM = 0.35       # ranuras claras pero todas ~0 mm: el móvil ha girado, no se ha desplazado
MAX_MM = 12.0
# Ruedas con el interior a la izquierda de la imagen: delanteras grabadas desde delante, traseras desde detrás.
INNER_LEFT_POSITIONS = {"di", "front_left", "td", "rear_right"}
OVERLAY_MARGIN = 0.05        # margen a cada lado de la banda en el fotograma recortado
STRIP_SPAN = (0.12, 0.88)    # filas de la imagen donde se siguen las tiras
GROOVE_MATCH = 0.06          # una ranura de un par es la de referencia si está a menos (fracción de banda)
VIDEO_SUFFIXES = {"video/webm": ".webm", "video/mp4": ".mp4", "video/quicktime": ".mov"}


def _cv2():
    import cv2  # opencv-python-headless; import tardío para que el resto de ai/tyres no lo necesite

    return cv2


# --- 1. Fotogramas y movimiento -----------------------------------------------------------

def _resize(frame: np.ndarray, side: int) -> np.ndarray:
    h, w = frame.shape[:2]
    scale = side / max(h, w)
    if scale >= 1:
        return frame
    return _cv2().resize(frame, (round(w * scale), round(h * scale)), interpolation=_cv2().INTER_AREA)


def _count_frames(path: Path) -> int:
    """Los WebM de MediaRecorder no traen el número de fotogramas: se cuentan sin decodificar a color."""
    cv2 = _cv2()
    cap = cv2.VideoCapture(str(path))
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0) if cap.isOpened() else 0
    if total <= 0 and cap.isOpened():
        while cap.grab():
            total += 1
    cap.release()
    return total


def sharpness(gray: np.ndarray) -> float:
    return float(_cv2().Laplacian(gray, _cv2().CV_64F).var())


def read_video(path: str | Path) -> tuple[list[np.ndarray], list[float], np.ndarray | None, int]:
    """Fotogramas en gris a ANALYSIS_SIDE (como mucho MAX_FRAMES, repartidos) con su nitidez, el más nítido
    en color para guardarlo como foto de la banda y el número de fotogramas del vídeo."""
    cv2 = _cv2()
    path = Path(path)
    total = _count_frames(path)
    if total <= 0:
        return [], [], None, 0
    stride = max(1, math.ceil(total / MAX_FRAMES))
    cap = cv2.VideoCapture(str(path))
    grays, scores, best, index = [], [], None, 0
    while cap.isOpened() and cap.grab():
        if index % stride == 0:
            ok, frame = cap.retrieve()
            if ok and frame is not None:
                gray = cv2.cvtColor(_resize(frame, ANALYSIS_SIDE), cv2.COLOR_BGR2GRAY)
                if grays and gray.shape != grays[0].shape:
                    break  # el vídeo cambia de tamaño a medias: nos quedamos con lo leído
                score = sharpness(gray)
                if not scores or score > max(scores):
                    best = _resize(frame, FRAME_SIDE)
                grays.append(gray)
                scores.append(score)
        index += 1
    cap.release()
    return grays, scores, best, total


def track_motion(grays: list[np.ndarray]) -> np.ndarray:
    """Posición acumulada (px) de la imagen respecto al primer fotograma, por correlación de fase."""
    cv2 = _cv2()
    # A resolución completa: reducida, la correlación de fase se sesga con las ranuras verticales.
    frames = [g.astype(np.float32) for g in grays]
    window = cv2.createHanningWindow((frames[0].shape[1], frames[0].shape[0]), cv2.CV_32F)
    positions = [np.zeros(2)]
    for a, b in zip(frames, frames[1:]):
        (dx, dy), _ = cv2.phaseCorrelate(a, b, window)
        positions.append(positions[-1] + np.array([dx, dy]))
    return np.array(positions)


def select_pairs(positions: np.ndarray, scores: list[float]) -> list[tuple[int, int]]:
    """Pares de fotogramas nítidos que se han movido entre MIN_SHIFT_PX y MAX_SHIFT_PX, repartidos."""
    n = len(positions)
    sharp = np.array(scores) >= 0.5 * float(np.median(scores))
    step = max(1, n // MAX_PAIRS)
    pairs = []
    for i in range(0, n, step):
        if not sharp[i]:
            continue
        for j in range(i + 1, n):
            shift = float(np.linalg.norm(positions[j] - positions[i]))
            if shift > MAX_SHIFT_PX:
                break
            if shift >= MIN_SHIFT_PX and sharp[j]:
                pairs.append((i, j))
                break
        if len(pairs) == MAX_PAIRS:
            break
    return pairs


# --- 2. Ranuras con la linterna -----------------------------------------------------------

def _smooth(values: np.ndarray, size: int) -> np.ndarray:
    size = max(1, size | 1)
    if size == 1:
        return values
    padded = np.pad(values, size // 2, mode="edge")
    return np.convolve(padded, np.ones(size) / size, mode="valid")


def flash_normalized(gray: np.ndarray) -> np.ndarray:
    """Divide por la iluminación de baja frecuencia: tacos ≈ 1, ranuras < 1, sin la caída de la linterna."""
    cv2 = _cv2()
    gray = gray.astype(np.float32)
    h, w = gray.shape
    small = cv2.resize(gray, (max(1, w // 8), max(1, h // 8)), interpolation=cv2.INTER_AREA)  # mismo resultado, 60× más rápido
    light = cv2.resize(cv2.GaussianBlur(small, (0, 0), max(h, w) / 96), (w, h), interpolation=cv2.INTER_LINEAR)
    return gray / (light + 1.0)


def rotate(image: np.ndarray, degrees: float) -> np.ndarray:
    """Gira (grados, positivo = antihorario). Los cuartos de vuelta se hacen exactos para no recortar."""
    cv2 = _cv2()
    if degrees > 45:
        image, degrees = cv2.rotate(image, cv2.ROTATE_90_COUNTERCLOCKWISE), degrees - 90
    elif degrees < -45:
        image, degrees = cv2.rotate(image, cv2.ROTATE_90_CLOCKWISE), degrees + 90
    if abs(degrees) < 0.05:
        return image
    h, w = image.shape[:2]
    matrix = cv2.getRotationMatrix2D((w / 2, h / 2), degrees, 1.0)
    return cv2.warpAffine(image, matrix, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)


def _dominant_angle(norm: np.ndarray) -> float:
    """Ángulo (grados) de la dirección dominante del gradiente: perpendicular a las ranuras largas."""
    cv2 = _cv2()
    gx = cv2.Sobel(norm, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(norm, cv2.CV_32F, 0, 1, ksize=3)
    jxx, jyy, jxy = float((gx * gx).mean()), float((gy * gy).mean()), float((gx * gy).mean())
    return math.degrees(0.5 * math.atan2(2 * jxy, jxx - jyy))


def _wrap(degrees: float) -> float:
    """Ángulo en [-90, 90): girar 180° cambiaría izquierda por derecha."""
    return (degrees + 90) % 180 - 90


def band_range(rows: np.ndarray) -> tuple[tuple[int, int], bool]:
    """Columnas de la banda (la zona con textura más ancha; las ranuras, oscuras y lisas, no la parten) y si
    se ven sus dos bordes, que es lo que da la escala."""
    n = rows.shape[1]
    detail = rows - _cv2().GaussianBlur(rows, (0, 0), 3)  # solo el detalle fino: el flanco es liso
    texture = _smooth(detail.std(axis=0), n // 40)
    above = texture >= 0.35 * np.percentile(texture, 95)
    segments, start = [], None
    for i, flag in enumerate(np.append(above, False)):
        if flag and start is None:
            start = i
        elif not flag and start is not None:
            segments.append([start, i])
            start = None
    merged = []
    for segment in segments:
        if merged and segment[0] - merged[-1][1] < 0.12 * n:
            merged[-1][1] = segment[1]
        else:
            merged.append(segment)
    if not merged:
        return (0, n), False
    x0, x1 = max(merged, key=lambda s: s[1] - s[0])
    if x1 - x0 < 0.25 * n:
        return (0, n), False
    return (x0, x1), x0 > 2 and x1 < n - 2


def find_grooves(profile: np.ndarray) -> list[dict]:
    """Valles del perfil transversal: posición (0–1), contraste y anchura (fracción de la banda)."""
    n = len(profile)
    if n < 20:
        return []
    p = _smooth(profile, n // 60)
    window = max(3, n // 8)
    found = []
    for i in range(1, n - 1):
        if not (p[i] < p[i - 1] and p[i] <= p[i + 1]):
            continue
        shoulder = min(p[max(0, i - window):i].max(), p[i + 1:i + 1 + window].max())
        if shoulder <= 0:
            continue
        contrast = (shoulder - p[i]) / shoulder
        if contrast < MIN_CONTRAST:
            continue
        half = p[i] + 0.5 * (shoulder - p[i])
        lo, hi = i, i
        while lo > 0 and p[lo] < half:
            lo -= 1
        while hi < n - 1 and p[hi] < half:
            hi += 1
        width = (hi - lo) / n
        if MIN_WIDTH <= width <= MAX_WIDTH:
            found.append({"x": (lo + hi) / 2 / n, "contrast": float(contrast), "width": float(width)})
    kept = []
    for groove in sorted(found, key=lambda g: g["contrast"], reverse=True):  # supresión de no máximos
        if all(abs(groove["x"] - other["x"]) >= 0.06 for other in kept):
            kept.append(groove)
    return sorted(kept[:5], key=lambda g: g["x"])


def _profile_at(norm: np.ndarray, degrees: float) -> dict | None:
    rotated = rotate(norm, degrees)
    h = rotated.shape[0]
    rows = rotated[int(h * 0.15):int(h * 0.85)]
    (x0, x1), edges = band_range(rows)
    grooves = find_grooves(np.median(rows[:, x0:x1], axis=0))
    if len(grooves) < 2:
        return None
    return {"rotation": degrees, "band": (x0, x1), "width": rotated.shape[1], "edges_visible": edges, "grooves": grooves,
            "strength": sum(g["contrast"] for g in grooves[:4])}


def tread_profile(gray: np.ndarray) -> dict | None:
    """Giro que deja las ranuras longitudinales en vertical, columnas de la banda y ranuras. Se queda con el
    giro de valles más marcados (las ranuras largas son continuas y destacan en la mediana por filas):
    barrido cada 5° hasta ±30° del vídeo en vertical o en horizontal, el ángulo del gradiente dominante (no
    basta solo: las laminillas perpendiculares lo tuercen) y después un ajuste fino alrededor del mejor."""
    norm = flash_normalized(gray)
    angle = _dominant_angle(norm)
    candidates = {float(_wrap(base + offset)) for base in (0, 90) for offset in range(-30, 31, 5)}
    candidates |= {round(_wrap(sign * angle + extra), 1) for sign in (1, -1) for extra in (0, 90)}
    best = None
    for degrees in sorted(candidates):
        profile = _profile_at(norm, degrees)
        if profile and (best is None or profile["strength"] > best["strength"]):
            best = profile
    for step in (2.5, 1.2, 0.6):
        if best is None:
            break
        for degrees in (best["rotation"] - step, best["rotation"] + step):
            profile = _profile_at(norm, round(degrees, 2))
            if profile and profile["strength"] > best["strength"]:
                best = profile
    return best


# --- 3. Paralaje entre dos fotogramas -----------------------------------------------------

def rotate_vector(vector: np.ndarray, degrees: float) -> np.ndarray:
    """El mismo giro que `rotate`, aplicado a un desplazamiento (px)."""
    dx, dy = float(vector[0]), float(vector[1])
    if degrees > 45:
        (dx, dy), degrees = (dy, -dx), degrees - 90
    elif degrees < -45:
        (dx, dy), degrees = (-dy, dx), degrees + 90
    matrix = _cv2().getRotationMatrix2D((0.0, 0.0), degrees, 1.0)[:, :2]
    return matrix @ np.array([dx, dy])


ECC_CRITERIA = (3, 30, 1e-4)  # TERM_CRITERIA_EPS | COUNT: 30 iteraciones o 1e-4 px


def match_strip(a: np.ndarray, b: np.ndarray, cols: tuple[int, int], rows: tuple[int, int], guess: np.ndarray,
                search: int) -> np.ndarray | None:
    """Desplazamiento subpíxel de la tira `a[rows, cols]` en `b`, buscando a ±`search` px de `guess`.
    Correlación normalizada local (no mezcla el movimiento del fondo de la ranura con el de los tacos) y
    después ECC (Lucas–Kanade) para las décimas de píxel: el ajuste de una parábola al pico se pega a los
    píxeles enteros y en una banda sintética desviaba ±20 % la profundidad."""
    cv2 = _cv2()
    (x0, x1), (y0, y1) = cols, rows
    gx, gy = int(round(guess[0])), int(round(guess[1]))
    wx0, wy0, wx1, wy1 = x0 + gx - search, y0 + gy - search, x1 + gx + search, y1 + gy + search
    if wx0 < 0 or wy0 < 0 or wx1 > b.shape[1] or wy1 > b.shape[0]:
        return None
    template = a[y0:y1, x0:x1]
    if template.std() < 2.0:
        return None  # sin textura que seguir
    result = cv2.matchTemplate(b[wy0:wy1, wx0:wx1], template, cv2.TM_CCOEFF_NORMED)
    _, score, _, (mx, my) = cv2.minMaxLoc(result)
    if score < MIN_MATCH:
        return None
    pad = 3
    ix, iy = wx0 + mx - x0, wy0 + my - y0
    if y0 + iy - pad < 0 or x0 + ix - pad < 0 or y1 + iy + pad > b.shape[0] or x1 + ix + pad > b.shape[1]:
        return None
    crop = b[y0 + iy - pad:y1 + iy + pad, x0 + ix - pad:x1 + ix + pad].astype(np.float32)
    warp = np.array([[1, 0, pad], [0, 1, pad]], np.float32)
    try:
        _, warp = cv2.findTransformECC(template.astype(np.float32), crop, warp, cv2.MOTION_TRANSLATION,
                                       ECC_CRITERIA, None, 1)
    except cv2.error:
        return None  # no converge: la tira no cuenta
    return np.array([ix - pad + float(warp[0, 2]), iy - pad + float(warp[1, 2])])


def pair_parallax(a: np.ndarray, b: np.ndarray, profile: dict, shift: np.ndarray) -> list[dict]:
    """Por ranura: (D_s − D_b) / D_b, mediana de las tiras de filas. Multiplicado por Z da los mm.
    D_s = desplazamiento de los tacos a los dos lados; D_b = el del centro de la ranura en esa dirección."""
    ra, rb = rotate(a, profile["rotation"]), rotate(b, profile["rotation"])
    guess = rotate_vector(shift, profile["rotation"])
    h, w = ra.shape
    x0, x1 = profile["band"]
    band = x1 - x0
    out = []
    for groove in profile["grooves"]:
        centre, half = x0 + groove["x"] * band, max(4.0, groove["width"] * band / 2)
        bottom = (int(round(centre - max(2.5, 0.35 * half))), int(round(centre + max(2.5, 0.35 * half))) + 1)
        gap, side = max(2, int(0.3 * half)), max(8, int(half))
        left = (int(centre - half - gap - side), int(centre - half - gap))
        right = (int(centre + half + gap), int(centre + half + gap + side))
        if left[0] < 0 or right[1] > w:
            continue
        ratios, strips = [], []
        for y in range(int(h * STRIP_SPAN[0]), int(h * STRIP_SPAN[1]) - STRIP_ROWS, STRIP_ROWS):
            rows = (y, y + STRIP_ROWS)
            sides = [match_strip(ra, rb, cols, rows, guess, SEARCH_PX) for cols in (left, right)]
            if any(s is None for s in sides):
                continue
            surface = 0.5 * (sides[0] + sides[1])
            moved = float(np.hypot(*surface))
            if moved < MIN_FLOW_PX:
                continue
            floor = match_strip(ra, rb, bottom, rows, surface, BOTTOM_SEARCH_PX)
            if floor is None:
                continue
            along = float(floor @ surface) / moved  # desplazamiento del fondo en la dirección del de los tacos
            if along > 0:
                ratios.append((moved - along) / along)
                strips.append(((y + STRIP_ROWS / 2) / h, ratios[-1]))  # (fila de la imagen 0–1, ratio)
        if len(ratios) >= 4:
            out.append({"x": groove["x"], "ratio": float(np.median(ratios)), "contrast": groove["contrast"],
                        "strips": strips})
    return out


# --- 4. Vídeo completo ----------------------------------------------------------------------

def load_calibration(path: Path = CALIBRATION_FILE) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return {"scale": float(data["scale"]), "offset_mm": float(data["offset_mm"]), "calibrated": True,
                **{k: data[k] for k in ("n", "mae_mm") if k in data}}
    except (OSError, KeyError, TypeError, ValueError):
        return dict(IDENTITY)


def inner_on_left(position: str | None) -> bool | None:
    """Si el interior de la banda queda a la izquierda de la imagen (None si no se sabe la rueda)."""
    return None if position is None else position in INNER_LEFT_POSITIONS


def orient_zones(values: list, position: str | None) -> tuple[list, list[str]]:
    """De izquierda/centro/derecha de la imagen a interior/centro/exterior. Delanteras grabadas desde
    delante y traseras desde detrás: el interior queda a la izquierda en la delantera izquierda y en la
    trasera derecha, y a la derecha en las otras dos."""
    left = inner_on_left(position)
    if left is None:
        return list(values), ["tread_side_unknown"]
    return (list(values) if left else list(reversed(values))), []


def mm_to_wear(mm: float) -> float:
    """0 = dibujo nuevo (8 mm), 1 = mínimo legal (1,6 mm)."""
    return round(min(max((NEW_DEPTH_MM - mm) / (NEW_DEPTH_MM - LEGAL_MIN_MM), 0.0), 1.0), 3)


def match_grooves(reference: dict, measured: list[list[dict]]) -> list[dict]:
    """Junta, para cada ranura del fotograma de referencia, los ratios y las tiras de todos los pares (cada
    par trae sus ranuras en fracción de su banda, que apenas cambia al deslizar el móvil)."""
    joined = [{"x": g["x"], "width": g["width"], "ratios": [], "strips": []} for g in reference["grooves"]]
    for grooves in measured:
        for groove in grooves:
            best = min(joined, key=lambda ref: abs(ref["x"] - groove["x"]))
            if abs(best["x"] - groove["x"]) <= GROOVE_MATCH:
                best["ratios"].append(groove["ratio"])
                best["strips"] += groove["strips"]
    return [groove for groove in joined if groove["ratios"]]


def build_overlay(reference: dict, grooves: list[dict], frame: np.ndarray | None, position: str | None,
                  to_mm) -> tuple[dict | None, np.ndarray | None]:
    """Fotograma de referencia enderezado y recortado a la banda, y dónde pintar cada ranura con sus mm.

    Coordenadas en fracciones (0–1) del fotograma recortado. `grooves` va de izquierda a derecha de la
    imagen, con su zona ya orientada; `inner_side` dice en qué lado de la imagen queda el interior.
    `strips`: mm de la ranura en WEAR_MAP_ROWS franjas de arriba abajo (None si esa franja no se pudo seguir).
    `wear_grid`: mapa de calor WEAR_MAP_ROWS × WEAR_MAP_COLS (0 = nuevo, 1 = mínimo legal), columnas de
    interior a exterior, interpolando entre ranuras en cada franja."""
    if reference is None or not grooves:
        return None, None
    x0f, x1f = (edge / reference["width"] for edge in reference["band"])
    cx0, cx1 = max(0.0, x0f - OVERLAY_MARGIN), min(1.0, x1f + OVERLAY_MARGIN)
    cy0, cy1 = STRIP_SPAN
    crop_x = lambda x: (x - cx0) / (cx1 - cx0)  # noqa: E731 — fracción del fotograma → fracción del recorte
    left = inner_on_left(position)
    out = []
    for groove in sorted(grooves, key=lambda g: g["x"]):
        rows = [[] for _ in range(WEAR_MAP_ROWS)]
        for y, ratio in groove["strips"]:
            row = int((y - cy0) / (cy1 - cy0) * WEAR_MAP_ROWS)
            rows[min(max(row, 0), WEAR_MAP_ROWS - 1)].append(to_mm(ratio))
        third = min(int(groove["x"] * 3), 2)
        out.append({
            "x": round(crop_x(x0f + groove["x"] * (x1f - x0f)), 4),
            "width": round(groove["width"] * (x1f - x0f) / (cx1 - cx0), 4),
            "band_x": groove["x"],  # posición en la banda (0 = borde izquierdo de la imagen)
            "mm": round(to_mm(float(np.median(groove["ratios"]))), 1),
            "strips": [round(float(np.median(r)), 1) if r else None for r in rows],
            "zone": None if left is None else ("inner", "center", "outer")[third if left else 2 - third],
        })

    # Mapa de calor de interior a exterior: en cada franja, mm interpolados entre ranuras.
    ordered = out if left is not False else list(reversed(out))
    xs = [g["band_x"] if left is not False else 1 - g["band_x"] for g in ordered]
    cols = [(col + 0.5) / WEAR_MAP_COLS for col in range(WEAR_MAP_COLS)]
    grid = []
    for row in range(WEAR_MAP_ROWS):
        values = [g["strips"][row] if g["strips"][row] is not None else g["mm"] for g in ordered]
        grid.append([mm_to_wear(float(np.interp(c, xs, values))) for c in cols])
    for groove in out:
        del groove["band_x"]
    overlay = {
        "frame": "straightened",
        "band": [round(crop_x(x0f), 4), round(crop_x(x1f), 4)],
        "inner_side": None if left is None else ("left" if left else "right"),
        "rows": WEAR_MAP_ROWS,
        "grooves": out,
        "wear_grid": grid,
    }
    crop = None
    if frame is not None:
        straight = rotate(frame, reference["rotation"])
        h, w = straight.shape[:2]
        crop = straight[int(h * cy0):int(h * cy1), int(w * cx0):int(w * cx1)].copy()
    return overlay, crop


def confidence_of(pairs: int, spread: float | None, calibrated: bool, warnings: list[str]) -> float:
    score = 0.3 + 0.25 * min(pairs / 15, 1.0)
    if spread is not None:
        score += 0.15 if spread <= 0.5 else -0.15 if spread > 1.2 else 0.0
    if calibrated:
        score += 0.15
    for warning, penalty in (("tyre_width_assumed", 0.15), ("tread_edges_not_visible", 0.15), ("zone_interpolated", 0.1)):
        if warning in warnings:
            score -= penalty
    return round(min(max(score, 0.0), 1.0), 2)


def confidence_label(score: float) -> str:
    return "low" if score < 0.45 else "medium" if score < 0.7 else "high"


@dataclass
class VideoTreadResult:
    depth: dict | None                      # {inner_mm, center_mm, outer_mm, min_mm, status, wear_pattern}
    estimate: dict                          # método, confianza, pares, escala y mm sin calibrar por zona
    warnings: list[str] = field(default_factory=list)
    best_frame: np.ndarray | None = None    # BGR, el fotograma más nítido tal cual
    overlay_frame: np.ndarray | None = None  # BGR, ese fotograma enderezado y recortado a la banda (`overlay`)

    def best_frame_jpeg(self, quality: int = 90) -> bytes | None:
        """Foto de la banda que se guarda: el fotograma de `overlay` si se midió (las coordenadas de las
        ranuras son de esa imagen); si no, el más nítido tal cual."""
        frame = self.overlay_frame if self.overlay_frame is not None and self.overlay_frame.size else self.best_frame
        if frame is None:
            return None
        cv2 = _cv2()
        ok, buffer = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, quality])
        return buffer.tobytes() if ok else None

    def as_dict(self) -> dict:
        return {"depth": self.depth, "estimate": self.estimate, "warnings": self.warnings}


def measure_tread_video(path: str | Path, position: str | None = None, *, tyre_width_mm: float | None = None,
                        calibration: dict | None = None) -> VideoTreadResult:
    """mm de interior, centro y exterior desde el vídeo de la banda. Nunca lanza por un vídeo malo:
    devuelve `depth = None` y `warnings` para que el operario repita el vídeo o mida a mano."""
    calibration = calibration or load_calibration()
    try:
        grays, scores, best, total = read_video(path)
    except Exception:  # noqa: BLE001 — contenedor roto o códec no soportado
        grays, scores, best, total = [], [], None, 0
    if not grays:
        return VideoTreadResult(None, {"method": None, "frames_read": 0}, ["video_unreadable"])
    estimate = {"method": None, "frames_read": total, "frames_used": len(grays), "pairs_used": 0}
    warnings: list[str] = []
    if len(grays) < 4:
        return VideoTreadResult(None, estimate, ["video_too_short"], best)

    positions = track_motion(grays)
    pairs = select_pairs(positions, scores)
    # El giro de las ranuras se busca en el fotograma más nítido; en el resto solo se ajustan banda y ranuras.
    reference = tread_profile(grays[int(np.argmax(scores))])
    profiles: dict[int, dict | None] = {}
    measured, bands, contrasts, rotations = [], [], [], []
    for i, j in pairs:
        if i not in profiles:
            quick = reference and _profile_at(flash_normalized(grays[i]), reference["rotation"])
            profiles[i] = quick or tread_profile(grays[i])
        profile = profiles[i]
        if not profile:
            continue
        rotations.append(abs(profile["rotation"]))
        contrasts += [g["contrast"] for g in profile["grooves"]]
        if profile["edges_visible"]:
            bands.append(profile["band"][1] - profile["band"][0])
        grooves = pair_parallax(grays[i], grays[j], profile, positions[j] - positions[i])
        if grooves:
            measured.append(grooves)
    estimate["pairs_used"] = len(measured)
    if not pairs:
        return VideoTreadResult(None, estimate, ["too_little_motion"], best)
    if not contrasts:
        return VideoTreadResult(None, estimate, ["grooves_not_found"], best)
    if len(measured) < MIN_PAIRS:
        return VideoTreadResult(None, estimate, ["too_little_motion"], best)

    # Escala: Z = f · ancho real de la banda / ancho en la imagen.
    width_mm = float(tyre_width_mm) if tyre_width_mm else DEFAULT_TYRE_WIDTH_MM
    if not tyre_width_mm:
        warnings.append("tyre_width_assumed")
    focal = FOCAL_RATIO * max(grays[0].shape)
    if bands:
        distance = focal * TREAD_WIDTH_RATIO * width_mm / float(np.median(bands))
    else:
        distance = DEFAULT_DISTANCE_MM
        warnings.append("tread_edges_not_visible")
    if float(np.median(rotations)) > 45:
        warnings.append("tread_orientation_rotated")  # vídeo en horizontal: el interior puede ir cambiado

    per_zone: list[list[float]] = [[], [], []]
    for grooves in measured:
        for groove in grooves:
            per_zone[min(int(groove["x"] * 3), 2)].append(distance * groove["ratio"])
    raw = [float(np.median(v)) if v else None for v in per_zone]
    spreads = [float(np.subtract(*np.percentile(v, [75, 25]))) for v in per_zone if len(v) >= 3]
    known = [v for v in raw if v is not None]
    if not known:
        return VideoTreadResult(None, estimate, ["grooves_not_found"], best)
    if any(v is None for v in raw):
        warnings.append("zone_interpolated")
        raw = [sum(known) / len(known) if v is None else v for v in raw]
    if max(raw) < NO_PARALLAX_MM and float(np.median(contrasts)) > 0.12:
        # Ranuras bien marcadas pero sin diferencia de movimiento: el móvil ha girado, no se ha desplazado.
        estimate["raw_mm"] = [round(v, 2) for v in raw]
        return VideoTreadResult(None, estimate, warnings + ["no_parallax"], best)

    values = [min(max(calibration["scale"] * v + calibration["offset_mm"], 0.0), MAX_MM) for v in raw]
    values, side_warnings = orient_zones(values, position)
    raw_oriented, _ = orient_zones(raw, position)
    warnings += side_warnings
    inner, center, outer = (round(v, 1) for v in values)
    minimum = min(inner, center, outer)
    spread = float(np.median(spreads)) * calibration["scale"] if spreads else None
    score = confidence_of(len(measured), spread, calibration.get("calibrated", False), warnings)
    estimate.update({
        "method": "parallax",
        "confidence": score,
        "confidence_label": confidence_label(score),
        "raw_mm": [round(v, 2) for v in raw_oriented],   # interior, centro, exterior sin calibrar
        "spread_mm": round(spread, 2) if spread is not None else None,
        "scale": {"tyre_width_mm": width_mm, "distance_mm": round(distance, 1),
                  "band_px": round(float(np.median(bands)), 1) if bands else None},
        "calibration": {k: calibration[k] for k in ("scale", "offset_mm", "calibrated")},
    })
    depth = {"inner_mm": inner, "center_mm": center, "outer_mm": outer, "min_mm": minimum,
             "status": tread_status(minimum), "wear_pattern": wear_pattern(inner, center, outer)}

    # Desgaste sobre el neumático: ranuras del fotograma más nítido con los mm de todos los pares.
    def to_mm(ratio: float) -> float:
        return min(max(calibration["scale"] * distance * ratio + calibration["offset_mm"], 0.0), MAX_MM)

    base = reference or next((p for p in profiles.values() if p), None)
    overlay, crop = (build_overlay(base, match_grooves(base, measured), best if reference else None, position, to_mm)
                     if base else (None, None))
    estimate["overlay"] = overlay
    return VideoTreadResult(depth, estimate, list(dict.fromkeys(warnings)), best, crop)


def measure_tread_video_bytes(data: bytes, mime: str, position: str | None = None, **kwargs) -> VideoTreadResult:
    """Igual que `measure_tread_video` con el vídeo en memoria (lo que sube el móvil)."""
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / f"banda{VIDEO_SUFFIXES.get(mime, '.webm')}"
        path.write_bytes(data)
        return measure_tread_video(path, position, **kwargs)


# --- CLI: medir, depurar y calibrar ---------------------------------------------------------

def save_debug(path: Path, folder: Path) -> None:
    """Fotogramas girados con la banda (cian), las ranuras (rojo) y el centro que se sigue (verde)."""
    cv2 = _cv2()
    folder.mkdir(parents=True, exist_ok=True)
    grays, _, _, _ = read_video(path)
    for index in range(0, len(grays), max(1, len(grays) // 6)):
        profile = tread_profile(grays[index])
        image = cv2.cvtColor(grays[index], cv2.COLOR_GRAY2BGR)
        if profile:
            image = rotate(image, profile["rotation"])
            h = image.shape[0]
            x0, x1 = profile["band"]
            for x in (x0, x1 - 1):
                cv2.line(image, (x, 0), (x, h), (255, 255, 0), 1)
            for groove in profile["grooves"]:
                centre, half = x0 + groove["x"] * (x1 - x0), groove["width"] * (x1 - x0) / 2
                cv2.rectangle(image, (int(centre - half), int(h * 0.15)), (int(centre + half), int(h * 0.85)), (0, 0, 255), 1)
                cv2.line(image, (int(centre), int(h * 0.15)), (int(centre), int(h * 0.85)), (0, 255, 0), 1)
        cv2.imwrite(str(folder / f"{path.stem}-{index:03d}.jpg"), image)


def read_truth(path: Path) -> dict[str, dict]:
    """CSV `id, width_mm?, inner_mm, center_mm, outer_mm` o `tyre, zone, depth_mm` (como data/depth_gt.csv,
    zone = interior | centro | exterior). Devuelve {id: {"mm": [inner, center, outer], "width_mm": …}}."""
    names = {"interior": 0, "inner": 0, "centro": 1, "center": 1, "exterior": 2, "outer": 2}
    rows: dict[str, dict] = {}
    with path.open(encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            if "inner_mm" in row:
                if all((row.get(z) or "").strip() for z in ZONES):
                    width = (row.get("width_mm") or "").strip()
                    rows[row["id"].strip()] = {"mm": [float(row[z].replace(",", ".")) for z in ZONES],
                                               "width_mm": float(width) if width else None}
            elif row.get("zone") in names and row.get("depth_mm"):
                entry = rows.setdefault(row["tyre"], {"mm": [None, None, None], "width_mm": None})
                entry["mm"][names[row["zone"]]] = float(row["depth_mm"])
    return {key: value for key, value in rows.items() if None not in value["mm"]}


def fit_calibration(raw: list[float], truth: list[float]) -> dict:
    """mm = scale · sin_calibrar + offset. Con pocas zonas, solo la escala (recta por el origen)."""
    x, y = np.array(raw, dtype=float), np.array(truth, dtype=float)
    if len(x) >= 6:
        scale, offset = np.polyfit(x, y, 1)
    else:
        scale, offset = float(x @ y / (x @ x)), 0.0
    return {"scale": round(float(scale), 4), "offset_mm": round(float(offset), 3), "n": len(x),
            "mae_before_mm": round(float(np.abs(x - y).mean()), 2),
            "mae_mm": round(float(np.abs(scale * x + offset - y).mean()), 2)}


def calibrate(folder: Path, truth: Path, write: bool) -> dict:
    """Ajusta la recta con vídeos medidos con profundímetro: `R1_di.mp4` se empareja con la fila `R1`
    (la rueda del nombre dice qué lado es el interior)."""
    measured = read_truth(truth)
    raw, real, report = [], [], []
    for video in sorted(folder.iterdir()):
        key, _, position = video.stem.partition("_")
        if key not in measured or video.suffix.lower() not in {".webm", ".mp4", ".mov", ".avi", ".mkv"}:
            continue
        result = measure_tread_video(video, position or None, tyre_width_mm=measured[key]["width_mm"],
                                     calibration=dict(IDENTITY))
        if result.depth is None:
            report.append({"video": video.name, "warnings": result.warnings})
            continue
        raw += result.estimate["raw_mm"]
        real += measured[key]["mm"]
        report.append({"video": video.name, "raw_mm": result.estimate["raw_mm"], "real_mm": measured[key]["mm"],
                       "warnings": result.warnings})
    if len(raw) < 3:
        raise SystemExit(json.dumps({"error": "hacen falta al menos 3 zonas medidas con su vídeo", "videos": report},
                                    ensure_ascii=False, indent=2))
    result = fit_calibration(raw, real)
    if write:
        CALIBRATION_FILE.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return {**result, "videos": report}


def main() -> None:
    parser = argparse.ArgumentParser(description="Profundidad del dibujo desde un vídeo de la banda (OpenCV)")
    sub = parser.add_subparsers(dest="command", required=True)
    measure = sub.add_parser("measure", help="mide un vídeo")
    measure.add_argument("video", type=Path)
    measure.add_argument("--position", help="di, dd, ti o td (para saber qué lado es el interior)")
    measure.add_argument("--width-mm", type=float, help="medida del neumático (205 en 205/55 R16), para la escala")
    measure.add_argument("--debug", type=Path, help="carpeta donde guardar fotogramas anotados")
    cal = sub.add_parser("calibrate", help="ajusta la recta con vídeos medidos")
    cal.add_argument("--input", type=Path, required=True, help="carpeta con los vídeos (R1_di.mp4, R2_td.mov…)")
    cal.add_argument("--truth", type=Path, required=True, help="CSV id,width_mm,inner_mm,center_mm,outer_mm")
    cal.add_argument("--write", action="store_true", help=f"guarda la recta en {CALIBRATION_FILE.name}")
    args = parser.parse_args()
    if args.command == "measure":
        result = measure_tread_video(args.video, args.position, tyre_width_mm=args.width_mm)
        print(json.dumps(result.as_dict(), ensure_ascii=False, indent=2))
        if args.debug:
            save_debug(args.video, args.debug)
    else:
        print(json.dumps(calibrate(args.input, args.truth, args.write), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
