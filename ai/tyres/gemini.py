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
# Neumáticos (flanco y banda). Comparativa del 28/11 con las 15 fotos de rueda entera validadas a
# mano (ai/tyres/data/labels_parking.csv), 2 intentos = 30 lecturas por modelo, DOT bien / mal / no visto:
#   3.5-flash-lite 12/11/7 · 3.8-flash 10/12/8 · pro-latest 16/4/10 · gemini-4-argon 21/8/1 ·
#   gemini-4-hydrogen 27/0/3 y 30/30 medidas. Se elige hydrogen: el mejor y más barato que el pro.
DEFAULT_TYRE_MODEL = "gemini-4-hydrogen"
ENV_FILE = Path(__file__).resolve().parents[2] / ".env"
MAX_SIDE = 2560  # el texto del flanco es pequeño: no bajar mucho la resolución


class GeminiError(RuntimeError):
    pass


def _local_env() -> dict:
    local = {}
    if ENV_FILE.is_file():
        for line in ENV_FILE.read_text(encoding="utf-8-sig").splitlines():
            key, _, value = line.partition("=")
            key = key.strip().removeprefix("export ")
            if key in {"GEMINI_API_KEY", "GEMINI_MODEL", "GEMINI_TYRE_MODEL"}:
                local[key] = value.strip().strip("\"'")
    return local


def settings() -> tuple[str, str]:
    local = _local_env()
    key = os.environ.get("GEMINI_API_KEY") or local.get("GEMINI_API_KEY", "")
    model = os.environ.get("GEMINI_MODEL") or local.get("GEMINI_MODEL") or DEFAULT_MODEL
    return key, model


def tyre_model() -> str:
    """Modelo para los neumáticos. Variable propia: GEMINI_MODEL lo comparte el 360."""
    local = _local_env()
    return os.environ.get("GEMINI_TYRE_MODEL") or local.get("GEMINI_TYRE_MODEL") or DEFAULT_TYRE_MODEL


def available() -> bool:
    return bool(settings()[0])


def jpeg_part(image, max_side: int = MAX_SIDE) -> dict:
    """Imagen PIL a parte inlineData JPEG, reducida al lado mayor indicado."""
    image = image.convert("RGB")
    image.thumbnail((max_side, max_side))
    buffer = BytesIO()
    image.save(buffer, "JPEG", quality=90)
    return {"inlineData": {"mimeType": "image/jpeg", "data": b64encode(buffer.getvalue()).decode("ascii")}}


def ask(parts: list[dict], schema: dict, timeout: float = 75, model: str | None = None) -> dict:
    """Llama a generateContent pidiendo JSON con el esquema dado y devuelve el JSON."""
    key, default_model = settings()
    model = model or default_model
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
