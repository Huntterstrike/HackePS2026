"""Nivel 2: foto del flanco a TyreSpec.

Iteración 1 (sin VLM): PaddleOCR sobre la foto completa → fragmentos de texto → candidatos
de medida, descripción de servicio y DOT → se validan con el parser del nivel 1 y gana el
candidato más coherente (`validity`) y con más confianza del OCR.

Notas de entorno: Paddle 3 en Windows necesita `enable_mkldnn=False` (si no, falla con
`ConvertPirAttribute2RuntimeAttribute`). Los modelos se descargan la primera vez
(~/.paddlex/official_models). Las fotos deben ir a resolución completa: a 768 px el texto
del flanco ya no se lee.
"""

import math
import re
from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from pathlib import Path

from pydantic import BaseModel, Field

from .code_parser import SERVICE_RE, SIZE_RE, normalize, parse_code, parse_dot
from .models import TyreSpec
from .tables import LOAD_INDEX_KG

MIN_FRAGMENT_SCORE = 0.5
SERVICE_MAX_GAP = 2.0  # hueco máximo medida → "88H", en anchos de la caja de la medida

# Confusiones típicas del OCR cuando se esperaba una cifra.
TO_DIGIT = str.maketrans({"O": "0", "Q": "0", "D": "0", "@": "0", "I": "1", "L": "1", "|": "1",
                          "Z": "2", "S": "5", "B": "8", "G": "6", "T": "7"})


@dataclass
class Fragment:
    text: str
    score: float
    box: tuple[float, float, float, float]  # x, y, w, h en píxeles

    @property
    def center(self) -> tuple[float, float]:
        x, y, w, h = self.box
        return x + w / 2, y + h / 2


class SidewallReading(BaseModel):
    spec: TyreSpec
    text_bbox: list[float] | None = Field(default=None, description="[x, y, w, h] normalizado 0–1")
    fragments: list[dict] = Field(default_factory=list)


def clean(text: str) -> str:
    return re.sub(r"[^A-Z0-9/().+\- ]", "", normalize(text))


def digitize(token: str) -> str:
    """Pasa a cifras las letras confundibles, salvo la R de la medida y la letra final
    (código de velocidad), que sí son letras."""
    if len(token) < 2:
        return token
    body, last = token[:-1], token[-1]
    body = re.sub(r"(?<=\d)R(?=\S)", "\0", body)  # protege la R de "60R15"
    body = body.translate(TO_DIGIT).replace("\0", "R")
    return body + last.translate(TO_DIGIT) if last.isdigit() or last in "OQ@IL|" else body + last


def variants(text: str) -> list[str]:
    base = clean(text)
    fixed = " ".join(digitize(token) for token in base.split())
    return [base] if fixed == base else [base, fixed]


ROT180 = str.maketrans({"6": "9", "9": "6"})


def rotated_180(text: str) -> str:
    """Lectura de un texto que estaba boca abajo y el OCR no giró: "H88" -> "88H".
    El 8, la H, el 0, el 1… son iguales girados; el 6 y el 9 se intercambian."""
    return text[::-1].translate(ROT180)


def _service_only(text: str) -> bool:
    """El fragmento es solo índice + velocidad ("88H") y el índice existe en la tabla de carga:
    descarta lecturas imposibles como "10T" u "01S" (IMG_5505, IMG_5510)."""
    match = SERVICE_RE.search(text)
    return (bool(match) and match.group().strip() == text.strip()
            and int(match["li"]) in LOAD_INDEX_KG)


def _service_variants(fragment: Fragment) -> list[str]:
    readings = variants(fragment.text)
    return readings + [rotated_180(r) for r in readings]


def _best_service(fragments: list[Fragment]) -> str:
    """Sin medida: el fragmento que sea solo índice + velocidad con más confianza."""
    best = ("", 0.0)
    for fragment in fragments:
        for text in _service_variants(fragment):
            if _service_only(text) and fragment.score > best[1]:
                best = (text, fragment.score)
    return best[0]


def _distance(a: Fragment, b: Fragment) -> float:
    (ax, ay), (bx, by) = a.center, b.center
    return math.hypot(ax - bx, ay - by)


def _gap(a: Fragment, b: Fragment) -> float:
    """Hueco entre las dos cajas (0 si se tocan o se solapan)."""
    ax, ay, aw, ah = a.box
    bx, by, bw, bh = b.box
    dx = max(0.0, max(ax, bx) - min(ax + aw, bx + bw))
    dy = max(0.0, max(ay, by) - min(ay + ah, by + bh))
    return math.hypot(dx, dy)


def _size_candidates(fragments: list[Fragment]) -> list[tuple[str, Fragment, float]]:
    """(texto de la medida, fragmento, score) para cada fragmento o par de fragmentos
    vecinos que contienen una medida."""
    found = []
    for fragment in fragments:
        for text in variants(fragment.text):
            match = SIZE_RE.search(text)
            if match:
                found.append((text[match.start():], fragment, fragment.score))
    # La medida puede venir partida en dos cajas: "185/60" + "R15".
    for a in fragments:
        near = sorted((f for f in fragments if f is not a), key=lambda f: _gap(a, f))[:2]
        for b in near:
            if _gap(a, b) > 2 * max(a.box[3], b.box[3]):
                continue
            for text in variants(f"{a.text}{b.text}"):
                match = SIZE_RE.search(text)
                if match:
                    found.append((text[match.start():], a, min(a.score, b.score) * 0.9))
    return found


def _service_text(size_text: str, anchor: Fragment, fragments: list[Fragment]) -> str:
    """Índice de carga + velocidad: primero en el propio fragmento; si no, el fragmento más
    cercano que sea solo eso ("88H"), a menos de SERVICE_MAX_GAP anchos de la medida
    (entre la medida y el índice suele haber un logo)."""
    size_end = SIZE_RE.search(size_text).end()
    if SERVICE_RE.search(size_text[size_end:]):
        return ""
    limit = SERVICE_MAX_GAP * anchor.box[2]
    near = sorted((f for f in fragments if f is not anchor), key=lambda f: _gap(anchor, f))
    for fragment in (f for f in near if _gap(anchor, f) <= limit):
        for text in _service_variants(fragment):
            if _service_only(text):
                return text
    return ""


def _dot_text(fragments: list[Fragment], today: date) -> tuple[str, float]:
    """Código de fecha DOT. Con 'DOT' leído: el texto de ese fragmento y sus vecinos.
    Sin 'DOT': el fragmento de 4 cifras con fecha válida y más confianza."""
    for fragment in fragments:
        cleaned = clean(fragment.text)
        if "DOT" in cleaned:
            # El DOT va repartido en varias cajas en línea (planta, tamaño, fecha en un óvalo).
            limit = 12 * fragment.box[3]
            near = [f for f in sorted((f for f in fragments if f is not fragment),
                                      key=lambda f: _gap(fragment, f))[:4]
                    if _gap(fragment, f) <= limit]
            after = cleaned.split("DOT", 1)[1]
            parts = [after, *(" ".join(digitize(t) for t in clean(f.text).split()) for f in near)]
            # La fecha es un grupo de exactamente 4 cifras: el primero con fecha válida, mirando
            # primero en el propio fragmento y luego del vecino más cercano al más lejano.
            # Evita tomar "193" de un código de planta como fecha de antes del 2000 (IMG_5522).
            for part in parts:
                for code in re.findall(r"(?<!\d)\d{4}(?!\d)", part):
                    if parse_dot(code, today, []):
                        return f"DOT {code}", fragment.score
            return "DOT " + " ".join(p.strip() for p in parts if p.strip()), fragment.score
    best = ("", 0.0)
    for fragment in fragments:
        for text in variants(fragment.text):
            code = re.sub(r"[^0-9]", "", text)
            if len(code) == 4 and len(text.replace(" ", "")) <= 5 and parse_dot(code, today, []):
                if fragment.score > best[1]:
                    best = (f"DOT {code}", fragment.score * 0.8)  # sin prefijo: menos fiable
    return best


def spec_from_fragments(fragments: list[Fragment], width: int, height: int,
                        today: date | None = None) -> SidewallReading:
    today = today or date.today()
    fragments = [f for f in fragments if f.score >= MIN_FRAGMENT_SCORE and f.text.strip()]
    dump = [{"text": f.text, "score": round(f.score, 3)} for f in fragments]
    dot_text, dot_score = _dot_text(fragments, today)

    best: tuple[float, TyreSpec, Fragment] | None = None
    for size_text, anchor, score in _size_candidates(fragments):
        service = _service_text(size_text, anchor, fragments)
        spec = parse_code(f"{size_text} {service} {dot_text}".strip(), today=today)
        rank = spec.confidence * score
        if best is None or rank > best[0]:
            best = (rank, spec, anchor)

    if best is None:
        # Sin medida: devolver lo que sí se haya leído (índice, velocidad, DOT) puntúa en parte.
        partial = f"{_best_service(fragments)} {dot_text}".strip()
        spec = parse_code(partial, today=today) if partial else TyreSpec()
        if spec.load_index is not None and spec.load_index not in LOAD_INDEX_KG:
            # Índice sacado de ruido dentro del texto del DOT ("MRE11Y"): no se devuelve.
            spec.load_index = spec.load_index_dual = spec.load_kg = None
            spec.speed_rating = spec.speed_kmh = None
        spec.warnings = ["size_not_read"] + [w for w in spec.warnings if w.startswith("dot")]
        spec.confidence = 0.0
        return SidewallReading(spec=spec, fragments=dump)

    rank, spec, anchor = best
    if dot_text and dot_score < 0.8:
        spec.warnings.append("dot_low_confidence")
    spec.confidence = round(rank, 2)
    x, y, w, h = anchor.box
    bbox = [round(x / width, 4), round(y / height, 4), round(w / width, 4), round(h / height, 4)]
    return SidewallReading(spec=spec, text_bbox=bbox, fragments=dump)


@lru_cache(maxsize=1)
def _ocr():
    from paddleocr import PaddleOCR  # import perezoso: el nivel 1 no paga los segundos de Paddle

    return PaddleOCR(
        lang="en",
        text_detection_model_name="PP-OCRv5_mobile_det",
        text_recognition_model_name="en_PP-OCRv5_mobile_rec",
        use_doc_orientation_classify=False,
        use_doc_unwarping=False,
        use_textline_orientation=True,  # texto boca abajo en la mitad inferior de la rueda
        enable_mkldnn=False,
    )


def open_pil(image_path: str | Path):
    """Imagen PIL RGB con la rotación EXIF aplicada; acepta HEIC del iPhone."""
    from PIL import Image, ImageOps

    try:
        import pillow_heif

        pillow_heif.register_heif_opener()
    except ImportError:
        pass
    return ImageOps.exif_transpose(Image.open(image_path)).convert("RGB")


def load_image(image_path: str | Path):
    """BGR numpy con la rotación EXIF aplicada; acepta HEIC del iPhone."""
    import numpy as np

    return np.ascontiguousarray(np.asarray(open_pil(image_path))[:, :, ::-1])


def ocr_fragments(image) -> list[Fragment]:
    result = _ocr().predict(image)[0]
    fragments = []
    for text, score, poly in zip(result["rec_texts"], result["rec_scores"], result["rec_polys"]):
        xs, ys = [p[0] for p in poly], [p[1] for p in poly]
        box = (float(min(xs)), float(min(ys)), float(max(xs) - min(xs)), float(max(ys) - min(ys)))
        fragments.append(Fragment(text=str(text), score=float(score), box=box))
    return fragments


GOOD_ENOUGH = 0.9  # con esta confianza y DOT leído no se prueban más orientaciones


def _unrotate_bbox(bbox: list[float] | None, rotation: str) -> list[float] | None:
    """Caja normalizada de la imagen girada a la imagen original."""
    if bbox is None or rotation == "0":
        return bbox
    x, y, w, h = bbox
    if rotation == "cw":  # original (x, y) -> girada (1 - y, x)
        return [round(y, 4), round(1 - x - w, 4), round(h, 4), round(w, 4)]
    return [round(1 - y - h, 4), round(x, 4), round(h, 4), round(w, 4)]  # ccw


def ocr_texts_pil(image) -> list[str]:
    """Textos que lee PaddleOCR en una imagen PIL pequeña (p. ej. el recorte del DOT)."""
    import numpy as np

    array = np.ascontiguousarray(np.asarray(image.convert("RGB"))[:, :, ::-1])
    return [f.text for f in ocr_fragments(array) if f.score >= MIN_FRAGMENT_SCORE]


def read_sidewall_detailed(image_path: str | Path) -> SidewallReading:
    """OCR a 0°; si no basta, también con la foto girada 90° a cada lado, porque la medida
    puede caer en un lateral de la rueda y el OCR solo endereza texto boca abajo (180°)."""
    import cv2

    image = load_image(image_path)
    readings: list[SidewallReading] = []
    for rotation, code in (("0", None), ("cw", cv2.ROTATE_90_CLOCKWISE),
                           ("ccw", cv2.ROTATE_90_COUNTERCLOCKWISE)):
        view = image if code is None else cv2.rotate(image, code)
        height, width = view.shape[:2]
        reading = spec_from_fragments(ocr_fragments(view), width, height)
        reading.text_bbox = _unrotate_bbox(reading.text_bbox, rotation)
        for fragment in reading.fragments:
            fragment["rotation"] = rotation
        readings.append(reading)
        if reading.spec.confidence >= GOOD_ENOUGH and reading.spec.dot:
            break
    return merge_readings(readings)


def merge_readings(readings: list[SidewallReading]) -> SidewallReading:
    """La lectura con más confianza; si le falta el DOT, el DOT de otra orientación."""
    best = max(readings, key=lambda r: (r.spec.confidence, r.spec.load_index is not None))
    spec = best.spec.model_copy(deep=True)
    if spec.dot is None:
        donors = [r.spec for r in readings if r.spec.dot is not None]
        if donors:
            donor = max(donors, key=lambda s: s.confidence)
            spec.dot = donor.dot
            spec.warnings = [w for w in spec.warnings if w != "dot_not_found"]
            spec.warnings += [w for w in donor.warnings if w.startswith("dot_") and w not in spec.warnings]
            dot_code = f"DOT {spec.dot.week:02d}{spec.dot.year % 100:02d}"
            spec.raw_text = f"{spec.raw_text} {dot_code}" if spec.raw_text else dot_code
    fragments = [f for r in readings for f in r.fragments]
    return SidewallReading(spec=spec, text_bbox=best.text_bbox, fragments=fragments)


def read_sidewall(image_path: str | Path) -> TyreSpec:
    return read_sidewall_detailed(image_path).spec
