"""Pie de rey dictado: Gemini escucha el audio y devuelve los mm de cada zona (docs/CONTRATO.md)."""

import json
import re
from base64 import b64encode
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from ai.vehicle360.gemini_review import settings

ZONES = ("inner_mm", "center_mm", "outer_mm")
AUDIO_TYPES = {"audio/webm", "audio/mp4", "audio/ogg", "audio/mpeg", "audio/wav", "audio/aac", "audio/x-m4a"}
MAX_AUDIO_BYTES = 5 * 1024 * 1024  # unos minutos de dictado; sobra para tres medidas

PROMPT = (
    "Transcribe solo lo que se oye en el audio. Puede ser el dictado de un mecánico que mide con un pie de rey "
    "la profundidad del dibujo de un neumático, en milímetros, en tres zonas: interior, centro y exterior (o "
    "«dentro», «medio», «fuera»; en español, catalán o inglés, con coma o punto decimal). "
    "Primero indica en `speech_detected` si hay voz humana diciendo palabras. Si no hay voz (silencio, ruido, "
    "música), `speech_detected` es false, `transcript` vacío y las tres zonas null. "
    "Si hay voz, pon en `transcript` lo que dice literalmente y en cada zona el valor en mm que se dice; una zona "
    "que no se dice o no se entiende va a null. Nunca inventes ni supongas valores que no se oyen."
)
SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "speech_detected": {"type": "BOOLEAN"},
        "transcript": {"type": "STRING"},
        **{zone: {"type": "NUMBER", "nullable": True} for zone in ZONES},
    },
    "required": ["speech_detected", "transcript", *ZONES],
    "propertyOrdering": ["speech_detected", "transcript", *ZONES],
}


def measurements(reply: dict) -> dict:
    """Valida la respuesta de Gemini: cada zona es un número entre 0 y 30 mm o null; sin voz, todo null."""
    result = {"transcript": str(reply.get("transcript") or "")[:300]}
    if reply.get("speech_detected") is not True:
        return {"transcript": "", **dict.fromkeys(ZONES)}
    for zone in ZONES:
        value = reply.get(zone)
        result[zone] = round(float(value), 2) if isinstance(value, (int, float)) and 0 <= value <= 30 else None
    return result


def transcribe(audio: bytes, mime: str) -> dict:
    key, model = settings()
    if not key:
        raise ValueError("Gemini no está configurado.")
    if not re.fullmatch(r"gemini-[a-zA-Z0-9.-]+", model):
        raise ValueError("GEMINI_MODEL no tiene un formato válido.")
    payload = {
        "contents": [{"parts": [
            {"inline_data": {"mime_type": mime, "data": b64encode(audio).decode("ascii")}},
            {"text": PROMPT},
        ]}],
        "generationConfig": {"responseMimeType": "application/json", "responseSchema": SCHEMA, "temperature": 0},
    }
    request = Request(
        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "x-goog-api-key": key},
    )
    try:
        with urlopen(request, timeout=30) as response:
            result = json.load(response)
        candidate = result["candidates"][0]
        text = "".join(part.get("text", "") for part in candidate["content"]["parts"] if not part.get("thought"))
        return measurements(json.loads(text))
    except HTTPError as error:
        raise ValueError(f"Gemini ha respondido con HTTP {error.code}.") from None
    except (URLError, TimeoutError, KeyError, IndexError, json.JSONDecodeError):
        raise ValueError("No se ha podido transcribir el dictado.") from None


if __name__ == "__main__":
    # Autocomprobación de la validación (sin red): python -m backend.app.caliper
    heard = {"speech_detected": True, "transcript": "interior 2,1", "inner_mm": 2.1, "center_mm": None, "outer_mm": 31}
    assert measurements(heard) == {"transcript": "interior 2,1", "inner_mm": 2.1, "center_mm": None, "outer_mm": None}
    assert measurements({"speech_detected": True, "inner_mm": "3", "center_mm": 3, "outer_mm": -1})["center_mm"] == 3.0
    # Sin voz no se acepta ningún valor, aunque Gemini los devuelva.
    assert measurements({"speech_detected": False, "transcript": "interior 4,5", "inner_mm": 4.5})["inner_mm"] is None
    print("ok")
