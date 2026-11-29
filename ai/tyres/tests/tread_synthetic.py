"""Banda de rodadura sintética en 3D vista por una cámara de móvil que se mueve, para probar el paralaje.

Superficie de los tacos en z = z0 (mm desde la cámara), cuatro ranuras longitudinales de 9 mm de ancho con
el fondo a z0 + d, laminillas transversales en los tacos, flanco liso a los lados y la caída de luz de la
linterna. Cada píxel se traza como un rayo: si cae en una ranura y llega al fondo, se ve el fondo (con su
propia textura, a z0 + d); si no, la pared. Así el fondo se mueve menos que los tacos al desplazar la
cámara, exactamente como en la realidad."""

import cv2
import numpy as np

from ai.tyres.tread_video import FOCAL_RATIO, TREAD_WIDTH_RATIO

NOISE = cv2.GaussianBlur(np.random.default_rng(7).normal(0, 1, (1024, 1024)).astype(np.float32), (0, 0), 1.6)
NOISE /= NOISE.std()
PX_PER_MM = 6.0
GROOVES_MM = (-50.0, -17.0, 17.0, 50.0)   # izquierda, centro (2), derecha de la imagen
GROOVE_WIDTH_MM = 9.0
HALF_BAND_MM = 80.0                       # banda de 160 mm
TYRE_WIDTH_MM = 2 * HALF_BAND_MM / TREAD_WIDTH_RATIO   # la medida que daría esa banda (~205)


def _sample(x_mm, y_mm, offset=0.0):
    map_x = ((x_mm + offset) * PX_PER_MM).astype(np.float32)
    map_y = (y_mm * PX_PER_MM).astype(np.float32)
    return cv2.remap(NOISE, map_x, map_y, cv2.INTER_LINEAR, borderMode=cv2.BORDER_WRAP)


def render(depths=(3.0, 5.5, 7.0), cam_x=0.0, cam_y=0.0, pan=0.0, z0=260.0, size=(540, 960), seed=0):
    """Fotograma BGR. `depths` = mm de las ranuras de la izquierda, el centro y la derecha de la imagen.
    `cam_x`, `cam_y`: desplazamiento de la cámara (mm). `pan`: giro de la cámara (rad), sin desplazarse."""
    w, h = size
    focal = FOCAL_RATIO * max(w, h)
    u, v = np.meshgrid(np.arange(w, dtype=np.float32) - w / 2, np.arange(h, dtype=np.float32) - h / 2)
    rx, ry = u / focal + pan, v / focal
    xt, yt = cam_x + z0 * rx, cam_y + z0 * ry
    image = 150 + 28 * _sample(xt, yt)
    image = np.where((np.mod(yt, 22.0) < 1.5), image * 0.7, image)                     # laminillas
    image = np.where(np.abs(xt) >= HALF_BAND_MM, 95 + 3 * _sample(xt, yt, 300.0), image)  # flanco liso
    per_groove = (depths[0], depths[1], depths[1], depths[2])
    for centre, depth in zip(GROOVES_MM, per_groove):
        inside = np.abs(xt - centre) <= GROOVE_WIDTH_MM / 2
        xb, yb = cam_x + (z0 + depth) * rx, cam_y + (z0 + depth) * ry
        floor = 95 + 30 * _sample(xb, yb, 500.0)
        reaches = inside & (np.abs(xb - centre) <= GROOVE_WIDTH_MM / 2)
        image = np.where(reaches, floor, np.where(inside, 60.0, image))
    image *= 1.2 - 0.9 * ((u / w) ** 2 + (v / h) ** 2)                                  # linterna
    image += np.random.default_rng(seed).normal(0, 1.5, image.shape)
    return cv2.cvtColor(np.clip(image, 0, 255).astype(np.uint8), cv2.COLOR_GRAY2BGR)


def write_video(path, depths=(3.0, 5.5, 7.0), frames=28, slide_mm=45.0, pan_rad=0.0, across=False,
                size=(540, 960)):
    """Vídeo MJPG: la cámara se desliza `slide_mm` a lo largo de la banda (o a lo ancho con `across`), o
    solo gira `pan_rad` si `slide_mm` es 0. `size=(960, 540)`: móvil en horizontal."""
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), 30, size)
    for i in range(frames):
        t = i / (frames - 1)
        move = slide_mm * t
        writer.write(render(depths, cam_x=move if across else 0.0, cam_y=0.0 if across else move,
                            pan=pan_rad * t, size=size, seed=i))
    writer.release()
    return path
