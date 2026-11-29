"""Simulador de la silueta superior de un neumático (trazado de rayos) para medir las tolerancias del protocolo.

Eje de la rueda = Y (lateral). Punto tangente arriba: (0, 0, R). Cámara en (−L, yc, R + h) mirando a (0, yc, R).
Para cada columna de la imagen se busca por bisección la fila más alta en la que el rayo toca el neumático.
`measure` mide la profundidad como en la foto real: muesca (px) entre la línea de las costillas y el fondo,
pasada a mm con una moneda de 23,25 mm de pie sobre la banda en el punto más alto (x = 0).
"""
import numpy as np

R = 316.0           # 205/55 R16
TREAD = 80.0        # media anchura de la banda plana
CROWN_R = 600.0     # radio transversal de la corona
COIN = 23.25


def make_profile(grooves, twi=None):
    """grooves: lista (y_centro, anchura, profundidad). twi: (índice_ranura, theta_centro) o None."""
    def r_of(y, theta):
        ay = np.abs(y)
        r = R - y ** 2 / (2 * CROWN_R)
        sh = np.clip(ay - TREAD, 0, None)
        r = r - np.where(sh <= 20, 20 - np.sqrt(np.clip(400 - sh ** 2, 0, None)), 20 + (sh - 20) * 5)
        for i, (yc, w, d) in enumerate(grooves):
            dist = np.abs(y - yc)
            depth = d * np.clip((w / 2 - dist) / 1.0, 0, 1)        # paredes con 1 mm de transición
            if twi is not None and twi[0] == i:
                on_twi = np.abs(theta - twi[1]) * R < 6.0           # testigo de 12 mm de largo
                depth = np.where(on_twi, np.clip(depth - 1.6, 0, None), depth)
            r = r - depth
        return r
    return r_of


def look_at(C, T):
    fwd = (T - C) / np.linalg.norm(T - C)
    up = np.array([0, 0, 1.0])
    right = np.cross(fwd, up)
    right /= np.linalg.norm(right)
    down = np.cross(fwd, right)
    return np.stack([right, down, fwd])   # filas: ejes u, v, z de la cámara


def project(Rm, C, f, P):
    q = (P - C) @ Rm.T
    return f * q[..., 0] / q[..., 2], f * q[..., 1] / q[..., 2]


def silhouette(r_of, L, yc=0.0, h=0.0, f=None, cols=1400, half_span=115.0, coin_y=None):
    C = np.array([-L, yc, R + h])
    T = np.array([0.0, yc, R])
    f = f or 16.0 * L
    Rm = look_at(C, T)
    # columnas que cubren y ∈ [−half_span, half_span] en el punto tangente
    ul, _ = project(Rm, C, f, np.array([0, -half_span, R]))
    ur, _ = project(Rm, C, f, np.array([0, half_span, R]))
    us = np.linspace(min(ul, ur), max(ul, ur), cols)
    v_lo = np.full(cols, -0.3 * f)    # seguro que no toca
    v_hi = np.full(cols, 0.3 * f)     # seguro que toca
    xs = np.linspace(-140, 140, 2800)
    for _ in range(28):
        vm = (v_lo + v_hi) / 2
        dirs = np.stack([us / f, vm / f, np.ones(cols)], axis=1) @ Rm      # al mundo
        t = (xs[None, :] + L) / dirs[:, 0:1]
        P = C[None, None, :] + t[..., None] * dirs[:, None, :]
        theta = np.arctan2(P[..., 0], P[..., 2])
        inside = np.hypot(P[..., 0], P[..., 2]) <= r_of(P[..., 1], theta)
        hit = inside.any(axis=1)
        v_hi = np.where(hit, vm, v_hi)
        v_lo = np.where(hit, v_lo, vm)
    _, v_c0 = project(Rm, C, f, np.array([0, coin_y if coin_y is not None else yc, R]))
    _, v_c1 = project(Rm, C, f, np.array([0, coin_y if coin_y is not None else yc, R + COIN]))
    coin_px = abs(v_c1 - v_c0)
    # posición lateral de cada columna: proyección exacta de la línea x=0, z=R (no lineal con la perspectiva)
    ys = np.linspace(-half_span, half_span, 4001)
    uline, _ = project(Rm, C, f, np.stack([np.zeros_like(ys), ys, np.full_like(ys, R)], axis=1))
    order = np.argsort(uline)
    y_at = np.interp(us, uline[order], ys[order])
    return us, (v_lo + v_hi) / 2, coin_px, y_at


def measure(us, v, coin_px, y_at, grooves):
    out = []
    for yc, w, d in grooves:
        g = np.abs(y_at - yc) < w / 2 - 0.5
        left = (y_at > yc - w / 2 - 6) & (y_at < yc - w / 2 - 1)
        right = (y_at > yc + w / 2 + 1) & (y_at < yc + w / 2 + 6)
        rib = np.concatenate([v[left], v[right]])
        ribx = np.concatenate([us[left], us[right]])
        a, b = np.polyfit(ribx, rib, 1)
        notch = np.max(v[g] - (a * us[g] + b))          # v crece hacia abajo
        out.append(notch * COIN / coin_px)
    return np.array(out)
