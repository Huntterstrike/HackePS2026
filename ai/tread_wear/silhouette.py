"""Profundidad del dibujo con el perfil a contraluz (silueta) y una moneda de 1 € como regla. Solo OpenCV.

Protocolo (una foto por ranura: interior, centro, exterior):
  1. Un folio blanco detrás de la rueda: el borde de la banda se recorta contra el blanco.
  2. Móvil a 25–40 cm, a la altura de la parte de arriba de la rueda, mirando rasante por encima de la banda:
     el contorno sale como una línea horizontal y las ranuras como muescas.
  3. La ranura que se mide, en el centro de la imagen, como si viniera hacia la cámara (alineada, se ve entera).
  4. Una moneda de 1 € de pie sobre la costilla de al lado, con la base tocando el contorno tal como se ve en
     pantalla: está a la misma distancia que la muesca, así que su diámetro (23,25 mm) da los px por mm.
  5. Lejos de los testigos de desgaste (dentro de la muesca restarían 1,6 mm).

    profundidad = (fondo de la muesca − línea de las costillas) [px] / (diámetro de la moneda [px] / 23,25)

Simulación (exp/silsim*.py, trazado de rayos): con la ranura alineada a 25–40 cm, error de 0,05–0,25 mm y tolera
10 mm de desalineación lateral; con la base de la moneda en el contorno, ≤ 0,34 mm entre −10° y +20° de altura.
Sin validar todavía con ruedas reales medidas con profundímetro (`--input … --truth …`).

Uso:
    python -m ai.tread_wear.silhouette foto.jpg [--debug carpeta/]
    python -m ai.tread_wear.silhouette --input carpeta/ --truth medidas.csv [--debug carpeta/]
        medidas.csv: file,depth_mm[,tyre]  (mm del profundímetro en el punto del contorno, junto a la moneda)
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

import cv2
import numpy as np

COIN_MM = 23.25            # 1 €; 50 céntimos: 24,25
LEGAL_MIN_MM = 1.6
ENVELOPE_MM = 14.0         # más ancho que una ranura: la envolvente de las costillas ignora las muescas
NOTCH_MIN_MM = 0.35        # residuo mínimo para considerar que una columna está en una muesca
NOTCH_WIDTH_MM = (1.5, 20.0)
RIB_GAP_MM, RIB_WINDOW_MM = 1.5, 5.0   # la línea de las costillas: 5 mm a cada lado, a 1,5 mm de la muesca
FLOOR_SHARE = 0.7          # el fondo: mediana de lo que pasa del 70 % del máximo de la muesca
COIN_GAP_MAX_MM = 1.0      # base de la moneda a más de 1 mm del contorno: no está en el punto tangente
SUFFIXES = {".jpg", ".jpeg", ".png", ".webp", ".heic", ".heif", ".bmp"}


# --- Imagen --------------------------------------------------------------------------------------------------

def load_image(path: str | Path) -> np.ndarray:
    """BGR con la rotación EXIF aplicada (HEIC del iPhone incluido)."""
    from PIL import Image, ImageOps

    path = Path(path)
    if path.suffix.lower() in (".heic", ".heif"):
        import pillow_heif

        pillow_heif.register_heif_opener()
    with Image.open(path) as im:
        rgb = np.asarray(ImageOps.exif_transpose(im).convert("RGB"))
    return np.ascontiguousarray(rgb[:, :, ::-1])


ROTATIONS = (None, cv2.ROTATE_90_CLOCKWISE, cv2.ROTATE_180, cv2.ROTATE_90_COUNTERCLOCKWISE)


def orient(image: np.ndarray) -> tuple[np.ndarray, int]:
    """Gira de 90 en 90° para que el folio (claro) quede arriba y la rueda (oscura) abajo."""
    small = cv2.cvtColor(cv2.resize(image, (200, 200), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
    small = small.astype(np.float32)
    # En cada giro, columnas centrales (los hombros de la rueda no cuentan): folio arriba menos goma abajo.
    scores = []
    for code in ROTATIONS:
        turned = small if code is None else cv2.rotate(small, code)
        scores.append(turned[:60, 60:140].mean() - turned[140:, 60:140].mean())
    k = int(np.argmax(scores))
    return (image if ROTATIONS[k] is None else cv2.rotate(image, ROTATIONS[k])), k


# --- Contorno ------------------------------------------------------------------------------------------------

def _levels(gray: np.ndarray) -> tuple[float, float]:
    """Nivel del folio y de la goma: las dos modas (Otsu) de la franja central. No se fía de las filas de arriba
    del todo: el folio puede no llegar hasta el borde de la foto."""
    h, w = gray.shape
    centre = np.ascontiguousarray(gray[:, w // 4: 3 * w // 4])
    t, _ = cv2.threshold(centre, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    light, dark = centre[centre > t], centre[centre <= t]
    if light.size == 0 or dark.size == 0:
        return float(np.median(centre)), float(np.median(centre))
    return float(np.median(light)), float(np.median(dark))


def coarse_outline(gray: np.ndarray, card: float, tyre: float) -> np.ndarray:
    """Primera fila (de arriba abajo) en que empieza la goma: oscura durante unas cuantas filas seguidas."""
    h, w = gray.shape
    blur = cv2.GaussianBlur(gray, (0, 0), 2.0)
    dark = (blur < tyre + 0.5 * (card - tyre)).astype(np.uint8)
    run = max(5, h // 150)
    kernel = np.ones((run, 1), np.uint8)
    solid = cv2.erode(dark, kernel, anchor=(0, 0), borderType=cv2.BORDER_REPLICATE)
    first = np.argmax(solid > 0, axis=0).astype(np.float64)
    first[~solid.any(axis=0)] = np.nan
    return first


def refine_outline(gray: np.ndarray, coarse: np.ndarray, skip: np.ndarray | None = None) -> np.ndarray:
    """Contorno subpíxel: en cada columna, donde el perfil vertical cruza el punto medio entre el folio de justo
    encima y la goma de justo debajo. `skip`: columnas cuyo «encima» no es folio (la moneda); se interpola."""
    h, w = gray.shape
    k = max(1, round(h / 1000))
    g = cv2.GaussianBlur(gray.astype(np.float32), (0, 0), 0.8 * k)
    cols = np.where(np.isfinite(coarse))[0]
    out = np.full(w, np.nan)
    if cols.size < 10:
        return out
    yi = coarse[cols].astype(int)

    def take(offsets):
        rows = np.clip(yi[None, :] + offsets[:, None], 0, h - 1)
        return g[rows, cols[None, :]]

    above = np.median(take(np.arange(-45 * k, -15 * k)), axis=0)
    below = np.median(take(np.arange(15 * k, 45 * k)), axis=0)
    if skip is not None:
        ok = ~skip[cols]
        if ok.sum() >= 2:
            above = np.where(ok, above, np.interp(cols, cols[ok], above[ok]))
    mid = (above + below) / 2
    half = 12 * k
    win = take(np.arange(-half, half + 1))
    cross = (win[:-1] >= mid) & (win[1:] < mid)
    idx = np.arange(win.shape[0] - 1)[:, None]
    dist = np.where(cross, np.abs(idx - half), np.inf)
    best = np.argmin(dist, axis=0)
    found = np.isfinite(dist[best, np.arange(cols.size)])
    a = win[best, np.arange(cols.size)]
    b = win[best + 1, np.arange(cols.size)]
    frac = np.where(a != b, (a - mid) / (a - b), 0.5)
    y = yi - half + best + frac
    out[cols[found]] = y[found]
    return out


# --- Moneda --------------------------------------------------------------------------------------------------

def find_coin(image: np.ndarray, outline: np.ndarray, card: float, tyre: float) -> dict | None:
    """La moneda de pie sobre el contorno: mancha dorada (o gris, distinta del folio y de la goma) casi circular
    cuya parte de abajo llega al contorno. Elipse ajustada al borde exterior sin la parte que toca la goma."""
    h, w = image.shape[:2]
    hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY).astype(np.float32)
    sat, val = hsv[..., 1].astype(np.float32), hsv[..., 2].astype(np.float32)
    rows = np.arange(h)[:, None]
    line = np.where(np.isfinite(outline), outline, h)[None, :]
    delta = card - tyre
    grey_coin = (gray < card - 0.3 * delta) & (gray > tyre + 0.35 * delta) & (rows < line - 4)
    mask = (((sat > 60) & (val > 70)) | grey_coin).astype(np.uint8)
    close = max(3, h // 300) | 1
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (close, close)))
    filled = mask.copy()
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    cv2.drawContours(filled, contours, -1, 1, cv2.FILLED)
    n, labels, stats, _ = cv2.connectedComponentsWithStats(filled, 8)
    best = None
    for i in range(1, n):
        x, y, bw, bh, area = stats[i]
        if min(bw, bh) < 0.015 * max(h, w) or max(bw, bh) > 0.45 * max(h, w):
            continue
        if not 0.5 <= bw / bh <= 2.0 or not 0.6 <= area / (bw * bh) <= 0.86:
            continue
        cx = x + bw // 2
        base = outline[cx] if np.isfinite(outline[cx]) else np.nan
        if not np.isfinite(base) or abs((y + bh) - base) > 0.45 * bh:
            continue
        score = area * (1 - abs(area / (bw * bh) - np.pi / 4))
        if best is None or score > best[0]:
            best = (score, i)
    if best is None:
        return None
    comp = (labels == best[1]).astype(np.uint8)
    # Segundo umbral a medio camino entre la moneda y el folio, para no sesgar el borde con el desenfoque.
    x, y, bw, bh, _ = stats[best[1]]
    pad = max(6, bh // 8)
    y0, y1, x0, x1 = max(0, y - pad), min(h, y + bh + pad), max(0, x - pad), min(w, x + bw + pad)
    inside = comp[y0:y1, x0:x1] > 0
    coin_sat = float(np.median(sat[y0:y1, x0:x1][inside]))
    if coin_sat > 60:
        level = 0.5 * (coin_sat + float(np.median(sat[y0:y1, x0:x1][~inside])))
        roi = (sat[y0:y1, x0:x1] > level).astype(np.uint8)
        roi = cv2.morphologyEx(roi, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (close, close)))
        roi &= cv2.dilate(comp[y0:y1, x0:x1], np.ones((5, 5), np.uint8))
    else:
        roi = comp[y0:y1, x0:x1]
    cs, _ = cv2.findContours(roi, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    if not cs:
        return None
    pts = max(cs, key=cv2.contourArea)[:, 0, :].astype(np.float64) + [x0, y0]
    px = np.clip(pts[:, 0].astype(int), 0, w - 1)
    contact = np.where(np.isfinite(outline[px]), outline[px], h) - 3
    keep = pts[:, 1] < contact             # fuera lo que toca o tapa la goma
    if keep.sum() < 20:
        return None
    (ex, ey), (ea, eb), angle = cv2.fitEllipse(pts[keep].astype(np.float32))
    # Borde subpíxel: rayos desde el centro y cruce del punto medio entre el aro y el folio (el contorno de una
    # máscara binaria va por los píxeles de dentro y el umbral fijo lo desplaza con el desenfoque).
    channel = sat if coin_sat > 60 else np.abs(gray - card)
    refined = _radial_edge(channel, (ex, ey), 0.25 * (ea + eb), outline)
    if refined is not None and len(refined) >= 20:
        (ex, ey), (ea, eb), angle = cv2.fitEllipse(refined.astype(np.float32))
    major, minor = max(ea, eb), min(ea, eb)
    t = np.radians(angle)
    # Punto más bajo de la elipse (la base de la moneda).
    half_height = np.sqrt((ea / 2 * np.sin(t)) ** 2 + (eb / 2 * np.cos(t)) ** 2)
    # Lo más bajo que se ve de la moneda en sus columnas centrales: si la goma tapa la base, queda por encima
    # del punto más bajo de la elipse (moneda más allá del punto tangente).
    centre = comp[:, max(0, int(ex - 0.2 * major)):int(ex + 0.2 * major) + 1]
    seen = np.where(centre.any(axis=1))[0]
    return {"cx": float(ex), "cy": float(ey), "major_px": float(major), "minor_px": float(minor),
            "angle": float(angle), "bottom": float(ey + half_height),
            "visible_bottom": float(seen.max()) if seen.size else float(ey), "visible_fraction": float(keep.mean())}


def _radial_edge(channel: np.ndarray, centre: tuple[float, float], radius: float,
                 outline: np.ndarray, rays: int = 240) -> np.ndarray | None:
    """Puntos del borde exterior de la moneda con precisión subpíxel: en cada rayo, donde `channel` (saturación
    del aro dorado) cruza el punto medio entre el aro (justo dentro) y el folio (justo fuera). Sin los rayos que
    acaban en la goma (la base)."""
    h, w = channel.shape
    ch = cv2.GaussianBlur(channel.astype(np.float32), (0, 0), 0.7)
    t = np.linspace(0, 2 * np.pi, rays, endpoint=False)
    rho = np.linspace(0.82, 1.25, 120) * radius
    xs = centre[0] + np.cos(t)[:, None] * rho[None, :]
    ys = centre[1] + np.sin(t)[:, None] * rho[None, :]
    prof = cv2.remap(ch, xs.astype(np.float32), ys.astype(np.float32), cv2.INTER_LINEAR)
    inside = np.median(prof[:, :25], axis=1)
    outside = np.median(prof[:, -25:], axis=1)
    mid = (inside + outside) / 2
    points = []
    for i in range(rays):
        if inside[i] - outside[i] < 20:
            continue
        p = prof[i]
        idx = np.where((p[:-1] >= mid[i]) & (p[1:] < mid[i]))[0]
        if idx.size == 0:
            continue
        j = idx[0]
        frac = (p[j] - mid[i]) / (p[j] - p[j + 1])
        r = rho[j] + frac * (rho[1] - rho[0])
        x, y = centre[0] + np.cos(t[i]) * r, centre[1] + np.sin(t[i]) * r
        col = int(np.clip(round(x), 0, w - 1))
        if np.isfinite(outline[col]) and y > outline[col] - 3:
            continue
        points.append((x, y))
    return np.array(points) if points else None


# --- Muesca --------------------------------------------------------------------------------------------------

def _fill_nan(values: np.ndarray) -> np.ndarray:
    ok = np.isfinite(values)
    if ok.sum() < 2:
        return values
    idx = np.arange(values.size)
    return np.where(ok, values, np.interp(idx, idx[ok], values[ok]))


def envelope(outline: np.ndarray, window: int) -> np.ndarray:
    """Línea de las costillas sin las muescas (apertura morfológica: el y crece hacia abajo)."""
    filled = _fill_nan(outline).astype(np.float32)[None, :]
    kernel = np.ones((1, window), np.uint8)
    opened = cv2.dilate(cv2.erode(filled, kernel, borderType=cv2.BORDER_REPLICATE), kernel,
                        borderType=cv2.BORDER_REPLICATE)
    return opened[0].astype(np.float64)


def find_notches(outline: np.ndarray, env: np.ndarray, px_per_mm: float, mask: np.ndarray) -> list[dict]:
    residual = np.where(mask, 0.0, np.nan_to_num(outline - env, nan=0.0))
    inside = residual > NOTCH_MIN_MM * px_per_mm
    notches, start = [], None
    for i, flag in enumerate(np.append(inside, False)):
        if flag and start is None:
            start = i
        elif not flag and start is not None:
            width_mm = (i - start) / px_per_mm
            peak = float(residual[start:i].max()) / px_per_mm
            if NOTCH_WIDTH_MM[0] <= width_mm <= NOTCH_WIDTH_MM[1]:
                notches.append({"start": start, "end": i, "center": (start + i - 1) / 2,
                                "width_mm": round(width_mm, 2), "peak_mm": round(peak, 2)})
            start = None
    return notches


def notch_depth(outline: np.ndarray, notch: dict, px_per_mm: float, mask: np.ndarray) -> dict | None:
    """Recta de las costillas (5 mm a cada lado) y fondo de la muesca respecto a ella."""
    gap, win = RIB_GAP_MM * px_per_mm, RIB_WINDOW_MM * px_per_mm
    u = np.arange(outline.size)
    ok = np.isfinite(outline) & ~mask
    left = ok & (u >= notch["start"] - gap - win) & (u < notch["start"] - gap)
    right = ok & (u > notch["end"] + gap) & (u <= notch["end"] + gap + win)
    if left.sum() < 3 or right.sum() < 3:
        return None
    ribs = left | right
    a, b = np.polyfit(u[ribs], outline[ribs], 1)
    resid = outline[ribs] - (a * u[ribs] + b)
    mad = 1.4826 * np.median(np.abs(resid - np.median(resid)))
    good = ribs.copy()
    good[ribs] = np.abs(resid) <= max(3 * mad, 0.5)
    if (good & left).sum() >= 3 and (good & right).sum() >= 3:
        a, b = np.polyfit(u[good], outline[good], 1)
        resid = outline[good] - (a * u[good] + b)
    span = ok & (u >= notch["start"]) & (u < notch["end"])
    depth = outline[span] - (a * u[span] + b)
    if depth.size < 3:
        return None
    peak = float(depth.max())
    floor = depth[depth >= FLOOR_SHARE * peak]
    return {"line": [float(a), float(b)], "floor_px": float(np.median(floor)), "peak_px": peak,
            "floor_points": int(floor.size), "rib_sd_px": float(np.std(resid)),
            "floor_sd_px": float(np.std(floor)) if floor.size > 1 else 0.0,
            "rib_u": [float(u[good & left].min()), float(u[good & right].max())]}


# --- Una foto ------------------------------------------------------------------------------------------------

def measure_silhouette(image: np.ndarray | str | Path, *, coin_mm: float = COIN_MM,
                       px_per_mm: float | None = None) -> dict:
    """mm de la ranura alineada (la muesca más cercana al centro). Nunca lanza: si algo no se ve, `depth_mm`
    None y `warnings`. `px_per_mm` sustituye a la moneda si se conoce la escala por otro lado."""
    warnings: list[str] = []
    if not isinstance(image, np.ndarray):
        try:
            image = load_image(image)
        except Exception:  # noqa: BLE001
            return {"depth_mm": None, "warnings": ["invalid_image"]}
    image, rotation = orient(image)
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    h, w = gray.shape
    card, tyre = _levels(gray)
    result = {"depth_mm": None, "rotation": rotation, "size": [w, h], "warnings": warnings}
    if card - tyre < 40:
        warnings.append("low_contrast")
        return result
    coarse = coarse_outline(gray, card, tyre)
    if np.isfinite(coarse).mean() < 0.3:
        warnings.append("outline_not_found")
        return result
    coin = find_coin(image, coarse, card, tyre)
    coin_cols = np.zeros(w, bool)
    if coin is not None:
        r = coin["major_px"] / 2 + 4
        coin_cols[max(0, int(coin["cx"] - r)):min(w, int(coin["cx"] + r) + 1)] = True
    outline = refine_outline(gray, coarse, coin_cols)
    result["outline"] = outline
    result["coin"] = coin
    if px_per_mm is None:
        if coin is None:
            warnings.append("coin_not_found")
            return result
        px_per_mm = coin["major_px"] / coin_mm
    result["px_per_mm"] = round(float(px_per_mm), 3)
    window = int(ENVELOPE_MM * px_per_mm) | 1
    env = envelope(outline, window)
    if coin is not None:
        gap_mm = (coin["bottom"] - env[int(np.clip(coin["cx"], 0, w - 1))]) / px_per_mm
        coin["gap_mm"] = round(float(gap_mm), 2)
        if abs(gap_mm) > COIN_GAP_MAX_MM:
            hidden = coin["bottom"] - coin["visible_bottom"] > 0.03 * coin["major_px"]
            warnings.append("coin_behind_outline" if hidden else "coin_in_front")
        if coin["minor_px"] < 0.85 * coin["major_px"]:
            warnings.append("coin_turned")
    notches = find_notches(outline, env, px_per_mm, coin_cols)
    result["notches"] = notches
    if not notches:
        warnings.append("notch_not_found")
        return result
    if coin is not None:
        # La ranura medida es la que tiene la moneda en la costilla de al lado (un encuadre movido cambia cuál
        # queda más cerca del centro, la moneda no). Si dos quedan igual de cerca, la más honda (la alineada).
        c0, c1 = coin["cx"] - coin["major_px"] / 2, coin["cx"] + coin["major_px"] / 2
        gap = {id(n): max(0.0, n["start"] - c1, c0 - n["end"]) / px_per_mm for n in notches}
        nearest = min(gap.values())
        target = max((n for n in notches if gap[id(n)] <= nearest + 5.0), key=lambda n: n["peak_mm"])
    else:
        target = min(notches, key=lambda n: abs(n["center"] - w / 2))
    if abs(target["center"] - w / 2) > 0.25 * w:
        warnings.append("notch_off_centre")
    depth = notch_depth(outline, target, px_per_mm, coin_cols)
    if depth is None:
        warnings.append("ribs_not_visible")
        return result
    mm = depth["floor_px"] / px_per_mm
    rib_sd_mm = depth["rib_sd_px"] / px_per_mm
    if rib_sd_mm > 0.15:
        warnings.append("outline_noisy")
    result.update(depth_mm=round(float(mm), 2), notch={**target, **depth}, rib_sd_mm=round(float(rib_sd_mm), 3))
    return result


# --- Rueda (1–3 fotos) ---------------------------------------------------------------------------------------

def tread_status(min_mm: float | None) -> str | None:
    """Semáforo de RODI: < 1,6 ilegal · 1,6–3 cambiar · 3–4 planificar · ≥ 4 correcto."""
    if min_mm is None:
        return None
    for threshold, label in ((LEGAL_MIN_MM, "illegal"), (3.0, "replace"), (4.0, "plan")):
        if min_mm < threshold:
            return label
    return "ok"


def measure_tread(paths: list[str | Path]) -> dict:
    """1 foto → centro; 2 → interior y exterior; 3 → interior, centro y exterior (en ese orden)."""
    zones = {1: ["center_mm"], 2: ["inner_mm", "outer_mm"], 3: ["inner_mm", "center_mm", "outer_mm"]}
    paths = list(paths)[:3]
    out = {"inner_mm": None, "center_mm": None, "outer_mm": None, "warnings": []}
    if not paths:
        out["warnings"].append("no_images")
        return out
    for zone, path in zip(zones[len(paths)], paths):
        r = measure_silhouette(path)
        out[zone] = r["depth_mm"]
        out["warnings"] += [f"{zone}:{w}" for w in r["warnings"]]
    values = [v for v in (out["inner_mm"], out["center_mm"], out["outer_mm"]) if v is not None]
    out["min_mm"] = min(values) if values else None
    out["status"] = tread_status(out["min_mm"])
    return out


# --- Dibujo y CLI --------------------------------------------------------------------------------------------

def draw(image: np.ndarray, result: dict) -> np.ndarray:
    """Contorno (verde), recta de las costillas (azul), fondo de la muesca (rojo) y moneda (amarillo),
    recortado alrededor de la muesca y la moneda."""
    image, _ = orient(image)
    out = image.copy()
    h, w = out.shape[:2]
    lw = max(1, h // 700)
    outline = result.get("outline")
    if outline is not None:
        pts = np.array([[u, y] for u, y in enumerate(outline) if np.isfinite(y)], np.float32)
        cv2.polylines(out, [np.round(pts).astype(np.int32)], False, (60, 200, 60), lw)
    coin = result.get("coin")
    if coin:
        cv2.ellipse(out, ((coin["cx"], coin["cy"]), (coin["major_px"], coin["minor_px"]), coin["angle"]),
                    (0, 220, 255), lw + 1)
    notch = result.get("notch")
    box = None
    if notch:
        a, b = notch["line"]
        u0, u1 = notch["rib_u"]
        cv2.line(out, (int(u0), int(a * u0 + b)), (int(u1), int(a * u1 + b)), (255, 120, 30), lw + 1)
        uc = notch["center"]
        yc = a * uc + b
        cv2.line(out, (int(notch["start"]), int(yc + notch["floor_px"])), (int(notch["end"]), int(yc + notch["floor_px"])),
                 (40, 40, 230), lw + 1)
        span = int(30 * result["px_per_mm"])
        x0, x1 = int(uc - span), int(uc + span)
        if coin:
            x0, x1 = min(x0, int(coin["cx"] - coin["major_px"])), max(x1, int(coin["cx"] + coin["major_px"]))
        y0 = int(min(yc, coin["cy"] - coin["major_px"] if coin else yc) - 10 * result["px_per_mm"])
        y1 = int(yc + 25 * result["px_per_mm"])
        box = (max(0, x0), max(0, y0), min(w, x1), min(h, y1))
    if box:
        out = out[box[1]:box[3], box[0]:box[2]].copy()
    label = f"{result['depth_mm']:.2f} mm" if result.get("depth_mm") is not None else "sin medida"
    scale = max(0.6, out.shape[0] / 500)
    cv2.putText(out, label, (10, int(40 * scale)), cv2.FONT_HERSHEY_SIMPLEX, scale, (0, 0, 255), max(2, int(2 * scale)))
    if result.get("warnings"):
        cv2.putText(out, ", ".join(result["warnings"]), (10, int(75 * scale)), cv2.FONT_HERSHEY_SIMPLEX, scale * 0.5,
                    (0, 0, 255), max(1, int(scale)))
    return out


def _summary(rows: list[dict]) -> dict:
    pairs = [(r["depth_mm"], r["real_mm"]) for r in rows if r["depth_mm"] is not None and r["real_mm"] is not None]
    if not pairs:
        return {"measured": 0}
    est, real = np.array(pairs).T
    err = est - real
    # Sesgo constante corregido sin hacer trampa: cada foto con el sesgo de las demás (deja-uno-fuera).
    loo = [err[i] - np.delete(err, i).mean() for i in range(len(err))] if len(err) > 1 else list(err)
    return {"measured": len(pairs), "mae_mm": round(float(np.abs(err).mean()), 2),
            "bias_mm": round(float(err.mean()), 2), "mae_bias_corrected_loo_mm": round(float(np.abs(loo).mean()), 2),
            "max_abs_mm": round(float(np.abs(err).max()), 2),
            "within_0_5": int((np.abs(err) <= 0.5).sum()), "within_1_0": int((np.abs(err) <= 1.0).sum())}


def main() -> None:
    parser = argparse.ArgumentParser(description="Profundidad de la ranura con el perfil a contraluz y una moneda")
    parser.add_argument("photo", nargs="?", type=Path)
    parser.add_argument("--input", type=Path, help="carpeta de fotos")
    parser.add_argument("--truth", type=Path, help="CSV file,depth_mm[,tyre] con los mm del profundímetro")
    parser.add_argument("--debug", type=Path, help="carpeta donde guardar las fotos con las líneas")
    parser.add_argument("--coin-mm", type=float, default=COIN_MM, help="diámetro de la moneda (1 €: 23,25)")
    args = parser.parse_args()
    if not args.photo and not args.input:
        parser.error("hace falta una foto o --input")
    photos = [args.photo] if args.photo else sorted(p for p in args.input.iterdir() if p.suffix.lower() in SUFFIXES)
    truth = {}
    if args.truth:
        with args.truth.open(encoding="utf-8-sig", newline="") as handle:
            truth = {row["file"].strip(): float(row["depth_mm"].replace(",", "."))
                     for row in csv.DictReader(handle) if (row.get("depth_mm") or "").strip()}
    rows = []
    for photo in photos:
        image = load_image(photo)
        result = measure_silhouette(image, coin_mm=args.coin_mm)
        rows.append({"file": photo.name, "depth_mm": result["depth_mm"], "real_mm": truth.get(photo.name),
                     "px_per_mm": result.get("px_per_mm"), "coin_gap_mm": (result.get("coin") or {}).get("gap_mm"),
                     "warnings": result["warnings"]})
        if args.debug:
            args.debug.mkdir(parents=True, exist_ok=True)
            cv2.imwrite(str(args.debug / f"{photo.stem}.jpg"), draw(image, result))
    clean = [r for r in rows if not r["warnings"]]
    print(json.dumps({"summary": _summary(rows), "summary_without_warnings": _summary(clean), "photos": rows},
                     ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
