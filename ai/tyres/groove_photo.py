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
    summed *= mask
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


def find_groove(gray: np.ndarray) -> dict | None:
    """Gira la foto para que el canto del testigo quede horizontal (la ranura en vertical) y devuelve dónde
    está: fila del canto y columnas del testigo, en la foto ya girada."""
    norm = _normalized(gray)
    edge = _strongest_edge(norm)
    if edge is None:
        return None
    # No se endereza: el canto sale inclinado por la perspectiva, no porque la ranura lo esté (girar la foto
    # torcería la ranura). Las líneas se miden en el centro del testigo, donde la inclinación apenas cuenta.
    return {"x0": edge["x0"], "x1": edge["x1"], "twi": edge["y"], "contrast": edge["contrast"],
            "score": edge["contrast"], "rotation": 0.0, "mark_above": _mark_above(norm, edge)}


def _mark_above(norm: np.ndarray, edge: dict) -> bool:
    """Hacia dónde mira la foto. La cara del testigo (la de 1,6 mm) lleva una marca redonda moldeada: si se ve
    por encima del canto, la foto está hecha desde el otro lado (cara del testigo arriba y fondo abajo)."""
    cv2 = _cv2()
    h, w = norm.shape
    width = max(10, edge["x1"] - edge["x0"])
    x0, x1 = max(0, edge["x0"]), min(w, edge["x1"])
    span = int(min(h * 0.18, width * 1.2))
    image = cv2.GaussianBlur((np.clip(norm, 0, 1) * 255).astype(np.uint8), (0, 0), 1.5)

    def circles(y0: int, y1: int) -> float:
        crop = image[max(0, y0):max(0, y1), x0:x1]
        if crop.shape[0] < 12 or crop.shape[1] < 12:
            return 0.0
        found = cv2.HoughCircles(crop, cv2.HOUGH_GRADIENT, dp=1.2, minDist=width, param1=60, param2=14,
                                 minRadius=max(3, width // 14), maxRadius=max(6, width // 4))
        return 0.0 if found is None else float(len(found[0]))

    return circles(edge["y"] - span, edge["y"] - 4) > circles(edge["y"] + 4, edge["y"] + span)


# --- 2. Las tres líneas ----------------------------------------------------------------------

def _first_crossing(profile: np.ndarray, start: int, stop: int, level: float, below: bool) -> int | None:
    """Primera posición entre `start` y `stop` (en ese sentido) donde el perfil cruza `level`."""
    step = 1 if stop >= start else -1
    for i in range(start, stop, step):
        if 0 <= i < len(profile) and ((profile[i] < level) if below else (profile[i] > level)):
            return i
    return None


def find_lines(norm: np.ndarray, groove: dict) -> tuple[dict, list[str]]:
    """Filas (px) de superficie, canto del testigo y fondo a lo largo de la ranura ya enderezada."""
    h, w = norm.shape
    width = max(4, groove["x1"] - groove["x0"])
    # El perfil se toma en el centro del testigo; los extremos tocan las paredes de la ranura.
    band = norm[:, int(groove["x0"] + 0.15 * width):int(groove["x1"] - 0.15 * width) + 1]
    profile = _smooth(np.median(band, axis=1), max(3, h // 150))
    twi = int(groove["twi"])
    reach = int(h * 0.3)  # las dos caras miden unos pocos mm: no se busca más lejos
    warnings: list[str] = []
    if groove.get("contrast", 0) < 2.0:
        warnings.append("twi_edge_weak")

    edge = twi
    steps = np.abs(np.gradient(_smooth(profile, max(3, h // 80))))
    skip = max(5, h // 60)  # justo al lado del canto todavía está su propio borde

    def next_step(start: int, direction: int) -> int | None:
        """El siguiente cambio de brillo marcado desde `start` en esa dirección (+1 abajo, −1 arriba)."""
        lo, hi = (start + skip, start + reach) if direction > 0 else (start - reach, start - skip)
        lo, hi = max(0, lo), min(h, hi)
        if hi - lo < 4:
            return None
        window = steps[lo:hi]
        if float(window.max()) < 0.2 * float(steps[max(0, edge - skip):edge + skip].max() or 1):
            return None
        # El primer pico claro desde `start` (no el más fuerte de la ventana: ese puede ser otro borde más lejos).
        level = 0.45 * float(window.max())
        peaks = [i for i in range(1, len(window) - 1)
                 if window[i] >= level and window[i] >= window[i - 1] and window[i] >= window[i + 1]]
        if not peaks:
            return lo + int(np.argmax(window))
        return lo + (min(peaks) if direction > 0 else max(peaks))

    # Desde delante del testigo los dos bordes de la cara del testigo van de claro a oscuro (cara clara →
    # testigo → fondo): si por encima del borde más fuerte hay otro casi igual de marcado, el más fuerte era el
    # fondo y el de arriba es el canto. Si no, hacia dónde mira la foto lo dice la marca redonda del testigo.
    cols = slice(int(groove["x0"] + 0.15 * width), int(groove["x1"] - 0.15 * width) + 1)
    signed = _smooth(_edge_response(norm)[:, cols].mean(axis=1), max(3, h // 150))
    lo, hi = max(0, edge - reach), max(0, edge - skip)
    floor = None
    if hi - lo > 4 and float(signed[lo:hi].max()) >= 0.45 * float(signed[edge]):
        floor, edge = edge, lo + int(np.argmax(signed[lo:hi]))
    mark_above = floor is None and bool(groove.get("mark_above"))
    if not mark_above:
        # Foto desde delante del testigo: cara clara (lo que queda de dibujo) arriba, canto, cara del testigo
        # (1,6 mm) abajo y luego el fondo.
        surface = next_step(edge, -1)
        floor = floor if floor is not None else next_step(edge, +1)
        if surface is None:
            warnings.append("surface_not_found")
        if floor is None:
            warnings.append("floor_not_found")
        if surface is None and floor is None:
            surface, floor = max(0, edge - h // 10), min(h - 1, edge + h // 10)
        elif surface is None:
            surface = max(0, edge - (floor - edge))  # caras iguales (≈ 3,2 mm) hasta que el técnico la mueva
        elif floor is None:
            floor = min(h - 1, edge + (edge - surface))
        lines = {"surface": surface, "twi": edge, "floor": floor}
    else:
        # Desde el otro lado: el canto es donde el testigo toca el fondo; por encima, su cara (1,6 mm) y luego
        # la pared que queda hasta la superficie.
        top = next_step(edge, -1)
        if top is None:
            warnings.append("twi_top_not_found")
            top = max(0, edge - h // 10)
        surface = next_step(top, -1)
        if surface is None:
            warnings.append("surface_not_found")
            surface = max(0, top - (edge - top))
        lines = {"surface": surface, "twi": top, "floor": edge}
    return {key: int(value) for key, value in lines.items()}, warnings


def line_ratio(surface: float, twi: float, floor: float) -> float | None:
    """Alto de la cara clara (lo que queda por encima del testigo) entre alto de la cara del testigo."""
    face = floor - twi
    if face <= 0 or twi - surface < -0.5 * face:
        return None
    # Negativo: la superficie ya está por debajo del canto del testigo (rueda por debajo de 1,6 mm).
    return (twi - surface) / face


def depth_from_lines(surface: float, twi: float, floor: float, scale: float | None = None) -> float | None:
    """mm de la ranura con las tres líneas (en la misma unidad: px o fracción de la foto). `scale` = k de la
    calibración (por defecto, la guardada)."""
    ratio = line_ratio(surface, twi, floor)
    if ratio is None:
        return None
    k = load_calibration()["scale"] if scale is None else scale
    return round(min(max(TWI_MM * (1 + k * ratio), MIN_DEPTH), MAX_DEPTH), 1)


def apply_tyre_prior(readings: list[dict]) -> list[dict]:
    """Prior de la rueda: si alguna ranura se ha medido con confianza alta (o el técnico ha colocado sus
    líneas), las demás no pueden separarse más de ±2 mm de ella (de su mediana si hay varias). Devuelve copias
    con `depth_mm` recortado y `prior: true` en las que se han movido; sin ninguna fiable, no cambia nada."""
    anchors = [r["depth_mm"] for r in readings
               if r.get("depth_mm") is not None and (r.get("confidence") == "high" or r.get("adjusted"))]
    if not anchors:
        return [dict(r) for r in readings]
    anchor = float(np.median(anchors))
    out = []
    for reading in readings:
        item = dict(reading)
        depth = item.get("depth_mm")
        trusted = item.get("confidence") == "high" or item.get("adjusted")
        guessed = any(w.endswith("_not_found") for w in item.get("warnings") or [])
        if not trusted and (depth is None or guessed):
            # Alguna línea no se encontró y se supuso: el número no vale más que lo que dicen las ranuras fiables.
            item.update(depth_mm=round(anchor, 1), prior=True, raw_depth_mm=depth)
        elif depth is not None and not trusted:
            clipped = round(min(max(depth, anchor - PRIOR_WINDOW_MM, MIN_DEPTH), anchor + PRIOR_WINDOW_MM, MAX_DEPTH), 1)
            if clipped != depth:
                item.update(depth_mm=clipped, prior=True, raw_depth_mm=depth)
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

    Devuelve `{depth_mm, lines: {surface, twi, floor} (fracción 0–1 de la altura de `frame`), groove: [x0, x1]
    (fracción del ancho), rotation, confidence (low | medium | high), warnings, frame}` donde `frame` es la foto
    enderezada (BGR) sobre la que se pintan las líneas. Nunca lanza."""
    image = image_or_path if isinstance(image_or_path, np.ndarray) else _read(image_or_path)
    if image is None:
        return {"depth_mm": None, "lines": None, "groove": None, "rotation": 0.0, "confidence": "low",
                "warnings": ["invalid_image"], "frame": None, "zone": zone}
    cv2 = _cv2()
    small = _resize(image, ANALYSIS_SIDE)
    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    warnings: list[str] = []
    groove = find_groove(gray)
    if groove is None:
        h, w = gray.shape
        groove = {"x0": int(w * 0.35), "x1": int(w * 0.65), "contrast": 0.0, "score": 0.0, "rotation": 0.0}
        warnings.append("groove_not_found")
    norm = rotate(_normalized(gray), groove["rotation"])
    lines, line_warnings = find_lines(norm, groove)
    warnings += line_warnings
    h, w = norm.shape
    calibration = calibration or load_calibration()
    ratio = line_ratio(lines["surface"], lines["twi"], lines["floor"])
    depth = depth_from_lines(lines["surface"], lines["twi"], lines["floor"], calibration["scale"])
    if depth is None:
        warnings.append("lines_inconsistent")
    serious = {"groove_not_found", "surface_not_found", "floor_not_found", "lines_inconsistent", "twi_edge_weak"}
    issues = len(serious & set(warnings))
    confidence = "high" if issues == 0 and groove["contrast"] > 0.15 else "medium" if issues <= 1 else "low"
    return {
        "depth_mm": depth,
        "ratio": None if ratio is None else round(ratio, 3),
        "scale": calibration["scale"],
        "lines": {key: round(value / h, 4) for key, value in lines.items()},
        "groove": [round(groove["x0"] / w, 4), round(groove["x1"] / w, 4)],
        "rotation": groove["rotation"],
        "confidence": confidence,
        "warnings": warnings,
        "frame": rotate(_resize(image, FRAME_SIDE), groove["rotation"]),
        "zone": zone,
    }


def frame_jpeg(frame: np.ndarray | None, quality: int = 88) -> bytes | None:
    if frame is None:
        return None
    cv2 = _cv2()
    ok, buffer = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, quality])
    return buffer.tobytes() if ok else None


def draw(result: dict) -> np.ndarray | None:
    """Foto enderezada con la ranura (cian) y las tres líneas: superficie (verde), canto (amarillo), fondo (rojo)."""
    cv2 = _cv2()
    frame = result.get("frame")
    if frame is None:
        return None
    image = frame.copy()
    h, w = image.shape[:2]
    if result.get("groove"):
        for x in result["groove"]:
            cv2.line(image, (int(x * w), 0), (int(x * w), h), (255, 255, 0), 2)
    colours = {"surface": (0, 200, 0), "twi": (0, 220, 255), "floor": (0, 0, 255)}
    for key, y in (result.get("lines") or {}).items():
        cv2.line(image, (0, int(y * h)), (w, int(y * h)), colours[key], 3)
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
