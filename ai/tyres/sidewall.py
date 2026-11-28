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
    match = SERVICE_RE.search(text)
    return bool(match) and match.group().strip() == text.strip()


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
            limit = 6 * fragment.box[3]
            near = [f for f in sorted(fragments, key=lambda f: _distance(fragment, f))[1:4]
                    if _distance(fragment, f) <= limit]
            near.sort(key=lambda f: f.box[0])
            after = cleaned.split("DOT", 1)[1]
            parts = [after, *(" ".join(digitize(t) for t in clean(f.text).split()) for f in near)]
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


def load_image(image_path: str | Path):
    """BGR numpy con la rotación EXIF aplicada; acepta HEIC del iPhone."""
    import numpy as np
    from PIL import Image, ImageOps

    try:
        import pillow_heif

        pillow_heif.register_heif_opener()
    except ImportError:
        pass
    image = ImageOps.exif_transpose(Image.open(image_path)).convert("RGB")
    return np.ascontiguousarray(np.asarray(image)[:, :, ::-1])


def ocr_fragments(image) -> list[Fragment]:
    result = _ocr().predict(image)[0]
    fragments = []
    for text, score, poly in zip(result["rec_texts"], result["rec_scores"], result["rec_polys"]):
        xs, ys = [p[0] for p in poly], [p[1] for p in poly]
        box = (float(min(xs)), float(min(ys)), float(max(xs) - min(xs)), float(max(ys) - min(ys)))
        fragments.append(Fragment(text=str(text), score=float(score), box=box))
    return fragments


def read_sidewall_detailed(image_path: str | Path) -> SidewallReading:
    image = load_image(image_path)
    height, width = image.shape[:2]
    return spec_from_fragments(ocr_fragments(image), width, height)


def read_sidewall(image_path: str | Path) -> TyreSpec:
    return read_sidewall_detailed(image_path).spec
