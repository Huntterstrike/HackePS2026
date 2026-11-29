"""Una llamada a Gemini con un archivo (audio o imagen) y una respuesta JSON con esquema fijo."""

import json
import re
from base64 import b64encode
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from ai.vehicle360.gemini_review import settings


def ask_json(content: bytes, mime: str, prompt: str, schema: dict, timeout: int = 30, model: str | None = None) -> dict:
    """Devuelve el JSON de Gemini (con `model` o el de GEMINI_MODEL); ValueError si no está configurado o falla."""
    key, default_model = settings()
    model = model or default_model
    if not key:
        raise ValueError("Gemini no está configurado.")
    if not re.fullmatch(r"gemini-[a-zA-Z0-9.-]+", model):
        raise ValueError("GEMINI_MODEL no tiene un formato válido.")
    payload = {
        "contents": [{"parts": [
            {"inline_data": {"mime_type": mime, "data": b64encode(content).decode("ascii")}},
            {"text": prompt},
        ]}],
        "generationConfig": {"responseMimeType": "application/json", "responseSchema": schema, "temperature": 0},
    }
    request = Request(
        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "x-goog-api-key": key},
    )
    try:
        with urlopen(request, timeout=timeout) as response:
            result = json.load(response)
        candidate = result["candidates"][0]
        return json.loads("".join(part.get("text", "") for part in candidate["content"]["parts"] if not part.get("thought")))
    except HTTPError as error:
        raise ValueError(f"Gemini ha respondido con HTTP {error.code}.") from None
    except (URLError, TimeoutError, KeyError, IndexError, json.JSONDecodeError):
        raise ValueError("Gemini no ha devuelto una respuesta válida.") from None


BODY_TYPES = ("hatchback", "sedan", "suv")
COLORS = ("white", "black", "grey", "silver", "blue", "red", "green", "yellow", "orange", "brown", "beige", "other")
BODY_PROMPT = (
    "Mira el coche de la imagen (un fotograma de un vídeo alrededor del vehículo) y di qué carrocería tiene: "
    "hatchback (compacto o utilitario, con portón trasero y sin maletero saliente), sedan (berlina con maletero "
    "separado, o familiar) o suv (todocamino, monovolumen, furgoneta o pick-up: más alto que un turismo). "
    "Di también el color principal de la carrocería."
)


def classify_body(image: bytes) -> dict:
    """Carrocería (hatchback, sedan o suv) y color del coche de un fotograma del vídeo 360°."""
    reply = ask_json(image, "image/jpeg", BODY_PROMPT, {
        "type": "OBJECT", "required": ["body_type", "color"], "properties": {
            "body_type": {"type": "STRING", "enum": list(BODY_TYPES)}, "color": {"type": "STRING", "enum": list(COLORS)}},
    }, timeout=8)  # va dentro de /confirm: si tarda, se usa hatchback
    if reply.get("body_type") not in BODY_TYPES:
        raise ValueError("Carrocería no reconocida.")
    return {"body_type": reply["body_type"], "color": reply.get("color") if reply.get("color") in COLORS else None}
