"""Profundidad de una ranura desde una foto de cerca de su testigo de desgaste (TWI), solo con OpenCV.

Revisión automática: una foto por ranura principal, con el testigo en el centro, de cerca, algo inclinada y
con la linterna. El testigo mide 1,6 mm en todos los neumáticos y hace de regla dentro de la propia foto:

    superficie ─────────  ← borde de arriba de la cara clara (la pared que queda por encima del testigo)
                (cara clara: lo que queda de dibujo por encima del testigo)
    canto del testigo ──  ← el borde más marcado dentro de la ranura (de claro a oscuro)
                (cara del testigo, con su marca: 1,6 mm)
    fondo ──────────────  ← donde la cara del testigo se junta con el fondo de la ranura

    profundidad = 1,6 + 1,6 × k × (canto − superficie) / (fondo − canto)   (en píxeles, a lo largo de la ranura)

Al ser una proporción dentro de la misma foto no depende de la distancia, del zoom ni del móvil. `k` corrige
que la cara clara sale más aplastada que la del testigo (el ángulo de la foto): se ajusta con fotos medidas
con el pie de rey (`--fit --write`, guarda `data/groove_photo_calibration.json`). Primer ajuste: neumático
N1, 5,0 mm medidos, las dos caras salen de alto parecido en la foto → k ≈ 2,9.

Pasos: se endereza la foto para que la ranura quede en vertical, se busca la ranura (el valle oscuro más
marcado cerca del centro), y en el perfil de brillo a lo largo de ella el canto del testigo (el salto de
claro a oscuro más fuerte), la superficie (donde empieza la cara clara por encima) y el fondo (el siguiente
salto a oscuro por debajo). Nunca lanza: si algo no se ve devuelve las líneas que haya, `depth_mm` None si no
se puede calcular y `warnings`. El técnico ve las tres líneas sobre la foto y las puede mover: los mm se
recalculan con la misma fórmula (`depth_from_lines`).

Uso:
    python -m ai.tyres.groove_photo foto.jpg [--debug carpeta/]
    python -m ai.tyres.groove_photo --input data/raw/tyres/grooves --truth data/raw/tyres/grooves/labels.csv
    python -m ai.tyres.groove_photo --input data/raw/tyres/grooves --truth …/labels.csv --fit --write
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

import numpy as np

TWI_MM = 1.6
ANALYSIS_SIDE = 1000       # lado mayor de la foto que se analiza
FRAME_SIDE = 1280          # lado mayor de la foto enderezada que se guarda y sobre la que se pintan las líneas
MAX_TILT = 30              # grados que se prueban alrededor de la vertical para enderezar la ranura
# Priors: ningún neumático de turismo pasa de 8,5 mm ni se mide por debajo de 1 mm (la superficie ya por
# debajo del testigo), y dentro de una misma rueda las ranuras no se separan más de ±2 mm de la que se ha
# medido con confianza alta (`apply_tyre_prior`).
MIN_DEPTH, MAX_DEPTH = 1.0, 8.5
PRIOR_WINDOW_MM = 2.0
PRIOR_SD_MM = PRIOR_WINDOW_MM / 2   # dispersión esperada entre ranuras de una rueda (±2 mm ≈ 2 desviaciones)
CENTER_SD_Y, CENTER_SD_X = 0.15, 0.25  # el testigo va centrado en la foto (desviación en fracciones)
# Verde (base) y azul (canto) están siempre a 1,6 mm: en las fotos etiquetadas, un 34 % del ancho del testigo
# (31–37 %). Es el prior para elegir la base.
FACE_SHARE, FACE_SHARE_SD = 0.34, 0.10
TRACE_STEP = 4          # filas entre puntos al seguir un borde a lo largo de la ranura
TRACE_SEARCH = 3        # px que puede desplazarse el borde de un tramo al siguiente
TRACE_SPAN = 0.30       # hasta dónde se sigue por encima del canto (fracción de la altura)
EDGE_PX_SD = 1.5                    # error típico al situar un borde (px de la foto analizada)
SLOPE_SD, SLOPE_SD_UNKNOWN = 0.02, 0.08  # error de la inclinación de la ranura: seguida / no encontrada
MIN_STEP = 0.06            # salto de brillo mínimo (fracción) para fiarse de un borde
SUFFIXES = {".jpg", ".jpeg", ".png", ".webp", ".heic", ".bmp"}
CALIBRATION_FILE = Path(__file__).resolve().parent / "data" / "groove_photo_calibration.json"
IDENTITY = {"scale": 1.0, "calibrated": False}


def load_calibration(path: Path = CALIBRATION_FILE) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return {"scale": float(data["scale"]), "calibrated": True, **{k: data[k] for k in ("n", "mae_mm") if k in data}}
    except (OSError, KeyError, TypeError, ValueError):
        return dict(IDENTITY)


def _cv2():
    import cv2  # opencv-python-headless; import tardío como en tread_video

    return cv2


# --- Imagen --------------------------------------------------------------------------------

def _resize(image: np.ndarray, side: int) -> np.ndarray:
    h, w = image.shape[:2]
    scale = side / max(h, w)
    if scale >= 1:
        return image
    return _cv2().resize(image, (round(w * scale), round(h * scale)), interpolation=_cv2().INTER_AREA)


def rotate(image: np.ndarray, degrees: float) -> np.ndarray:
    """Gira alrededor del centro manteniendo el tamaño (positivo = antihorario)."""
    cv2 = _cv2()
    if abs(degrees) < 0.05:
        return image
    h, w = image.shape[:2]
    matrix = cv2.getRotationMatrix2D((w / 2, h / 2), degrees, 1.0)
    return cv2.warpAffine(image, matrix, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)


def _smooth(values: np.ndarray, size: int) -> np.ndarray:
    size = max(1, int(size) | 1)
    if size == 1:
        return values
    padded = np.pad(values, size // 2, mode="edge")
    return np.convolve(padded, np.ones(size) / size, mode="valid")


def _normalized(gray: np.ndarray) -> np.ndarray:
    """Quita la caída de luz de la linterna (división por la iluminación de baja frecuencia), 0–1."""
    cv2 = _cv2()
    g = gray.astype(np.float32)
    h, w = g.shape
    light = cv2.GaussianBlur(g, (0, 0), max(h, w) / 12)
    out = g / (light + 1.0)
    return out / max(float(np.percentile(out, 99)), 1e-6)


# --- 1. El canto del testigo -------------------------------------------------------------------

def _edge_response(norm: np.ndarray) -> np.ndarray:
    """Fuerza de los bordes horizontales de claro (arriba) a oscuro (abajo)."""
    cv2 = _cv2()
    blurred = cv2.GaussianBlur(norm, (0, 0), 2.0)
    return np.clip(-cv2.Sobel(blurred, cv2.CV_32F, 0, 1, ksize=5), 0, None)


def _strongest_edge(norm: np.ndarray) -> dict | None:
    """El borde horizontal corto más marcado de la zona central: el canto del testigo atraviesa la ranura
    (unos 5–15 % del ancho de la foto) y es el salto de luz más limpio de toda la imagen."""
    cv2 = _cv2()
    h, w = norm.shape
    response = _edge_response(norm)
    width = max(9, w // 14)
    summed = cv2.boxFilter(response, -1, (width, 3), normalize=True)
    mask = np.zeros_like(summed)
    mask[int(h * 0.12):int(h * 0.88), int(w * 0.15):int(w * 0.85)] = 1
    # El técnico centra el testigo en la foto: los bordes de las laminillas de los tacos (también horizontales y
    # de claro a oscuro) quedan más lejos del centro. Se favorece el centro sin descartar el resto.
    ys = (np.arange(h, dtype=np.float32) / h - 0.5) / CENTER_SD_Y
    xs = (np.arange(w, dtype=np.float32) / w - 0.5) / CENTER_SD_X
    summed *= mask * np.exp(-0.5 * ys[:, None] ** 2) * np.exp(-0.5 * xs[None, :] ** 2)
    y, x = np.unravel_index(int(np.argmax(summed)), summed.shape)
    peak = float(summed[y, x])
    if peak <= 0:
        return None
    # Hasta dónde llega el canto a izquierda y derecha: el ancho del testigo (la parte central de la ranura).
    row = response[max(0, y - 3):y + 4].max(axis=0)
    row = _smooth(row, max(3, w // 100))
    level = 0.35 * float(row[x])
    x0, x1 = x, x
    while x0 > max(0, x - w // 4) and row[x0] >= level:
        x0 -= 1
    while x1 < min(w - 1, x + w // 4) and row[x1] >= level:
        x1 += 1
    # Inclinación del canto: el borde de cada columna, ajustado a una recta.
    xs, ys = [], []
    for col in range(x0, x1 + 1, max(1, (x1 - x0) // 12)):
        window = response[max(0, y - 20):y + 21, col]
        if window.size:
            xs.append(col)
            ys.append(max(0, y - 20) + int(np.argmax(window)))
    angle = float(np.degrees(np.arctan(np.polyfit(xs, ys, 1)[0]))) if len(xs) >= 3 else 0.0
    contrast = peak / max(float(np.percentile(summed[summed > 0], 50)) if (summed > 0).any() else 1e-6, 1e-6)
    return {"x": int(x), "y": int(y), "x0": int(x0), "x1": int(x1), "angle": max(-MAX_TILT, min(MAX_TILT, angle)),
            "contrast": float(contrast)}


def find_twi(gray: np.ndarray) -> dict | None:
    """El testigo: fila de su canto y columnas que ocupa (su ancho dentro de la ranura)."""
    norm = _normalized(gray)
    edge = _strongest_edge(norm)
    if edge is None:
        return None
    return {"x0": edge["x0"], "x1": edge["x1"], "twi": edge["y"], "contrast": edge["contrast"], "rotation": 0.0}


# --- 2. Las tres líneas ----------------------------------------------------------------------

def _groove_slope(norm: np.ndarray, y_twi: int, xs: list[float], margin: int) -> tuple[float, bool]:
    """Inclinación de la ranura (px de x por px de y) siguiendo los bordes encontrados en dos tramos de filas
    por encima del testigo. 0 si no se puede seguir."""
    cv2 = _cv2()
    h, w = norm.shape
    slopes = []
    bands = [(y_twi - int(0.20 * h), y_twi - int(0.11 * h)), (y_twi - int(0.09 * h), y_twi - int(0.01 * h))]
    for x in xs:
        found = []
        for y0, y1 in bands:
            if y0 < 0 or y1 - y0 < 6:
                break
            gx = np.abs(cv2.Sobel(cv2.GaussianBlur(norm[y0:y1], (0, 0), 2.0), cv2.CV_32F, 1, 0, ksize=5).mean(axis=0))
            lo, hi = max(0, int(x) - 2 * margin), min(w, int(x) + 2 * margin + 1)
            if hi - lo < 3:
                break
            found.append((lo + int(np.argmax(gx[lo:hi])), (y0 + y1) / 2))
        if len(found) == 2:
            slopes.append((found[1][0] - found[0][0]) / (found[1][1] - found[0][1]))
    return (float(np.clip(np.median(slopes), -0.3, 0.3)), True) if slopes else (0.0, False)

def _trace(gx: np.ndarray, x: int, y_start: int, y_stop: int, sign: float) -> dict[int, float]:
    """Sigue un borde vertical hacia arriba (la ranura se curva con la rueda): en cada tramo de TRACE_STEP filas,
    el máximo del mismo signo a ±TRACE_SEARCH px del anterior. Devuelve {fila: x} de los tramos donde el borde
    sigue siendo claro (al menos un 30 % de lo que era junto al testigo)."""
    h, w = gx.shape
    start = abs(float(gx[max(0, y_start - TRACE_STEP):y_start + 1, max(0, x - 1):x + 2].mean())) or 1e-6
    points, cx = {}, float(x)
    for y in range(y_start, max(y_stop, TRACE_STEP), -TRACE_STEP):
        row = gx[y - TRACE_STEP:y].mean(axis=0) * sign
        lo, hi = max(0, int(round(cx)) - TRACE_SEARCH), min(w, int(round(cx)) + TRACE_SEARCH + 1)
        if hi - lo < 2:
            break
        j = lo + int(np.argmax(row[lo:hi]))
        if row[j] < 0.3 * start:
            continue
        # Subpíxel: parábola por los tres valores alrededor del máximo.
        if lo < j < hi - 1:
            a, b, c = row[j - 1], row[j], row[j + 1]
            denominator = a - 2 * b + c
            j = j + (0.5 * (a - c) / denominator if denominator else 0.0)
        cx = float(j)
        points[y] = cx
    return points


def _peaks(values: np.ndarray, offset: int, share: float = 0.25) -> list[tuple[int, float]]:
    """Máximos locales de |valores| por encima de `share` del mayor: (posición, valor con signo)."""
    magnitude = np.abs(values)
    if magnitude.size < 3 or magnitude.max() <= 0:
        return []
    level = share * float(magnitude.max())
    return [(offset + i, float(values[i])) for i in range(1, len(values) - 1)
            if magnitude[i] >= level and magnitude[i] >= magnitude[i - 1] and magnitude[i] >= magnitude[i + 1]]


def find_wall_lines(norm: np.ndarray, twi: dict) -> tuple[dict, list[str]]:
    """Las tres líneas a lo largo de la ranura (casi verticales en la foto), en las filas justo encima del
    testigo, donde se ve la pared de la ranura de lado:

        borde superior (rojo) │ canto del testigo (azul) │ nivel base (verde)

    - canto del testigo: el extremo del testigo que mira hacia la pared que se ve;
    - borde superior: el borde vertical más marcado de fuera del testigo, en ese lado (la arista del taco);
    - nivel base: el borde de signo contrario más marcado dentro del testigo (la base de la pared).
    Se mide la separación horizontal: base → testigo son 1,6 mm y base → borde superior, la profundidad."""
    cv2 = _cv2()
    h, w = norm.shape
    y_twi, x0, x1 = twi["twi"], twi["x0"], twi["x1"]
    width = max(8, x1 - x0)
    warnings: list[str] = []
    rows = norm[max(0, y_twi - int(0.12 * h)):max(1, y_twi - int(0.01 * h))]
    gx = cv2.Sobel(cv2.GaussianBlur(rows, (0, 0), 2.0), cv2.CV_32F, 1, 0, ksize=5).mean(axis=0)
    lo, hi = max(0, x0 - int(1.5 * width)), min(w, x1 + int(1.5 * width))
    peaks = _peaks(gx[lo:hi], lo)
    margin = max(4, width // 8)
    left = [p for p in peaks if p[0] < x0 - margin]
    right = [p for p in peaks if p[0] > x1 + margin]
    inside = [p for p in peaks if x0 + margin <= p[0] <= x1 - margin]
    strongest = lambda items: max(items, key=lambda p: abs(p[1])) if items else None  # noqa: E731
    candidates = [(side, strongest(items)) for side, items in (("left", left), ("right", right)) if items]
    side = max(candidates, key=lambda c: abs(c[1][1]))[0] if candidates else "left"
    edge = x0 if side == "left" else x1
    inward = 1 if side == "left" else -1

    # Borde superior (rojo): el borde vertical más marcado fuera del testigo, del lado de la pared. Es una arista
    # larga y limpia: en la foto etiquetada cae a ±1,4 px de la línea del técnico.
    top = candidates and max(candidates, key=lambda c: abs(c[1][1]))[1]
    if not top:
        top = None
        warnings.append("surface_not_found")
    face_prior = FACE_SHARE * width  # verde → azul: 1,6 mm, siempre la misma proporción del testigo
    top_x = top[0] if top is not None else edge - inward * 2 * face_prior
    # Base (verde): el siguiente borde marcado de signo contrario hacia dentro desde el rojo (el final de la pared
    # en sombra), a una distancia que dé entre 1 y 8,5 mm con la regla del testigo.
    near, far = (MIN_DEPTH / TWI_MM) * face_prior, (MAX_DEPTH / TWI_MM) * face_prior
    window = [p for p in peaks if near <= (p[0] - top_x) * inward <= far]
    signed = [p for p in window if top is None or np.sign(p[1]) != np.sign(top[1])]
    base = strongest(signed) or strongest(window)
    if base is None:
        warnings.append("floor_not_found")
    base_x = base[0] if base is not None else top_x + inward * 3 * face_prior
    face0 = face_prior

    # Rojo y verde se siguen a lo largo de la ranura: son paralelas, así que su separación es la misma en todas
    # las filas. Se toma la mediana (resiste a los tramos donde una se pierde) en lugar de un solo punto.
    full = cv2.Sobel(cv2.GaussianBlur(norm, (0, 0), 2.0), cv2.CV_32F, 1, 0, ksize=5)
    y_start, y_stop = max(TRACE_STEP, y_twi - int(0.01 * h)), max(0, y_twi - int(TRACE_SPAN * h))
    red = _trace(full, int(top_x), y_start, y_stop, np.sign(top[1]) if top is not None else 1.0) if top else {}
    green = _trace(full, int(base_x), y_start, y_stop, np.sign(base[1]) if base is not None else 1.0) if base else {}
    common = sorted(set(red) & set(green))
    distances = np.array([abs(green[y] - red[y]) for y in common])
    tracked = len(common) >= 6
    if tracked:
        total = float(np.median(distances))
        mad = float(np.median(np.abs(distances - total))) * 1.4826
        total_sd = max(mad / np.sqrt(len(distances)), 0.5)
    else:
        total, total_sd = abs(base_x - top_x), 3.0
        warnings.append("slope_not_found")
    face = face0
    # Posiciones en la fila del canto: verde donde se ha encontrado, rojo a `total` de ella (la mediana de toda la
    # ranura) y azul a 1,6 mm (`face`) de la verde, hacia el rojo.
    base_m = base_x
    top_m = base_m - inward * total
    edge = base_m - inward * face
    edge_sd = float(np.hypot(EDGE_PX_SD, total_sd))
    lines_sd = {"face_px": face, "wall_px": max(total - face, 0.0), "edge_sd_px": edge_sd, "slope_found": tracked}
    # Curvas para dibujar (fracciones de la foto): verde y roja seguidas, y la azul paralela a la verde a 1,6 mm.
    curves = {}
    if len(green) >= 3:
        curves["floor"] = [[round(x / w, 4), round(y / h, 4)] for y, x in sorted(green.items())]
        curves["twi"] = [[round((x - inward * face) / w, 4), round(y / h, 4)] for y, x in sorted(green.items())]
    if len(red) >= 3:
        curves["surface"] = [[round(x / w, 4), round(y / h, 4)] for y, x in sorted(red.items())]
    lines = {"axis": "x", "surface": top_m / w, "twi": edge / w, "floor": base_m / w, "_sd": lines_sd,
             "slope": 0.0, "curves": curves, "rows_tracked": len(common),
             "y_measure": y_twi / h, "twi_y": y_twi / h,
             "y": [max(0.0, y_stop / h), min(1.0, (y_twi + 0.1 * h) / h)]}
    return lines, warnings


def line_ratio(surface: float, twi: float, floor: float) -> float | None:
    """Lo que queda de pared por encima del testigo entre lo que mide el testigo (base → canto)."""
    face = floor - twi
    if face == 0:
        return None
    ratio = (twi - surface) / face  # igual a izquierda o a derecha: los signos se cancelan
    # Negativo: la superficie ya está por debajo del canto del testigo (rueda por debajo de 1,6 mm).
    return None if ratio < -0.5 else ratio


def depth_from_lines(surface: float, twi: float, floor: float, scale: float | None = None) -> float | None:
    """mm de la ranura con las tres líneas (en la misma unidad: px o fracción de la foto). `scale` = k de la
    calibración (por defecto, la guardada)."""
    ratio = line_ratio(surface, twi, floor)
    if ratio is None:
        return None
    k = load_calibration()["scale"] if scale is None else scale
    return round(min(max(TWI_MM * (1 + k * ratio), MIN_DEPTH), MAX_DEPTH), 1)


def sigma_mm(depth: float | None, face_px: float, wall_px: float, edge_sd_px: float, warnings: list[str]) -> float:
    """Incertidumbre (1 desviación, mm) de una ranura: la profundidad es 1,6 × (base→borde) / (base→canto), así
    que su error relativo es el de las dos distancias medidas. Pocos px entre la base y el canto → mucho error.
    Una línea supuesta (no encontrada) no mide nada: incertidumbre de todo el rango."""
    if depth is None or any(w.endswith("_not_found") and w != "slope_not_found" for w in warnings):
        return (MAX_DEPTH - MIN_DEPTH) / 2
    face, total = max(face_px, 1.0), max(face_px + wall_px, 1.0)
    return round(float(depth * np.hypot(edge_sd_px / face, edge_sd_px / total)), 2)


def confidence_of(sigma: float) -> str:
    return "high" if sigma <= 0.8 else "medium" if sigma <= 1.5 else "low"


def apply_tyre_prior(readings: list[dict]) -> list[dict]:
    """Prior de la rueda. Las ranuras de una rueda se parecen (±2 mm) y ninguna sale de 1–8,5 mm:

    1. media de la rueda, ponderando cada ranura por lo segura que es (1 / σ²);
    2. cada ranura se acerca a esa media tanto más cuanto menos segura es (media de las dos, ponderada por
       1 / σ² y 1 / 1 mm²), y queda como mucho a ±2 mm de ella y dentro de 1–8,5 mm;
    3. una ranura sin medida toma la media de la rueda.

    Devuelve copias con `depth_mm` final, `raw_depth_mm` (lo de la foto), `sigma_mm` final y `prior: true` si se
    ha movido. Con una sola ranura medida, solo se aplica el rango."""
    measured = [r for r in readings if r.get("depth_mm") is not None]
    if not measured:
        return [dict(r) for r in readings]
    sigma = lambda r: max(float(r.get("sigma_mm") or 1.5), 0.1)  # noqa: E731
    weights = [1 / sigma(r) ** 2 for r in measured]
    mean = float(np.average([r["depth_mm"] for r in measured], weights=weights))
    tau = 1 / PRIOR_SD_MM ** 2
    out = []
    for reading in readings:
        item = dict(reading)
        raw = item.get("depth_mm")
        if raw is None:
            final, final_sd = mean, PRIOR_SD_MM
        else:
            w = 1 / sigma(item) ** 2
            final = (raw * w + mean * tau) / (w + tau) if len(measured) > 1 else raw
            final_sd = (1 / np.sqrt(w + tau)) if len(measured) > 1 else sigma(item)
        final = min(max(final, mean - PRIOR_WINDOW_MM, MIN_DEPTH), mean + PRIOR_WINDOW_MM, MAX_DEPTH)
        final = round(float(final), 1)
        item.update(depth_mm=final, raw_depth_mm=raw, sigma_mm=round(float(final_sd), 2))
        if raw is None or abs(final - raw) >= 0.05:
            item["prior"] = True
        out.append(item)
    return out


def fit_scale(ratios: list[float], depths: list[float]) -> dict:
    """k por mínimos cuadrados: profundidad / 1,6 − 1 = k × ratio."""
    r, y = np.array(ratios, float), np.array(depths, float) / TWI_MM - 1
    scale = float(r @ y / (r @ r)) if (r @ r) > 0 else 1.0
    predicted = TWI_MM * (1 + scale * r)
    return {"scale": round(scale, 3), "n": len(r),
            "mae_mm": round(float(np.abs(predicted - np.array(depths)).mean()), 2)}


# --- 3. Foto completa ------------------------------------------------------------------------

def _read(path_or_bytes) -> np.ndarray | None:
    cv2 = _cv2()
    if isinstance(path_or_bytes, (bytes, bytearray)):
        data = np.frombuffer(path_or_bytes, np.uint8)
        image = cv2.imdecode(data, cv2.IMREAD_COLOR) if data.size else None
        if image is None and data.size:
            from io import BytesIO

            image = _read_heic(BytesIO(bytes(path_or_bytes)))  # fotos HEIC del iPhone
    else:
        image = cv2.imread(str(path_or_bytes), cv2.IMREAD_COLOR)
        if image is None and str(path_or_bytes).lower().endswith(".heic"):
            image = _read_heic(path_or_bytes)
    return image


def _read_heic(path) -> np.ndarray | None:
    try:
        import pillow_heif
        from PIL import Image

        pillow_heif.register_heif_opener()
        return _cv2().cvtColor(np.array(Image.open(path).convert("RGB")), _cv2().COLOR_RGB2BGR)
    except Exception:  # noqa: BLE001
        return None


def measure_groove(image_or_path, zone: str | None = None, calibration: dict | None = None) -> dict:
    """mm de la ranura de la foto y dónde están sus tres líneas.

    Devuelve `{depth_mm, ratio, scale, lines: {axis: "x", surface, twi, floor (posición horizontal, fracción del
    ancho de `frame`), y: [y0, y1] (tramo donde se dibujan), twi_y}, groove: [x0, x1] (el testigo), confidence
    (low | medium | high), warnings, frame}` donde `frame` es la foto original (BGR, sin girar). Nunca lanza."""
    image = image_or_path if isinstance(image_or_path, np.ndarray) else _read(image_or_path)
    if image is None:
        return {"depth_mm": None, "lines": None, "groove": None, "rotation": 0.0, "confidence": "low",
                "warnings": ["invalid_image"], "frame": None, "zone": zone}
    cv2 = _cv2()
    small = _resize(image, ANALYSIS_SIDE)
    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    h, w = gray.shape
    warnings: list[str] = []
    twi = find_twi(gray)
    if twi is None:
        twi = {"x0": int(w * 0.45), "x1": int(w * 0.55), "twi": h // 2, "contrast": 0.0, "rotation": 0.0}
        warnings.append("twi_not_found")
    elif twi["contrast"] < 2.0:
        warnings.append("twi_edge_weak")
    lines, line_warnings = find_wall_lines(_normalized(gray), twi)
    warnings += line_warnings
    calibration = calibration or load_calibration()
    ratio = line_ratio(lines["surface"], lines["twi"], lines["floor"])
    depth = depth_from_lines(lines["surface"], lines["twi"], lines["floor"], calibration["scale"])
    if depth is None:
        warnings.append("lines_inconsistent")
    sd = lines.pop("_sd")
    sigma = sigma_mm(depth, sd["face_px"], sd["wall_px"], sd["edge_sd_px"], warnings)
    if "twi_edge_weak" in warnings or "twi_not_found" in warnings:
        sigma = max(sigma, 1.6)
    return {
        "depth_mm": depth,
        "sigma_mm": sigma,
        "ratio": None if ratio is None else round(ratio, 3),
        "scale": calibration["scale"],
        "lines": {key: ([round(v, 4) for v in value] if isinstance(value, list) else
                        value if isinstance(value, (str, dict, bool, int)) else round(value, 4))
                  for key, value in lines.items()},
        "groove": [round(twi["x0"] / w, 4), round(twi["x1"] / w, 4)],
        "rotation": 0.0,
        "confidence": confidence_of(sigma),
        "warnings": warnings,
        "frame": _resize(image, FRAME_SIDE),
        "zone": zone,
    }


def frame_jpeg(frame: np.ndarray | None, quality: int = 88) -> bytes | None:
    if frame is None:
        return None
    cv2 = _cv2()
    ok, buffer = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, quality])
    return buffer.tobytes() if ok else None


def draw(result: dict) -> np.ndarray | None:
    """Foto con las tres líneas como las marca el técnico: borde superior (rojo), canto del testigo (azul) y
    nivel base (verde)."""
    cv2 = _cv2()
    frame = result.get("frame")
    if frame is None:
        return None
    image = frame.copy()
    h, w = image.shape[:2]
    lines = result.get("lines") or {}
    y0, y1 = (int(v * h) for v in lines.get("y", [0.3, 0.7]))
    slope, y_m = lines.get("slope", 0.0) * w / h, lines.get("y_measure", 0.5) * h
    for key, colour in (("surface", (40, 40, 230)), ("twi", (230, 90, 30)), ("floor", (60, 200, 60))):
        if key in lines:
            x = lines[key] * w
            s_ = 0.0 if key == "twi" else slope  # el canto del testigo es vertical
            ya, yb = (int(lines.get("twi_y", 0.5) * h), y1) if key == "twi" else (y0, y1)
            cv2.line(image, (int(x + s_ * (ya - y_m)), ya), (int(x + s_ * (yb - y_m)), yb), colour, 4)
    cv2.line(image, (0, int(y_m)), (w, int(y_m)), (255, 255, 255), 1)
    label = f"{result['depth_mm']} mm" if result.get("depth_mm") is not None else "sin medida"
    cv2.putText(image, label, (20, 60), cv2.FONT_HERSHEY_SIMPLEX, 1.8, (255, 255, 255), 4)
    return image


# --- CLI ------------------------------------------------------------------------------------

def _truth(path: Path) -> tuple[dict[str, float], dict[str, str]]:
    """{foto: mm medidos} y {foto: rueda} (las ranuras de una misma rueda comparten el prior)."""
    with path.open(encoding="utf-8-sig", newline="") as handle:
        rows = [row for row in csv.DictReader(handle) if (row.get("depth_mm") or "").strip()]
    return ({row["file"]: float(row["depth_mm"].replace(",", ".")) for row in rows},
            {row["file"]: (row.get("tyre") or row["file"]).strip() for row in rows})


def _mae(rows: list[dict], key: str = "depth_mm") -> float | None:
    errors = [abs(r[key] - r["real_mm"]) for r in rows if r.get(key) is not None and r.get("real_mm") is not None]
    return round(float(np.mean(errors)), 2) if errors else None


def main() -> None:
    parser = argparse.ArgumentParser(description="Profundidad de una ranura con su testigo de 1,6 mm (OpenCV)")
    parser.add_argument("photo", nargs="?", type=Path)
    parser.add_argument("--input", type=Path, help="carpeta de fotos")
    parser.add_argument("--truth", type=Path, help="CSV file,depth_mm (mm medidos con el pie de rey)")
    parser.add_argument("--debug", type=Path, help="carpeta donde guardar las fotos con las líneas")
    parser.add_argument("--fit", action="store_true", help="ajusta k con las fotos medidas (sin avisos)")
    parser.add_argument("--write", action="store_true", help=f"con --fit, guarda k en {CALIBRATION_FILE.name}")
    args = parser.parse_args()
    photos = [args.photo] if args.photo else sorted(p for p in args.input.iterdir() if p.suffix.lower() in SUFFIXES)
    truth, tyres = _truth(args.truth) if args.truth else ({}, {})
    calibration = dict(IDENTITY) if args.fit else load_calibration()
    results, ratios, depths = [], [], []
    for photo in photos:
        result = measure_groove(photo, calibration=calibration)
        if photo.name in truth and result.get("ratio") is not None and not result["warnings"]:
            ratios.append(result["ratio"])
            depths.append(truth[photo.name])
        results.append((photo, result))
        if args.debug:
            args.debug.mkdir(parents=True, exist_ok=True)
            image = draw(result)
            if image is not None:
                _cv2().imwrite(str(args.debug / f"{photo.stem}.jpg"), image)
    if args.fit:
        if not ratios:
            raise SystemExit("hace falta al menos una foto medida y sin avisos para ajustar k")
        calibration = {**fit_scale(ratios, depths), "calibrated": True}
        if args.write:
            CALIBRATION_FILE.write_text(json.dumps({k: calibration[k] for k in ("scale", "n", "mae_mm")}, indent=2) + "\n",
                                        encoding="utf-8")
    # mm con la k final y, por rueda, con el prior de ±2 mm alrededor de las ranuras fiables.
    report = []
    for photo, result in results:
        lines = result.get("lines")
        depth = (depth_from_lines(lines["surface"], lines["twi"], lines["floor"], calibration["scale"])
                 if lines else None)
        report.append({"file": photo.name, "tyre": tyres.get(photo.name, photo.name),
                       **{k: v for k, v in result.items() if k != "frame"}, "depth_mm": depth,
                       "real_mm": truth.get(photo.name)})
    by_tyre: dict[str, list[dict]] = {}
    for row in report:
        by_tyre.setdefault(row["tyre"], []).append(row)
    for rows in by_tyre.values():
        for row, prior in zip(rows, apply_tyre_prior(rows)):
            row["prior_mm"] = prior["depth_mm"]
            row["prior_applied"] = bool(prior.get("prior"))
    summary = {"photos": len(report), "measured": sum(r["depth_mm"] is not None for r in report),
               "scale": calibration["scale"], "mae_mm": _mae(report), "mae_with_prior_mm": _mae(report, "prior_mm")}
    if args.fit:
        summary["fit"] = {k: calibration[k] for k in ("scale", "n", "mae_mm")}
    print(json.dumps({"summary": summary, "photos": report}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
