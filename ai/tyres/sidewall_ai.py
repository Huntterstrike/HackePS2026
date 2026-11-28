"""Flanco con Gemini: código de la rueda, DOT y estado del flanco en una sola llamada.

- Modelo: `gemini.tyre_model()` (por defecto gemini-4-hydrogen, ver gemini.py).
- El código que devuelve Gemini pasa por el parser del nivel 1 (validación y campos).
- El DOT sale con el aviso `dot_from_ai` (sin OCR que lo confirme; PaddleOCR se quitó el 28/11:
  con los modelos buenos solo confirmaba lo que ya estaba bien y costaba >1 GB y ~10 s por rueda).
- Nada se inventa: sin respuesta de la IA, medida sin leer y flanco `unknown`.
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


def mark_ai_dot(spec: TyreSpec) -> None:
    """El DOT lo lee la IA sin confirmación de OCR: se marca para que el mecánico lo vea.
    (Con gemini-4-hydrogen: 27/30 DOT bien y ninguno erróneo en las fotos validadas a mano.)"""
    if spec.dot is not None and "dot_from_ai" not in spec.warnings:
        spec.warnings.append("dot_from_ai")


def analyze_sidewall(image_path) -> SidewallAnalysis:
    """Código, DOT y estado del flanco con Gemini. Sin IA (sin clave, error o sin red) no se
    inventa nada: medida sin leer y flanco `unknown`, para meterlo a mano en la revisión."""
    from .images import open_pil

    image = open_pil(image_path)
    if not gemini.available():
        return no_ai_analysis("gemini: sin clave")
    try:
        analysis = analyze_with_gemini(image)
    except gemini.GeminiError as error:
        return no_ai_analysis(f"gemini: {error}")
    mark_ai_dot(analysis.spec)
    return analysis


def no_ai_analysis(note: str) -> SidewallAnalysis:
    return SidewallAnalysis(
        spec=TyreSpec(warnings=["size_not_read"]),
        condition=SidewallCondition(status="unknown", warnings=["sidewall_not_analyzed"]),
        reader="none", notes=[note],
    )
