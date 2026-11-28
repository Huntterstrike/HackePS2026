"""Cliente mínimo de Gemini por REST (mismo patrón que ai/vehicle360/gemini_review.py).

La clave y el modelo salen del entorno o del `.env` local de la raíz del repo, que no se sube.
Nunca se imprime la clave.
"""

import json
import os
import re
from base64 import b64encode
from io import BytesIO
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

DEFAULT_MODEL = "gemini-3.1-flash-lite"
ENV_FILE = Path(__file__).resolve().parents[2] / ".env"
MAX_SIDE = 2560  # el texto del flanco es pequeño: no bajar mucho la resolución


class GeminiError(RuntimeError):
    pass


def settings() -> tuple[str, str]:
    local = {}
    if ENV_FILE.is_file():
        for line in ENV_FILE.read_text(encoding="utf-8-sig").splitlines():
            key, _, value = line.partition("=")
            key = key.strip().removeprefix("export ")
            if key in {"GEMINI_API_KEY", "GEMINI_MODEL"}:
                local[key] = value.strip().strip("\"'")
    key = os.environ.get("GEMINI_API_KEY") or local.get("GEMINI_API_KEY", "")
    model = os.environ.get("GEMINI_MODEL") or local.get("GEMINI_MODEL") or DEFAULT_MODEL
    return key, model


def available() -> bool:
    return bool(settings()[0])


def jpeg_part(image, max_side: int = MAX_SIDE) -> dict:
    """Imagen PIL a parte inlineData JPEG, reducida al lado mayor indicado."""
    image = image.convert("RGB")
    image.thumbnail((max_side, max_side))
    buffer = BytesIO()
    image.save(buffer, "JPEG", quality=90)
    return {"inlineData": {"mimeType": "image/jpeg", "data": b64encode(buffer.getvalue()).decode("ascii")}}


def ask(parts: list[dict], schema: dict, timeout: float = 75) -> dict:
    """Llama a generateContent pidiendo JSON con el esquema dado y devuelve el JSON."""
    key, model = settings()
    if not key:
        raise GeminiError("Falta GEMINI_API_KEY en el entorno o en el .env local.")
    if not re.fullmatch(r"gemini-[a-zA-Z0-9.-]+", model):
        raise GeminiError("GEMINI_MODEL no tiene un formato válido.")
    payload = {
        "contents": [{"role": "user", "parts": parts}],
        "generationConfig": {"responseMimeType": "application/json", "responseJsonSchema": schema,
                             "temperature": 0},
    }
    request = Request(
        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "x-goog-api-key": key},
    )
    try:
        with urlopen(request, timeout=timeout) as response:
            result = json.load(response)
    except HTTPError as error:
        raise GeminiError(f"Gemini respondió HTTP {error.code}.") from None
    except (URLError, TimeoutError):
        raise GeminiError("No se pudo completar la petición a Gemini.") from None
    try:
        candidate = result["candidates"][0]
        if candidate.get("finishReason") != "STOP":
            raise GeminiError(f"Respuesta incompleta de Gemini ({candidate.get('finishReason')}).")
        text = "".join(p.get("text", "") for p in candidate["content"]["parts"] if not p.get("thought"))
        return json.loads(text)
    except (KeyError, IndexError, TypeError, json.JSONDecodeError):
        raise GeminiError("Respuesta de Gemini no válida.") from None
