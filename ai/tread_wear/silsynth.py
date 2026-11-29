"""Fotos sintéticas del protocolo de silueta: neumático oscuro contra un folio blanco, moneda de 1 € de pie sobre
la costilla, con cámara de móvil (perspectiva, desenfoque, ruido y JPEG). Profundidades conocidas.

render(depths, target, ...) -> (bgr, truth_mm)
"""
import cv2
import numpy as np

from . import silsim as S

GROOVE_Y = (-45.0, -15.0, 15.0, 45.0)   # 205/55 R16: dos centrales y dos exteriores
GROOVE_W = 8.0
COIN_MM = 23.25


def _outline(r_of, C, Rm, f, us):
    """Fila del contorno para cada columna (bisección, como silsim.silhouette pero con columnas dadas)."""
    cols = len(us)
    v_lo = np.full(cols, -0.45 * f)
    v_hi = np.full(cols, 0.45 * f)
    xs = np.linspace(-90, 90, 1800)
    for _ in range(26):
        vm = (v_lo + v_hi) / 2
        dirs = np.stack([us / f, vm / f, np.ones(cols)], axis=1) @ Rm
        t = (xs[None, :] - C[0]) / dirs[:, 0:1]
        P = C[None, None, :] + t[..., None] * dirs[:, None, :]
        theta = np.arctan2(P[..., 0], P[..., 2])
        inside = np.hypot(P[..., 0], P[..., 2]) <= r_of(P[..., 1], theta)
        hit = inside.any(axis=1)
        v_hi = np.where(hit, vm, v_hi)
        v_lo = np.where(hit, v_lo, vm)
    return (v_lo + v_hi) / 2


def render(depths, target=1, L=300.0, misalign=0.0, h=0.0, coin_side=1, coin_dx=0.0, width=2000, height=1500,
           f=None, roll_deg=0.0, seed=0, blur=1.1, noise=2.5, jpeg=88, card=225, tyre=38, coin_y=None):
    """depths: mm de cada ranura (GROOVE_Y). target: índice de la ranura alineada. misalign: mm de desplazamiento
    lateral de la cámara. h: mm por encima (+) o por debajo (−) del punto tangente. coin_side: costilla a un lado
    (+1) u otro (−1) de la ranura; coin_dx: mm de la moneda hacia la cámara (−) o más allá (+) del punto tangente."""
    rng = np.random.default_rng(seed)
    f = f or 0.725 * width                 # 26 mm equivalentes en 4:3
    grooves = [(y, GROOVE_W, d) for y, d in zip(GROOVE_Y, depths)]
    r_of = S.make_profile(grooves)
    yc = GROOVE_Y[target] + misalign
    C = np.array([-L, yc, S.R + h])
    T = np.array([0.0, yc, S.R])
    Rm = S.look_at(C, T)
    us = np.arange(width) - width / 2 + 0.5
    v = _outline(r_of, C, Rm, f, us)
    rows = np.arange(height)[:, None] - height / 2 + 0.5
    # Fondo: folio blanco con un degradado suave; neumático: goma oscura con textura.
    yy, xx = np.mgrid[0:height, 0:width]
    bg = card - 18 * (xx / width - 0.5) ** 2 * 4 - 10 * yy / height
    tex = cv2.GaussianBlur(rng.normal(0, 7, (height, width)).astype(np.float32), (0, 0), 2.0)
    img = np.repeat(bg[..., None], 3, axis=2).astype(np.float32)
    tyre_mask = rows >= v[None, :]
    # Antialiasing vertical del contorno: fracción de píxel cubierta.
    cover = np.clip(rows + 0.5 - v[None, :], 0, 1)
    tyre_rgb = (tyre + tex)[..., None] * np.array([1.0, 1.0, 1.02])

    # Moneda: disco de pie en el plano x = coin_dx, sobre la costilla de al lado de la ranura.
    cy_mm = coin_y if coin_y is not None else GROOVE_Y[target] + coin_side * (GROOVE_W / 2 + 4 + COIN_MM / 2)
    base_r = r_of(np.array([cy_mm]), np.array([0.0]))[0]
    z_base = np.sqrt(base_r ** 2 - coin_dx ** 2)
    phi = np.linspace(0, 2 * np.pi, 720)
    rad = COIN_MM / 2
    pts = np.stack([np.full_like(phi, coin_dx), cy_mm + rad * np.cos(phi), z_base + rad + rad * np.sin(phi)], axis=1)
    pu, pv = S.project(Rm, C, f, pts)
    poly = np.stack([pu + width / 2, pv + height / 2], axis=1)
    inner = np.stack([pu * 0 + width / 2, pv * 0 + height / 2], axis=1)
    cu, cv_ = S.project(Rm, C, f, np.array([coin_dx, cy_mm, z_base + rad]))
    inner = np.stack([(pu - cu) * 0.71 + cu + width / 2, (pv - cv_) * 0.71 + cv_ + height / 2], axis=1)
    SS = 4  # supermuestreo de la moneda
    mask_outer = np.zeros((height * SS, width * SS), np.uint8)
    mask_inner = np.zeros_like(mask_outer)
    cv2.fillPoly(mask_outer, [np.round(poly * SS).astype(np.int32)], 255)
    cv2.fillPoly(mask_inner, [np.round(inner * SS).astype(np.int32)], 255)
    mo = cv2.resize(mask_outer, (width, height), interpolation=cv2.INTER_AREA).astype(np.float32)[..., None] / 255
    mi = cv2.resize(mask_inner, (width, height), interpolation=cv2.INTER_AREA).astype(np.float32)[..., None] / 255
    shade = 1 - 0.15 * (yy / height)[..., None]
    gold = np.array([70, 165, 200], np.float32) * shade
    silver = np.array([185, 188, 190], np.float32) * shade
    coin_rgb = gold * (1 - mi / np.maximum(mo, 1e-3)) + silver * (mi / np.maximum(mo, 1e-3))
    coin_rgb = np.where(mo > 0, coin_rgb, 0)

    cov = cover[..., None]
    if coin_dx > 0:   # moneda más allá del punto tangente: la goma la tapa
        img = img * (1 - mo) + coin_rgb * mo
        img = img * (1 - cov) + tyre_rgb * cov
    else:
        img = img * (1 - cov) + tyre_rgb * cov
        img = img * (1 - mo) + coin_rgb * mo
    img = cv2.GaussianBlur(img, (0, 0), blur)
    img = img + rng.normal(0, noise, img.shape)
    img = np.clip(img, 0, 255).astype(np.uint8)
    if roll_deg:
        M = cv2.getRotationMatrix2D((width / 2, height / 2), roll_deg, 1.0)
        img = cv2.warpAffine(img, M, (width, height), borderMode=cv2.BORDER_REPLICATE)
    if jpeg:
        img = cv2.imdecode(cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, jpeg])[1], cv2.IMREAD_COLOR)
    return img, float(depths[target])
