"""Profundidad del dibujo (interior, centro y exterior) desde un vídeo de la banda con el flash.

Revisión automática: en lugar de la foto de la banda y el pie de rey, el operario graba 5–15 s de la
banda con la linterna del móvil encendida, moviendo el móvil despacio de un lado a otro.

Cómo se estima (aproximado: ver «Límites»):

1. Fotogramas. ~40 candidatos repartidos por el vídeo; se quedan los más nítidos (varianza del
   laplaciano) y bien expuestos, separados en el tiempo para tener ángulos distintos. La idea de
   quedarse con los fotogramas más nítidos y usar la dispersión entre estimaciones como confianza
   sale de github.com/Ishan-Bhargava/nsd_tbr_depth (vídeo → mm, pero para camión y con pesos privados).
2. Perfil con el flash. Con la luz pegada a la cámara, el fondo de una ranura profunda recibe menos
   luz ambiente y menos rebotes que los tacos, y al inclinar el móvil asoma la pared, que se ve como
   una franja oscura. Se quita la caída de luz del flash (división por la imagen muy desenfocada), se
   gira el fotograma para dejar las ranuras longitudinales en vertical y se saca el perfil transversal
   (mediana por filas). Cada valle del perfil es una ranura: contraste respecto a los tacos de al lado,
   anchura y posición.
3. Paralaje. Al moverse el móvil, la anchura aparente de una ranura cambia: cuanto más profunda, más
   cambia (asoma más pared). Se mide la variación entre fotogramas en cada zona.
4. Zonas. Tercio izquierdo, central y derecho de la banda → interior, centro y exterior según la rueda
   (la misma convención que `tread_ai.orient`: foto desde delante de la rueda).
5. Milímetros. Gemini mira los mejores fotogramas con las referencias que trae el neumático (testigos
   de 1,6 mm, laminillas, dibujo nuevo de unos 8 mm) y da los mm de cada zona; el perfil del flash
   corrige la forma (qué zona está más gastada). Sin Gemini, el índice del flash pasa a mm con la recta
   de `data/tread_video_calibration.json` (`python -m ai.tyres.tread_video calibrate`) o, si no
   existe, con una recta por defecto marcada como no calibrada.

Límites: es una estimación (se espera ±1–1,5 mm sin calibrar), no un profundímetro. Cerca de los
umbrales manda el pie de rey: por eso `confidence` y los avisos viajan con el resultado y el operario
puede corregir los mm antes de pasar de rueda.

Uso:
    python -m ai.tyres.tread_video measure banda.webm --position di [--no-gemini] [--debug carpeta/]
    python -m ai.tyres.tread_video calibrate --input videos/ --truth medidas.csv [--write]
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import os
import tempfile
import warnings as py_warnings
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import numpy as np

from .tread import tread_status, wear_pattern
from .tread_ai import LEFT_POSITIONS

ZONES = ("inner_mm", "center_mm", "outer_mm")
CALIBRATION_FILE = Path(__file__).resolve().parent / "data" / "tread_video_calibration.json"
# Recta por defecto índice del flash → mm, sin calibrar: contraste 0,05 ≈ 1,8 mm, 0,40 ≈ 7,4 mm.
DEFAULT_CALIBRATION = {"slope_mm": 16.0, "intercept_mm": 1.0, "calibrated": False}

N_CANDIDATES = 40          # fotogramas candidatos repartidos por el vídeo
N_FRAMES = 8               # fotogramas que se analizan
N_GEMINI_FRAMES = 4        # fotogramas que se envían a Gemini
MIN_FRAMES = 3             # menos fotogramas útiles = no se mide con el flash
FRAME_SIDE = 1280          # lado mayor de los fotogramas que se guardan (foto de banda y Gemini)
ANALYSIS_SIDE = 640        # lado mayor para el análisis del perfil
MIN_CONTRAST = 0.06        # valle más claro que esto no es una ranura
MIN_WIDTH, MAX_WIDTH = 0.012, 0.25   # anchura de una ranura, en fracción de la banda
PARALLAX_WEIGHT = 0.15     # peso del paralaje en el índice de cada zona (heurístico, ver calibración)
MM_PER_INDEX = 10.0        # cuántos mm separa una diferencia de 1 en el índice entre zonas
MAX_DEV_MM = 2.0           # el perfil del flash no mueve una zona más de esto respecto a la media
MAX_MM = 10.0
VIDEO_SUFFIXES = {"video/webm": ".webm", "video/mp4": ".mp4", "video/quicktime": ".mov"}


def _cv2():
    import cv2  # opencv-python-headless; import tardío para que el resto de ai/tyres no lo necesite

    return cv2


# --- 1. Fotogramas ------------------------------------------------------------------------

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


def read_frames(path: str | Path, n_candidates: int = N_CANDIDATES) -> list[np.ndarray]:
    """Fotogramas candidatos (BGR) repartidos por todo el vídeo, leídos en orden (buscar por
    posición no es fiable en WebM)."""
    cv2 = _cv2()
    path = Path(path)
    total = _count_frames(path)
    if total <= 0:
        return []
    wanted = set(np.linspace(0, total - 1, min(total, n_candidates)).round().astype(int).tolist())
    cap = cv2.VideoCapture(str(path))
    frames, index = [], 0
    while cap.isOpened() and index <= max(wanted):
        if not cap.grab():
            break
        if index in wanted:
            ok, frame = cap.retrieve()
            if ok and frame is not None:
                frames.append(_resize(frame, FRAME_SIDE))
        index += 1
    cap.release()
    return frames


def frame_quality(frame: np.ndarray) -> float:
    """Nitidez (varianza del laplaciano) penalizada por zonas quemadas por el flash o por oscuridad."""
    cv2 = _cv2()
    gray = cv2.cvtColor(_resize(frame, ANALYSIS_SIDE), cv2.COLOR_BGR2GRAY)
    sharpness = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    burnt = float((gray >= 250).mean())
    dark = gray.mean() < 30
    return sharpness * (1 - min(burnt * 3, 0.9)) * (0.3 if dark else 1.0)


def select_frames(frames: list[np.ndarray], n: int = N_FRAMES) -> list[tuple[int, np.ndarray, float]]:
    """Los `n` mejores fotogramas, separados en el tiempo (ángulos distintos para el paralaje), en orden."""
    scored = sorted(((frame_quality(f), i) for i, f in enumerate(frames)), reverse=True)
    gap = max(1, len(frames) // (2 * n))
    chosen: list[tuple[float, int]] = []
    for score, i in scored:
        if score <= 0:
            continue
        if all(abs(i - j) >= gap for _, j in chosen):
            chosen.append((score, i))
        if len(chosen) == n:
            break
    return [(i, frames[i], score) for score, i in sorted(chosen, key=lambda item: item[1])]


# --- 2. Perfil de las ranuras con el flash ------------------------------------------------

def _smooth(values: np.ndarray, size: int) -> np.ndarray:
    size = max(1, size | 1)
    if size == 1:
        return values
    padded = np.pad(values, size // 2, mode="edge")
    return np.convolve(padded, np.ones(size) / size, mode="valid")


def flash_normalized(gray: np.ndarray) -> np.ndarray:
    """Divide por la iluminación de baja frecuencia: tacos ≈ 1, ranuras < 1, sin la caída del flash."""
    cv2 = _cv2()
    sigma = max(gray.shape) / 12
    light = cv2.GaussianBlur(gray, (0, 0), sigma) + 1.0
    return gray / light


def _rotate(image: np.ndarray, degrees: float) -> np.ndarray:
    cv2 = _cv2()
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


def band_range(norm: np.ndarray) -> tuple[int, int]:
    """Columnas de la banda: la zona con textura (tacos, ranuras, laminillas) más ancha del encuadre.
    Fuera queda el flanco liso, la llanta o el fondo. Si no se distingue, todo el ancho."""
    texture = norm.std(axis=0)
    texture = _smooth(texture, len(texture) // 8)  # que una ranura (oscura y uniforme) no parta la banda
    above = texture >= 0.4 * texture.max()
    best, start = (0, len(texture)), None
    widest = 0
    for i, flag in enumerate(np.append(above, False)):
        if flag and start is None:
            start = i
        elif not flag and start is not None:
            if i - start > widest:
                widest, best = i - start, (start, i)
            start = None
    return best if widest >= 0.25 * len(texture) else (0, len(texture))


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
        left = p[max(0, i - window):i].max()
        right = p[i + 1:i + 1 + window].max()
        shoulder = min(left, right)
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
            found.append({"x": i / n, "contrast": float(contrast), "width": float(width)})
    kept = []
    for groove in sorted(found, key=lambda g: g["contrast"], reverse=True):  # supresión de no máximos
        if all(abs(groove["x"] - other["x"]) >= 0.06 for other in kept):
            kept.append(groove)
    return sorted(kept[:5], key=lambda g: g["x"])


def zone_values(grooves: list[dict], key: str) -> list[float | None]:
    """Máximo de `key` de las ranuras de cada tercio de la banda (izquierda, centro, derecha de la imagen)."""
    zones: list[float | None] = []
    for k in range(3):
        values = [g[key] for g in grooves if k / 3 <= g["x"] < (k + 1) / 3 or (k == 2 and g["x"] == 1)]
        zones.append(max(values) if values else None)
    return zones


def tread_profile(frame: np.ndarray) -> dict | None:
    """Ranuras de un fotograma. Prueba las dos orientaciones posibles de las ranuras y se queda con la
    que da valles más marcados (las ranuras longitudinales son continuas y destacan en la mediana)."""
    cv2 = _cv2()
    gray = cv2.cvtColor(_resize(frame, ANALYSIS_SIDE), cv2.COLOR_BGR2GRAY).astype(np.float32)
    norm = flash_normalized(gray)
    angle = _dominant_angle(norm)
    best = None
    for candidate in sorted({round(_wrap(sign * angle + extra), 1) for sign in (1, -1) for extra in (0, 90)}):
        rotated = _rotate(norm, candidate)
        h, w = rotated.shape
        crop = rotated[int(h * 0.15):int(h * 0.85), int(w * 0.08):int(w * 0.92)]
        x0, x1 = band_range(crop)
        band = crop[:, x0:x1]
        grooves = find_grooves(np.median(band, axis=0))
        strength = sum(g["contrast"] for g in grooves[:4])
        if grooves and (best is None or strength > best["strength"]):
            best = {"rotation": candidate, "band": (x0, x1), "grooves": grooves, "strength": strength,
                    "contrast": zone_values(grooves, "contrast"), "width": zone_values(grooves, "width")}
    return best


# --- 3. Vídeo completo: índice del flash por zona -----------------------------------------

def _fill(values: list[float | None]) -> list[float] | None:
    """Zona sin ranura detectada: la media de las otras (si no hay ninguna, no hay medida)."""
    known = [v for v in values if v is not None and not math.isnan(v)]
    if not known:
        return None
    mean = sum(known) / len(known)
    return [mean if v is None or math.isnan(v) else v for v in values]


def flash_index(profiles: list[dict]) -> dict | None:
    """Índice por zona (izquierda, centro, derecha de la imagen): contraste mediano entre fotogramas más
    un poco de paralaje (variación de la anchura aparente). Mayor índice = ranura más profunda."""
    valid = [p for p in profiles if p and len(p["grooves"]) >= 2]
    if len(valid) < MIN_FRAMES:
        return None
    as_array = lambda key: np.array([[np.nan if v is None else v for v in p[key]] for p in valid], dtype=float)
    contrast, width = as_array("contrast"), as_array("width")
    with py_warnings.catch_warnings(), np.errstate(all="ignore"):
        py_warnings.simplefilter("ignore", RuntimeWarning)  # zonas sin ninguna ranura: NaN
        median = np.nanmedian(contrast, axis=0)
        spread = np.nanstd(contrast, axis=0)
        parallax = (np.nanpercentile(width, 90, axis=0) - np.nanpercentile(width, 10, axis=0)) \
            / np.nanmedian(width, axis=0)
    contrast_zones = _fill([None if math.isnan(v) else float(v) for v in median])
    if contrast_zones is None:
        return None
    parallax_zones = [0.0 if math.isnan(v) else float(min(max(v, 0.0), 1.0)) for v in parallax]
    index = [c + PARALLAX_WEIGHT * px for c, px in zip(contrast_zones, parallax_zones)]
    rotations = [abs(p["rotation"]) for p in valid]
    return {
        "index": [round(v, 4) for v in index],
        "contrast": [round(v, 4) for v in contrast_zones],
        "parallax": [round(v, 3) for v in parallax_zones],
        "spread": round(float(np.nanmean(spread)), 4) if not np.all(np.isnan(spread)) else None,
        "frames_with_grooves": len(valid),
        "grooves_median": int(np.median([len(p["grooves"]) for p in valid])),
        "rotated": float(np.median(rotations)) > 45,
    }


# --- 4. Gemini: nivel en mm con las referencias del propio neumático ----------------------

GEMINI_PROMPT = """Eres un mecánico de neumáticos. Las imágenes son fotogramas de un vídeo de la banda de
rodadura de un neumático de turismo, grabado con la linterna del móvil encendida mientras se mueve el
móvil. Estima la profundidad del dibujo en milímetros en tres zonas de la banda tal como se ven en la
imagen: izquierda, centro y derecha (las ranuras longitudinales de cada tercio).

Referencias que trae el propio neumático:
- Los testigos de desgaste (TWI) son resaltes de 1,6 mm dentro de las ranuras principales. Si la goma
  de la banda está casi a su altura quedan unos 1,6–2 mm; si se ven muy por debajo, bastante más.
- Un neumático nuevo de turismo tiene unos 7–8,5 mm. Las laminillas finas suelen desaparecer por
  debajo de unos 3–4 mm.
- Con la luz del flash, la altura de pared que se ve en cada ranura comparada con su anchura (las
  ranuras principales miden unos 8–12 mm de ancho) da la escala.

Da valores entre 0 y 10 mm con un decimal. visible: false si la banda no se ve con claridad.
twi_visible: si se ve algún testigo. twi_flush: "yes" si algún testigo está a ras de la banda, "no" si
quedan por debajo, "unknown" si no se ven. confidence: "low", "medium" o "high". notes: una frase corta
en español. No supongas nada que no se vea."""

GEMINI_SCHEMA = {
    "type": "object",
    "properties": {
        "visible": {"type": "boolean"},
        "left_mm": {"type": "number"},
        "center_mm": {"type": "number"},
        "right_mm": {"type": "number"},
        "twi_visible": {"type": "boolean"},
        "twi_flush": {"type": "string", "enum": ["yes", "no", "unknown"]},
        "confidence": {"type": "string", "enum": ["low", "medium", "high"]},
        "notes": {"type": "string"},
    },
    "required": ["visible", "left_mm", "center_mm", "right_mm", "twi_visible", "twi_flush", "confidence", "notes"],
}


def ask_gemini(frames: list[np.ndarray]) -> dict:
    """Llama a Gemini con los fotogramas (BGR). Lanza `gemini.GeminiError` si no está o falla."""
    from PIL import Image

    from . import gemini

    cv2 = _cv2()
    parts = [{"text": GEMINI_PROMPT}]
    for frame in frames:
        parts.append(gemini.jpeg_part(Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)), max_side=FRAME_SIDE))
    model = os.environ.get("GEMINI_TREAD_MODEL") or gemini.tyre_model()
    return gemini.ask(parts, GEMINI_SCHEMA, timeout=45, model=model)


def gemini_zones(reply: dict) -> dict | None:
    """Valida la respuesta: tres zonas entre 0 y 12 mm o nada."""
    if not isinstance(reply, dict) or reply.get("visible") is not True:
        return None
    values = []
    for key in ("left_mm", "center_mm", "right_mm"):
        value = reply.get(key)
        if not isinstance(value, (int, float)) or not 0 <= value <= 12:
            return None
        values.append(float(value))
    return {
        "mm": values,
        "twi_flush": reply.get("twi_flush") if reply.get("twi_flush") in ("yes", "no", "unknown") else "unknown",
        "twi_visible": bool(reply.get("twi_visible")),
        "confidence": reply.get("confidence") if reply.get("confidence") in ("low", "medium", "high") else "low",
        "notes": str(reply.get("notes") or "")[:200],
    }


# --- 5. Fusión y resultado ----------------------------------------------------------------

def load_calibration(path: Path = CALIBRATION_FILE) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return {"slope_mm": float(data["slope_mm"]), "intercept_mm": float(data["intercept_mm"]), "calibrated": True,
                **{k: data[k] for k in ("n", "mae_mm") if k in data}}
    except (OSError, KeyError, TypeError, ValueError):
        return dict(DEFAULT_CALIBRATION)


def orient_zones(values: list[float], position: str | None) -> tuple[list[float], list[str]]:
    """De izquierda/centro/derecha de la imagen a interior/centro/exterior. Grabando desde delante de la
    rueda: en las izquierdas el interior queda a la izquierda de la imagen; en las derechas, al revés."""
    if position is None:
        return list(values), ["tread_side_unknown"]
    if position in LEFT_POSITIONS:
        return list(values), []
    return list(reversed(values)), []


def fuse(flash: dict | None, gem: dict | None, calibration: dict) -> tuple[list[float] | None, str | None, list[str]]:
    """mm por zona (izquierda, centro, derecha de la imagen) y el método usado."""
    warnings = []
    if gem is not None:
        level = sum(gem["mm"]) / 3
        if flash is None:
            return [min(max(v, 0.0), MAX_MM) for v in gem["mm"]], "gemini_frames", warnings
        mean_index = sum(flash["index"]) / 3
        flash_dev = [min(max((v - mean_index) * MM_PER_INDEX, -MAX_DEV_MM), MAX_DEV_MM) for v in flash["index"]]
        values = [level + 0.5 * (g - level) + 0.5 * d for g, d in zip(gem["mm"], flash_dev)]
        return [min(max(v, 0.0), MAX_MM) for v in values], "gemini+flash_profile", warnings
    if flash is None:
        return None, None, warnings
    values = [calibration["slope_mm"] * v + calibration["intercept_mm"] for v in flash["index"]]
    if not calibration.get("calibrated"):
        warnings.append("tread_video_uncalibrated")
    method = "flash_profile" if calibration.get("calibrated") else "flash_profile_uncalibrated"
    return [min(max(v, 0.0), MAX_MM) for v in values], method, warnings


def confidence_of(flash: dict | None, gem: dict | None, method: str | None, frames_used: int,
                  calibration: dict) -> float:
    if method is None:
        return 0.0
    score = 0.2 + 0.2 * min(frames_used / N_FRAMES, 1.0)
    if gem is not None:
        score += {"low": 0.05, "medium": 0.2, "high": 0.3}[gem["confidence"]]
    if flash is not None and flash.get("spread") is not None and flash["spread"] > 0.08:
        score -= 0.15  # el contraste cambia mucho entre fotogramas
    if gem is not None and flash is not None:
        level, mean_index = sum(gem["mm"]) / 3, sum(flash["index"]) / 3
        gem_dev = [g - level for g in gem["mm"]]
        flash_dev = [(v - mean_index) * MM_PER_INDEX for v in flash["index"]]
        if max(abs(a - b) for a, b in zip(gem_dev, flash_dev)) < 1.0:
            score += 0.15  # las dos fuentes ven la misma forma de desgaste
    if gem is None and not calibration.get("calibrated"):
        score = min(score, 0.35)
    return round(min(max(score, 0.0), 1.0), 2)


def confidence_label(score: float) -> str:
    return "low" if score < 0.45 else "medium" if score < 0.7 else "high"


@dataclass
class VideoTreadResult:
    depth: dict | None                      # {inner_mm, center_mm, outer_mm, min_mm, status, wear_pattern}
    estimate: dict                          # método, confianza, fotogramas, detalle del flash y de Gemini
    warnings: list[str] = field(default_factory=list)
    best_frame: np.ndarray | None = None    # BGR, se guarda como foto de la banda

    def best_frame_jpeg(self, quality: int = 90) -> bytes | None:
        if self.best_frame is None:
            return None
        cv2 = _cv2()
        ok, buffer = cv2.imencode(".jpg", self.best_frame, [cv2.IMWRITE_JPEG_QUALITY, quality])
        return buffer.tobytes() if ok else None

    def as_dict(self) -> dict:
        return {"depth": self.depth, "estimate": self.estimate, "warnings": self.warnings}


def measure_tread_video(path: str | Path, position: str | None = None, *, use_gemini: bool = True,
                        gemini_fn: Callable[[list[np.ndarray]], dict] | None = None,
                        calibration: dict | None = None) -> VideoTreadResult:
    """mm de interior, centro y exterior desde el vídeo de la banda. Nunca lanza por un vídeo malo:
    devuelve `depth = None` y `warnings` para que el operario repita el vídeo o mida a mano."""
    calibration = calibration or load_calibration()
    try:
        frames = read_frames(path)
    except Exception:  # noqa: BLE001 — contenedor roto o códec no soportado
        frames = []
    if not frames:
        return VideoTreadResult(None, {"method": None, "frames_read": 0}, ["video_unreadable"])
    chosen = select_frames(frames)
    if not chosen:
        return VideoTreadResult(None, {"method": None, "frames_read": len(frames)}, ["low_quality_video"])
    profiles = [tread_profile(frame) for _, frame, _ in chosen]
    flash = flash_index(profiles)
    warnings = [] if flash else ["grooves_not_found"]
    if flash and flash["rotated"]:
        warnings.append("tread_orientation_rotated")  # vídeo en horizontal: el lado interior puede ir cambiado

    best_frames = [frame for _, frame, _ in sorted(chosen, key=lambda item: item[2], reverse=True)]
    gem, gemini_status = None, "disabled"
    if use_gemini:
        try:
            gem = gemini_zones((gemini_fn or ask_gemini)(best_frames[:N_GEMINI_FRAMES]))
            gemini_status = "ok" if gem else "not_visible"
        except Exception as error:  # noqa: BLE001 — sin Gemini se sigue con el flash
            gemini_status = "unavailable"
            warnings.append("gemini_unavailable")
            print(f"Gemini no ha estimado la banda: {type(error).__name__}", flush=True)

    image_mm, method, fuse_warnings = fuse(flash, gem, calibration)
    warnings += fuse_warnings
    if gem and gem["twi_flush"] == "yes":
        warnings.append("twi_at_surface")
    estimate = {
        "method": method,
        "frames_read": len(frames),
        "frames_used": len(chosen),
        "flash": flash,
        "gemini": gem and {k: gem[k] for k in ("mm", "twi_flush", "twi_visible", "confidence", "notes")},
        "gemini_status": gemini_status,
        "calibration": {k: calibration[k] for k in ("slope_mm", "intercept_mm", "calibrated")},
    }
    if image_mm is None:
        estimate["confidence"], estimate["confidence_label"] = 0.0, "low"
        return VideoTreadResult(None, estimate, warnings + ["tread_not_measured"], best_frames[0])

    values, side_warnings = orient_zones(image_mm, position)
    warnings += side_warnings
    if gem and gem["twi_flush"] == "yes":
        lowest = values.index(min(values))
        values[lowest] = min(values[lowest], 1.6)  # testigo a ras: esa zona no puede tener más de 1,6 mm
    inner, center, outer = (round(v, 1) for v in values)
    minimum = min(inner, center, outer)
    score = confidence_of(flash, gem, method, len(chosen), calibration)
    estimate["confidence"], estimate["confidence_label"] = score, confidence_label(score)
    depth = {"inner_mm": inner, "center_mm": center, "outer_mm": outer, "min_mm": minimum,
             "status": tread_status(minimum), "wear_pattern": wear_pattern(inner, center, outer)}
    return VideoTreadResult(depth, estimate, list(dict.fromkeys(warnings)), best_frames[0])


def measure_tread_video_bytes(data: bytes, mime: str, position: str | None = None, **kwargs) -> VideoTreadResult:
    """Igual que `measure_tread_video` con el vídeo en memoria (lo que sube el móvil)."""
    suffix = VIDEO_SUFFIXES.get(mime, ".webm")
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / f"banda{suffix}"
        path.write_bytes(data)
        return measure_tread_video(path, position, **kwargs)


# --- CLI: medir un vídeo, guardar la depuración y calibrar --------------------------------

def save_debug(path: Path, folder: Path) -> None:
    """Fotogramas elegidos girados con las ranuras marcadas (rojo = más contraste) y los tercios."""
    cv2 = _cv2()
    folder.mkdir(parents=True, exist_ok=True)
    for index, frame, _ in select_frames(read_frames(path)):
        profile = tread_profile(frame)
        image = _resize(frame, ANALYSIS_SIDE)
        if profile:
            image = _rotate(image, profile["rotation"])
            h, w = image.shape[:2]
            left, right = int(w * 0.08), int(w * 0.92)
            x0, x1 = left + profile["band"][0], left + profile["band"][1]
            for k in range(4):
                x = x0 + (x1 - x0) * k // 3
                cv2.line(image, (x, 0), (x, h), (255, 255, 0), 1)
            for groove in profile["grooves"]:
                x = int(x0 + groove["x"] * (x1 - x0))
                red = int(min(groove["contrast"] / 0.4, 1) * 255)
                cv2.line(image, (x, int(h * 0.15)), (x, int(h * 0.85)), (0, 255 - red, red), 2)
                cv2.putText(image, f"{groove['contrast']:.2f}", (x + 3, int(h * 0.15) - 4),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.4, (0, 255 - red, red), 1)
        cv2.imwrite(str(folder / f"{path.stem}-{index:03d}.jpg"), image)


def _truth(path: Path) -> dict[str, list[float]]:
    """CSV `tyre, zone, depth_mm` (zone = interior | centro | exterior, como data/depth_gt.csv) o
    `id, inner_mm, center_mm, outer_mm`. Devuelve {id: [inner, center, outer]}."""
    names = {"interior": 0, "inner": 0, "centro": 1, "center": 1, "exterior": 2, "outer": 2}
    rows: dict[str, list[float | None]] = {}
    with path.open(encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            if "inner_mm" in row:
                rows[row["id"]] = [float(row[z]) for z in ZONES]
            elif row.get("zone") in names and row.get("depth_mm"):
                rows.setdefault(row["tyre"], [None, None, None])[names[row["zone"]]] = float(row["depth_mm"])
    return {key: values for key, values in rows.items() if None not in values}


def calibrate(folder: Path, truth: Path, write: bool) -> dict:
    """Ajusta la recta índice del flash → mm con vídeos medidos con profundímetro. El vídeo se busca por
    el id de la medida (`R1.webm`, `R1.mp4`…); su `position` se toma del nombre si acaba en `_dd`, etc."""
    measured = _truth(truth)
    xs, ys = [], []
    for video in sorted(folder.iterdir()):
        key = video.stem.split("_")[0]
        if key not in measured or video.suffix.lower() not in {".webm", ".mp4", ".mov", ".avi", ".mkv"}:
            continue
        position = video.stem.split("_")[1] if "_" in video.stem else None
        frames = select_frames(read_frames(video))
        flash = flash_index([tread_profile(frame) for _, frame, _ in frames])
        if flash is None:
            print(f"{video.name}: sin ranuras, no cuenta")
            continue
        index, _ = orient_zones(flash["index"], position)
        xs += index
        ys += measured[key]
    if len(xs) < 3:
        raise SystemExit("Hacen falta al menos 3 zonas medidas con su vídeo para calibrar.")
    slope, intercept = np.polyfit(xs, ys, 1)
    predicted = np.array(xs) * slope + intercept
    result = {"slope_mm": round(float(slope), 3), "intercept_mm": round(float(intercept), 3), "n": len(xs),
              "mae_mm": round(float(np.abs(predicted - np.array(ys)).mean()), 2)}
    if write:
        CALIBRATION_FILE.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description="Profundidad del dibujo desde un vídeo de la banda con el flash")
    sub = parser.add_subparsers(dest="command", required=True)
    measure = sub.add_parser("measure", help="mide un vídeo")
    measure.add_argument("video", type=Path)
    measure.add_argument("--position", help="di, dd, ti o td (para saber qué lado es el interior)")
    measure.add_argument("--no-gemini", action="store_true", help="solo el perfil del flash")
    measure.add_argument("--debug", type=Path, help="carpeta donde guardar los fotogramas anotados")
    cal = sub.add_parser("calibrate", help="ajusta la recta índice → mm con vídeos medidos")
    cal.add_argument("--input", type=Path, required=True, help="carpeta con los vídeos (R1.webm, R2_dd.mp4…)")
    cal.add_argument("--truth", type=Path, required=True, help="CSV de medidas (formato de data/depth_gt.csv)")
    cal.add_argument("--write", action="store_true", help=f"guarda la recta en {CALIBRATION_FILE.name}")
    args = parser.parse_args()
    if args.command == "measure":
        result = measure_tread_video(args.video, args.position, use_gemini=not args.no_gemini)
        print(json.dumps(result.as_dict(), ensure_ascii=False, indent=2))
        if args.debug:
            save_debug(args.video, args.debug)
    else:
        print(json.dumps(calibrate(args.input, args.truth, args.write), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
