"""Pie de rey dictado: Gemini escucha el audio y devuelve los mm de cada zona (docs/CONTRATO.md)."""

import os

from backend.app.gemini_json import ask_json

ZONES = ("inner_mm", "center_mm", "outer_mm")
AUDIO_TYPES = {"audio/webm", "audio/mp4", "audio/ogg", "audio/mpeg", "audio/wav", "audio/aac", "audio/x-m4a"}
MAX_AUDIO_BYTES = 5 * 1024 * 1024  # unos minutos de dictado; sobra para tres medidas

PROMPT = (
    "Transcribe solo lo que se oye en el audio. Puede ser el dictado de un mecánico que mide con un pie de rey "
    "la profundidad del dibujo de un neumático, en milímetros, en tres zonas: interior, centro y exterior (o "
    "«dentro», «medio», «fuera»; en español, catalán o inglés, con coma o punto decimal). "
    "Los talleres están en Cataluña: si suena a francés o a otra lengua romance, es catalán. En catalán, «u», «un» "
    "o «una» es 1, «dues» es 2 y «centre» es el centro. Ignora muletillas («a veure», «doncs», «eh», «bueno») y el aviso de que ya tiene las medidas («ya», «ja», «listo», «done»): «ya, 3, 4, 5» es interior 3, centro 4 y exterior 5. "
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
    # CALIPER_MODEL permite probar un modelo de audio (p. ej. gemini-3.5-transcribe) sin tocar el resto de Gemini.
    return measurements(ask_json(audio, mime, PROMPT, SCHEMA, model=os.getenv("CALIPER_MODEL") or None))


if __name__ == "__main__":
    # Autocomprobación de la validación (sin red): python -m backend.app.caliper
    heard = {"speech_detected": True, "transcript": "interior 2,1", "inner_mm": 2.1, "center_mm": None, "outer_mm": 31}
    assert measurements(heard) == {"transcript": "interior 2,1", "inner_mm": 2.1, "center_mm": None, "outer_mm": None}
    assert measurements({"speech_detected": True, "inner_mm": "3", "center_mm": 3, "outer_mm": -1})["center_mm"] == 3.0
    # Sin voz no se acepta ningún valor, aunque Gemini los devuelva.
    assert measurements({"speech_detected": False, "transcript": "interior 4,5", "inner_mm": 4.5})["inner_mm"] is None
    print("ok")
