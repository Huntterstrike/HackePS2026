"""Profundidad con una moneda de 1 € metida de canto en la ranura y fotografiada de cara.

Uso principal: conseguir medidas reales (ground truth) sin profundímetro, y "modo precisión"
opcional en la app. El método sin moneda es el objetivo; este es la regla para medirlo.

1. Localiza la moneda: dos círculos concéntricos con borde nítido, el exterior (23,25 mm) y
   el límite aro/centro a 0,70 del radio (16,25 mm). El color no sirve: con luz cálida la
   moneda entera parece dorada.
2. Afina centro y radio maximizando el gradiente radial en esos dos círculos.
3. Busca la línea donde la goma tapa la moneda (borde horizontal fuerte en la parte de abajo).
4. Profundidad = (parte del círculo que queda por debajo de esa línea) × 23,25 / diámetro.

Sesgo conocido: si la foto se hace desde algo más arriba que la banda, el borde de la goma
tapa menos moneda de la que hay dentro y la profundidad sale algo menor que la real.

    python -m ai.tyres.coin foto.jpg [--debug salida.jpg]
"""

import argparse
import math
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

COIN_DIAMETER_MM = 23.25
INNER_RATIO = 0.71  # límite aro/centro, aproximado: solo se usa para reconocer la moneda
MIN_CONFIDENCE = 0.45  # por debajo, lo más probable es que no haya moneda de cara (IMG_1209: 0,31)
DETECT_SIZE = 1000
ANGLES = np.linspace(0, 2 * np.pi, 180, endpoint=False)


@dataclass
class CoinMeasure:
    depth_mm: float | None
    cx: float | None = None
    cy: float | None = None
    r: float | None = None
    occlusion_y: float | None = None  # y de la línea de la goma bajo el centro de la moneda
    ellipse: tuple[float, float, float, float, float] | None = None  # cx, cy, semiejes a, b, ángulo
    confidence: float = 0.0
    warning: str | None = None


def _gradients(gray: np.ndarray):
    blurred = cv2.GaussianBlur(gray.astype(np.float32), (0, 0), 1.5)
    return cv2.Sobel(blurred, cv2.CV_32F, 1, 0, ksize=3), cv2.Sobel(blurred, cv2.CV_32F, 0, 1, ksize=3)


def _radial(gx, gy, cx, cy, rho):
    h, w = gx.shape
    x, y = cx + rho * np.cos(ANGLES), cy + rho * np.sin(ANGLES)
    ok = (x >= 0) & (x < w - 1) & (y >= 0) & (y < h - 1)
    if ok.mean() < 0.6:
        return None
    xi, yi = x[ok].astype(int), y[ok].astype(int)
    return np.abs(gx[yi, xi] * np.cos(ANGLES[ok]) + gy[yi, xi] * np.sin(ANGLES[ok]))


def ring_score(gx, gy, cx, cy, r) -> float:
    """Para reconocer la moneda: borde fuerte en r y en el límite aro/centro (~0,70–0,74·r:
    no fijamos la proporción exacta), y poco borde entre medias y justo fuera."""
    values = [_radial(gx, gy, cx, cy, k * r) for k in (1.0, 0.68, 0.71, 0.74, 0.85, 1.15)]
    if any(v is None for v in values):
        return 0.0
    outer, *inner, middle, outside = (float(np.median(v)) for v in values)
    return min(outer, max(inner)) - max(middle, outside)


def outer_score(gx, gy, cx, cy, r) -> float:
    """Para medir: solo el borde exterior (23,25 mm), nítido respecto a justo dentro y fuera.
    Mediana sobre todos los ángulos: aguanta que el dedo y la goma tapen arriba y abajo."""
    values = [_radial(gx, gy, cx, cy, k * r) for k in (1.0, 0.95, 1.05)]
    if any(v is None for v in values):
        return 0.0
    edge, inside, outside = (float(np.median(v)) for v in values)
    return edge - max(inside, outside)


def _refine(gx, gy, cx, cy, r, steps=(0.05, 0.025, 0.012, 0.006), score_fn=ring_score):
    best = (score_fn(gx, gy, cx, cy, r), cx, cy, r)
    for step in steps:
        improved = True
        while improved:
            improved = False
            _, bx, by, br = best
            for dx, dy, dr in ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1)):
                x, y, rr = bx + dx * step * br, by + dy * step * br, br * (1 + dr * step)
                score = score_fn(gx, gy, x, y, rr)
                if score > best[0]:
                    best, improved = (score, x, y, rr), True
    return best


def find_coin(image: np.ndarray) -> tuple[float, float, float, float] | None:
    """(score, cx, cy, r) en píxeles de la imagen original, o None."""
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    h, w = gray.shape
    scale = DETECT_SIZE / max(h, w)
    small = cv2.resize(gray, (round(w * scale), round(h * scale)), interpolation=cv2.INTER_AREA)
    gx, gy = _gradients(small)
    sh, sw = small.shape
    found = cv2.HoughCircles(cv2.GaussianBlur(small, (0, 0), 1.5), cv2.HOUGH_GRADIENT, dp=1.5,
                             minDist=15, param1=80, param2=22,
                             minRadius=int(0.05 * min(sh, sw)), maxRadius=int(0.45 * min(sh, sw)))
    if found is None:
        return None
    ranked = sorted(((ring_score(gx, gy, *c), *c) for c in found[0][:200]), reverse=True)[:5]
    score, cx, cy, r = max((_refine(gx, gy, cx, cy, r) for _, cx, cy, r in ranked), key=lambda t: t[0])
    if score < 3:
        return None
    # Afinado final a resolución completa, en un recorte alrededor de la moneda.
    cx, cy, r = cx / scale, cy / scale, r / scale
    x0, y0 = max(int(cx - 1.4 * r), 0), max(int(cy - 1.4 * r), 0)
    x1, y1 = min(int(cx + 1.4 * r), w), min(int(cy + 1.4 * r), h)
    fgx, fgy = _gradients(gray[y0:y1, x0:x1])
    _, fx, fy, fr = _refine(fgx, fgy, cx - x0, cy - y0, r, steps=(0.02, 0.01, 0.005, 0.0025, 0.0012),
                            score_fn=outer_score)
    return score, fx + x0, fy + y0, fr


def find_occlusion(image: np.ndarray, cx: float, cy: float, r: float) -> tuple[float, float] | None:
    """Línea donde la goma tapa la moneda: (y bajo el centro, fracción de columnas que la apoyan).

    Por columna, el borde horizontal más fuerte en la mitad de abajo de la moneda (sin contar el
    límite aro/centro, que también es un borde). Luego, recta robusta (Theil–Sen) por esos puntos."""
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    _, gy = _gradients(gray)
    h, w = gray.shape
    xs, ys = [], []
    for x in np.linspace(cx - 0.6 * r, cx + 0.6 * r, 61):
        xi = int(round(x))
        if not 0 <= xi < w:
            continue
        dx = x - cx
        top, bottom = int(cy + 0.15 * r), int(min(cy + math.sqrt(max(r * r - dx * dx, 0)) + 0.02 * r, h - 1))
        if bottom <= top:
            continue
        column = np.abs(gy[top:bottom, max(xi - 2, 0): xi + 3]).mean(axis=1)
        inner_y = cy + math.sqrt(max((INNER_RATIO * r) ** 2 - dx * dx, 0)) - top
        band = int(0.03 * r)
        column[max(int(inner_y) - band, 0): int(inner_y) + band] = 0
        xs.append(x)
        ys.append(top + int(np.argmax(column)))
    if len(xs) < 10:
        return None
    xs, ys = np.array(xs), np.array(ys, dtype=float)
    slopes = [(ys[j] - ys[i]) / (xs[j] - xs[i]) for i in range(len(xs)) for j in range(i + 1, len(xs))]
    slope = float(np.median(slopes))
    intercept = float(np.median(ys - slope * xs))
    residual = np.abs(ys - (slope * xs + intercept))
    support = float((residual < 0.02 * r).mean())
    return slope * cx + intercept, support


def fit_outer_ellipse(image: np.ndarray, cx: float, cy: float, r: float, occlusion_y: float):
    """Elipse del borde exterior: la moneda casi nunca está perfectamente de cara a la cámara.
    Puntos de borde por ángulo (máximo gradiente radial entre 0,88·r y 1,12·r), sin los que tapa
    la goma; ajuste con descarte iterativo de los que no encajan (dedo, reflejos)."""
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    gx, gy = _gradients(gray)
    h, w = gray.shape
    radii = np.linspace(0.88 * r, 1.12 * r, 61)
    points, strength = [], []
    for angle in np.linspace(0, 2 * np.pi, 240, endpoint=False):
        xs, ys = cx + radii * np.cos(angle), cy + radii * np.sin(angle)
        if xs.min() < 0 or ys.min() < 0 or xs.max() >= w - 1 or ys.max() >= h - 1:
            continue
        g = np.abs(gx[ys.astype(int), xs.astype(int)] * np.cos(angle)
                   + gy[ys.astype(int), xs.astype(int)] * np.sin(angle))
        k = int(np.argmax(g))
        if ys[k] > occlusion_y - 0.02 * r:
            continue
        points.append((xs[k], ys[k]))
        strength.append(g[k])
    if len(points) < 30:
        return None
    pts = np.array(points, np.float32)[np.array(strength) >= 0.5 * np.median(strength)]
    for _ in range(4):
        if len(pts) < 20:
            return None
        (ex, ey), (width, height), angle = cv2.fitEllipse(pts)
        a, b, t = width / 2, height / 2, math.radians(angle)
        dx, dy = pts[:, 0] - ex, pts[:, 1] - ey
        u = (dx * math.cos(t) + dy * math.sin(t)) / a
        v = (-dx * math.sin(t) + dy * math.cos(t)) / b
        error = np.abs(np.sqrt(u * u + v * v) - 1)
        if error.max() < 0.01:
            break
        pts = pts[error < max(0.01, float(np.percentile(error, 80)))]
    return float(ex), float(ey), float(a), float(b), float(angle)


def _vertical_radius(a: float, b: float, angle_deg: float) -> float:
    """Distancia del centro al borde de la elipse en vertical (hacia abajo)."""
    t = math.radians(angle_deg)
    return 1 / math.sqrt((math.sin(t) / a) ** 2 + (math.cos(t) / b) ** 2)


def measure_coin(image: np.ndarray) -> CoinMeasure:
    coin = find_coin(image)
    if coin is None:
        return CoinMeasure(depth_mm=None, warning="coin_not_found")
    score, cx, cy, r = (float(v) for v in coin)
    occlusion = find_occlusion(image, cx, cy, r)
    if occlusion is None:
        return CoinMeasure(depth_mm=None, cx=cx, cy=cy, r=r, warning="occlusion_not_found")
    _, support = occlusion
    ellipse = fit_outer_ellipse(image, cx, cy, r, occlusion[0])
    if ellipse:
        ex, ey, a, b, angle = ellipse
        radius_v = _vertical_radius(a, b, angle)
        y = find_occlusion(image, ex, ey, (a + b) / 2)[0]
    else:
        ex, ey, radius_v, y = cx, cy, r, occlusion[0]
    # Medida en vertical: parte oculta respecto al radio vertical, los dos igual de inclinados.
    depth = (ey + radius_v - y) / radius_v * COIN_DIAMETER_MM / 2
    result = CoinMeasure(depth_mm=None, cx=ex, cy=ey, r=radius_v, occlusion_y=float(y),
                         ellipse=ellipse, confidence=round(min(1.0, support) * min(1.0, score / 10), 2))
    if not 0.3 <= depth <= 12:
        result.warning = "depth_out_of_range"
    elif result.confidence < MIN_CONFIDENCE:
        result.warning = "coin_low_confidence"
    else:
        result.depth_mm = round(float(depth), 2)
        if ellipse is None:
            result.warning = "ellipse_fit_failed"
    return result


def draw_debug(image: np.ndarray, m: CoinMeasure) -> np.ndarray:
    vis = image.copy()
    if m.r:
        thick = max(2, int(m.r / 150))
        if m.ellipse:
            ex, ey, a, b, angle = m.ellipse
            cv2.ellipse(vis, ((ex, ey), (2 * a, 2 * b), angle), (0, 0, 255), thick)
        else:
            cv2.circle(vis, (int(m.cx), int(m.cy)), int(m.r), (0, 0, 255), thick)
        if m.occlusion_y is not None:
            y = int(m.occlusion_y)
            cv2.line(vis, (int(m.cx - 1.2 * m.r), y), (int(m.cx + 1.2 * m.r), y), (0, 255, 0), thick)
            cv2.line(vis, (int(m.cx), y), (int(m.cx), int(m.cy + m.r)), (255, 0, 255), thick)
        label = f"{m.depth_mm} mm" if m.depth_mm is not None else (m.warning or "")
        cv2.putText(vis, label, (int(m.cx - m.r), int(m.cy - 1.1 * m.r)), cv2.FONT_HERSHEY_SIMPLEX,
                    m.r / 120, (0, 0, 255), thick)
    return vis


def main() -> None:
    from .sidewall import load_image

    parser = argparse.ArgumentParser(description="Profundidad con moneda de 1 € en la foto")
    parser.add_argument("images", nargs="+", type=Path)
    parser.add_argument("--debug", type=Path, help="carpeta donde guardar las imágenes anotadas")
    args = parser.parse_args()
    for path in args.images:
        image = load_image(path)
        m = measure_coin(image)
        print(f"{path.name}: {m.depth_mm} mm  conf={m.confidence}  {m.warning or ''}")
        if args.debug:
            args.debug.mkdir(parents=True, exist_ok=True)
            cv2.imwrite(str(args.debug / f"{path.stem}_coin.jpg"), draw_debug(image, m))


if __name__ == "__main__":
    main()
