"""Flanco con Gemini: código de la rueda + estado del flanco en una sola llamada.

- El código que devuelve Gemini pasa por el parser del nivel 1 (validación y campos).
- Si Gemini falla o su lectura no es válida, respaldo con PaddleOCR (sidewall.py, ~2 min/foto).
- El estado del flanco nunca se inventa: sin respuesta de la IA sale `unknown` con aviso.
"""

from dataclasses import dataclass, field
from datetime import date

from pydantic import BaseModel, Field

from . import gemini
from .code_parser import parse_code
from .models import TyreSpec


GEMINI_TRUST = 0.95      # Gemini no da confianza: validez del parser × este factor

FINDING_TYPES = ["crack", "cut", "bulge", "puncture", "abrasion", "other"]
SEVERITIES = ["low", "medium", "high"]
CONDITIONS = ["ok", "warning", "damaged", "unknown"]

PROMPT = """Eres un mecánico revisando la foto del flanco de un neumático (puede estar montado en un coche).

1. Transcribe el texto moldeado del flanco, tal cual aparece, sin inventar:
   - size_code: la medida, p. ej. "205/55R16" o "185/60 R15". Vacío si no se lee con seguridad.
   - service_description: índice de carga y velocidad junto a la medida, p. ej. "91V" o "88H". Vacío si no se lee.
   - dot_date: las 4 cifras de la fecha DOT (semana y año, p. ej. "3423"), normalmente en un óvalo tras "DOT". Vacío si no se ve.
   - brand y model: marca y modelo del neumático si se leen. Vacío si no.
   - size_box_2d y dot_box_2d: [ymin, xmin, ymax, xmax] en escala 0-1000 de la medida y de la
     fecha DOT en la foto. Lista vacía si no se ven.
   El texto puede estar girado, en vertical o boca abajo: léelo igualmente.
2. Revisa la goma del flanco y lista los daños reales:
   - crack: grietas o cuarteado por envejecimiento; cut: cortes; bulge: bultos o hernias;
     puncture: pinchazos; abrasion: rozaduras contra el bordillo; other: otro daño.
   - severity: low (estético), medium (vigilar), high (peligroso: bulto, corte profundo, cuerdas a la vista).
   - box_2d: [ymin, xmin, ymax, xmax] del daño en escala 0-1000.
   - description: una frase corta en español.
   Ignora suciedad, agua, reflejos, el texto y los dibujos moldeados, y los daños de la llanta.
3. condition: ok (sin daños), warning (daños leves o a vigilar), damaged (algún daño high),
   unknown (la foto no deja ver bien el flanco).
No supongas nada que no se vea en la foto."""

SCHEMA = {
    "type": "object",
    "properties": {
        "size_code": {"type": "string"},
        "service_description": {"type": "string"},
        "dot_date": {"type": "string"},
        "brand": {"type": "string"},
        "model": {"type": "string"},
        "size_box_2d": {"type": "array", "items": {"type": "number"}},
        "dot_box_2d": {"type": "array", "items": {"type": "number"}},
        "condition": {"type": "string", "enum": CONDITIONS},
        "findings": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "type": {"type": "string", "enum": FINDING_TYPES},
                    "severity": {"type": "string", "enum": SEVERITIES},
                    "description": {"type": "string"},
                    "box_2d": {"type": "array", "items": {"type": "number"}},
                },
                "required": ["type", "severity", "description"],
            },
        },
    },
    "required": ["size_code", "service_description", "dot_date", "brand", "model", "condition", "findings"],
}


class Finding(BaseModel):
    type: str
    severity: str
    description: str
    bbox: list[float] | None = Field(default=None, description="[x, y, w, h] normalizado 0–1")


class SidewallCondition(BaseModel):
    status: str = "unknown"
    findings: list[Finding] = Field(default_factory=list)
    source: str | None = None
    warnings: list[str] = Field(default_factory=list)


@dataclass
class SidewallAnalysis:
    spec: TyreSpec
    condition: SidewallCondition
    reader: str
    brand: str | None = None
    model: str | None = None
    text_bbox: list[float] | None = None  # medida, [x, y, w, h] 0–1
    dot_bbox: list[float] | None = None
    notes: list[str] = field(default_factory=list)


def box_to_bbox(box) -> list[float] | None:
    """[ymin, xmin, ymax, xmax] en 0–1000 → [x, y, w, h] en 0–1."""
    if not isinstance(box, list) or len(box) != 4:
        return None
    try:
        ymin, xmin, ymax, xmax = (min(max(float(v), 0.0), 1000.0) / 1000 for v in box)
    except (TypeError, ValueError):
        return None
    if xmax <= xmin or ymax <= ymin:
        return None
    return [round(xmin, 4), round(ymin, 4), round(xmax - xmin, 4), round(ymax - ymin, 4)]


def condition_from_reply(reply: dict) -> SidewallCondition:
    findings = []
    for item in reply.get("findings") or []:
        if item.get("type") not in FINDING_TYPES or item.get("severity") not in SEVERITIES:
            continue
        findings.append(Finding(type=item["type"], severity=item["severity"],
                                description=str(item.get("description", ""))[:200],
                                bbox=box_to_bbox(item.get("box_2d"))))
    status = reply.get("condition") if reply.get("condition") in CONDITIONS else "unknown"
    # Coherencia: un daño grave no puede dar "ok".
    if any(f.severity == "high" for f in findings):
        status = "damaged"
    elif findings and status == "ok":
        status = "warning"
    return SidewallCondition(status=status, findings=findings, source="gemini")


def spec_from_reply(reply: dict, today: date | None = None) -> TyreSpec:
    size = str(reply.get("size_code") or "").strip()
    service = str(reply.get("service_description") or "").strip()
    dot = "".join(ch for ch in str(reply.get("dot_date") or "") if ch.isdigit())
    text = " ".join(part for part in (size, service, f"DOT {dot}" if dot else "") if part)
    spec = parse_code(text, today=today) if text else TyreSpec(warnings=["size_not_read"])
    spec.confidence = round(spec.confidence * GEMINI_TRUST, 2)
    return spec


def analyze_with_gemini(image, today: date | None = None, model: str | None = None) -> SidewallAnalysis:
    model = model or gemini.tyre_model()
    reply = gemini.ask([{"text": PROMPT}, gemini.jpeg_part(image)], SCHEMA, model=model)
    return SidewallAnalysis(
        spec=spec_from_reply(reply, today), condition=condition_from_reply(reply), reader=model,
        brand=(reply.get("brand") or None), model=(reply.get("model") or None),
        text_bbox=box_to_bbox(reply.get("size_box_2d")), dot_bbox=box_to_bbox(reply.get("dot_box_2d")),
    )


DOT_CROP_MARGIN = 1.0  # la caja de Gemini es aproximada: se amplía un 100 % por cada lado


def crop_box(image, bbox: list[float], margin: float = DOT_CROP_MARGIN):
    width, height = image.size
    x, y, w, h = bbox[0] * width, bbox[1] * height, bbox[2] * width, bbox[3] * height
    pad = max(w, h) * margin
    return image.crop((int(max(x - pad, 0)), int(max(y - pad, 0)),
                       int(min(x + w + pad, width)), int(min(y + h + pad, height))))


def dot_codes_in_texts(texts: list[str], today: date) -> list[str]:
    """Códigos de fecha DOT válidos (4 cifras) en los textos de un OCR, en orden de aparición."""
    import re

    from .code_parser import parse_dot
    from .sidewall import TO_DIGIT

    codes = []
    for text in texts:
        for token in text.upper().split():
            core = re.sub(r"[^A-Z0-9]", "", token).removeprefix("DOT")
            # Exactamente 4 caracteres y al menos 3 ya eran cifras: "4617)" o "(I510" sí,
            # palabras como "SILICA" (→ 5111CA, IMG_5499) no.
            if len(core) != 4 or sum(ch.isdigit() for ch in core) < 3:
                continue
            code = core.translate(TO_DIGIT)
            if code.isdigit() and parse_dot(code, today, []) and code not in codes:
                codes.append(code)
    return codes


def verify_dot(analysis: SidewallAnalysis, image, ocr_texts=None, today: date | None = None,
               trust_ai_dot: bool = False) -> None:
    """Gemini localiza el DOT; PaddleOCR lee el recorte y confirma o corrige la fecha.

    Sin confirmación del OCR (no instalado, como en la nube, o no lee nada):
    - modelo de confianza (`trust_ai_dot`, gemini-pro-latest: 10/12 DOT sin inventar ninguno):
      se queda el DOT de la IA con el aviso `dot_from_ai`.
    - modelo ligero (flash-lite se inventaba cifras, IMG_5499, o las cambiaba, IMG_5509):
      el DOT va a null con `dot_unverified` y la propuesta en `notes`.
    Si el OCR lee otra fecha válida, manda el OCR (`dot_read_by_ocr`).

    `ocr_texts(imagen) -> list[str]` se inyecta en los tests; por defecto, PaddleOCR."""
    today = today or date.today()
    spec = analysis.spec
    suggestion = f"{spec.dot.week:02d}{spec.dot.year % 100:02d}" if spec.dot else None
    if suggestion is None and analysis.dot_bbox is None:
        return
    if ocr_texts is None:
        from .sidewall import ocr_texts_pil as ocr_texts
    codes = []
    if analysis.dot_bbox:
        crop = crop_box(image, analysis.dot_bbox)
        try:
            for angle in (0, 90, 270):
                codes = dot_codes_in_texts(ocr_texts(crop.rotate(angle, expand=True)), today)
                if codes:
                    break
        except Exception as error:  # noqa: BLE001 — sin PaddleOCR instalado: DOT sin verificar
            analysis.notes.append(f"dot_ocr_unavailable: {type(error).__name__}")
            codes = []
    if suggestion and suggestion in codes:
        return  # confirmado por el OCR
    if suggestion and not codes and trust_ai_dot:
        spec.warnings = [w for w in spec.warnings if not w.startswith("dot_")] + ["dot_from_ai"]
        return
    from .code_parser import parse_dot

    spec.warnings = [w for w in spec.warnings if not w.startswith("dot_")]
    if codes:
        spec.dot = parse_dot(codes[0], today, [])
        spec.warnings.append("dot_read_by_ocr")
    else:
        spec.dot = None
        spec.warnings.append("dot_unverified")
        if suggestion:
            analysis.notes.append(f"dot_suggestion: {suggestion}")
    if spec.raw_text:
        base = spec.raw_text.split(" DOT ")[0]
        spec.raw_text = f"{base} DOT {codes[0]}" if codes else base


def analyze_sidewall(image_path, use_paddle_fallback: bool = True) -> SidewallAnalysis:
    """Gemini primero; PaddleOCR solo si Gemini no responde (sin clave, error o sin red)."""
    from .sidewall import open_pil

    image = open_pil(image_path)
    analysis, notes = None, []
    if gemini.available():
        try:
            analysis = analyze_with_gemini(image)
            verify_dot(analysis, image, trust_ai_dot=gemini.trusted_for_dot(analysis.reader))
        except gemini.GeminiError as error:
            notes.append(f"gemini: {error}")
    else:
        notes.append("gemini: sin clave")

    if analysis is None:
        analysis = SidewallAnalysis(
            spec=TyreSpec(warnings=["size_not_read"]),
            condition=SidewallCondition(status="unknown", warnings=["sidewall_not_analyzed"]),
            reader="none",
        )
    # Respaldo solo si Gemini no respondió (sin clave, error, sin red). Si respondió y no vio la
    # medida, PaddleOCR tampoco la ha leído nunca en nuestras pruebas y cuesta ~2 min por foto.
    if use_paddle_fallback and analysis.reader == "none":
        from .sidewall import read_sidewall

        paddle = read_sidewall(image_path)
        if paddle.confidence > analysis.spec.confidence:
            analysis.spec, analysis.reader = paddle, f"paddleocr (respaldo de {analysis.reader})"
    analysis.notes = notes + analysis.notes
    return analysis
