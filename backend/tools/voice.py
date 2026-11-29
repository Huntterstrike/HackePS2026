"""Genera una sola vez los audios de la guía por voz con ElevenLabs (frontend/public/voz/<idioma>/<clave>.mp3).

La app solo reproduce estos archivos: no llama a ElevenLabs, funciona sin red y no gasta créditos. Las medidas se
leen juntando trocitos («cinco» + «coma» + «cinco»). Necesita ELEVENLABS_API_KEY y ELEVENLABS_VOICE_ID en .env.

    python -m backend.tools.voice            # genera lo que falte
    python -m backend.tools.voice --force    # regenera todo (p. ej. al cambiar de voz)
"""

import json
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

from dotenv import dotenv_values

OUT = Path(__file__).resolve().parents[2] / "frontend" / "public" / "voz"
NUMBERS_ES = ["cero", "uno", "dos", "tres", "cuatro", "cinco", "seis", "siete", "ocho", "nueve", "diez", "once", "doce",
              "trece", "catorce", "quince", "dieciséis", "diecisiete", "dieciocho", "diecinueve", "veinte", "veintiuno",
              "veintidós", "veintitrés", "veinticuatro", "veinticinco", "veintiséis", "veintisiete", "veintiocho",
              "veintinueve", "treinta"]
NUMBERS_EN = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve",
              "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen", "twenty", "twenty-one",
              "twenty-two", "twenty-three", "twenty-four", "twenty-five", "twenty-six", "twenty-seven", "twenty-eight",
              "twenty-nine", "thirty"]
# Las claves las usa frontend/src/voice.js (catalán, sin voz: las voces gratuitas lo pronuncian mal). Ruedas en el orden de la inspección: di, dd, ti, td.
PHRASES = {
    "es": {
        "guide_on": "Guía por voz activada. Empieza por la foto del flanco.",
        "photo_sidewall": "Foto del flanco.",
        "photo_tread": "Ahora la banda.",
        "speak_now": "Avísame cuando tengas las medidas.",
        "saved": "Guardado.",
        "next_dd": "Pasa a la delantera derecha.",
        "next_ti": "Pasa a la trasera izquierda.",
        "next_td": "Pasa a la trasera derecha.",
        "to_video": "Ruedas listas. Ahora la vuelta: empieza delante del coche y rodéalo por su izquierda.",
        "repeat": "No te he entendido. Repite las tres medidas.",
        "low": "Por debajo del límite:",  # + la zona («Interior.») + low_photo
        "low_photo": "Haz una foto del pie de rey en esa ranura.",
        # Modo automático (una foto del testigo por ranura)
        "groove_1": "Foto de la ranura interior.",
        "groove_2": "Ahora la del centro.",
        "groove_3": "Y la exterior.",
        "measured": "Medido:",
        "check_lines": "Revisa las líneas y pulsa Siguiente.",
        "low_auto": "La foto de la ranura sirve de prueba.",
        "groove_retry": "No veo el testigo. Repite la foto más de cerca.",
        "review": "Todo listo. Revisa y confirma.",
        "inner": "Interior.",
        "center": "Centro.",
        "outer": "Exterior.",
        "comma": "coma",
        **{f"n{i}": word for i, word in enumerate(NUMBERS_ES)},
    },
    "en": {
        "guide_on": "Voice guidance on. Start with the sidewall photo.",
        "photo_sidewall": "Sidewall photo.",
        "photo_tread": "Now the tread.",
        "speak_now": "Tell me when you have the depths.",
        "saved": "Saved.",
        "next_dd": "Move to the front right tyre.",
        "next_ti": "Move to the rear left tyre.",
        "next_td": "Move to the rear right tyre.",
        "to_video": "Tyres done. Now the walkaround: start at the front of the car and go round it by its left side.",
        "repeat": "I didn't catch that. Please repeat the three depths.",
        "low": "Below the limit:",
        "low_photo": "Take a photo of the caliper in that groove.",
        "groove_1": "Photo of the inner groove.",
        "groove_2": "Now the centre one.",
        "groove_3": "And the outer one.",
        "measured": "Measured:",
        "check_lines": "Check the lines and tap Next.",
        "low_auto": "The groove photo is your evidence.",
        "groove_retry": "I can't see the wear bar. Take the photo again, closer.",
        "review": "All done. Review and confirm.",
        "inner": "Inner.",
        "center": "Centre.",
        "outer": "Outer.",
        "comma": "point",
        **{f"n{i}": word for i, word in enumerate(NUMBERS_EN)},
    },
}


def speak(text: str, lang: str, key: str, voice: str) -> bytes:
    request = urllib.request.Request(
        f"https://api.elevenlabs.io/v1/text-to-speech/{voice}?output_format=mp3_44100_64",
        data=json.dumps({"text": text, "model_id": "eleven_multilingual_v2", "language_code": lang}).encode(),
        headers={"xi-api-key": key, "Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=60) as response:
        return response.read()


# Silencio que deja ElevenLabs al principio y al final: al encadenar trocitos («cinco» + «coma» + «cinco») se acumula.
TRIM = ("silenceremove=start_periods=1:start_threshold=-45dB,areverse,"
        "silenceremove=start_periods=1:start_threshold=-45dB,areverse,apad=pad_dur=0.06")


def trim(path: Path):
    """Quita el silencio de los extremos (idempotente: un audio ya recortado no cambia)."""
    temp = path.with_suffix(".tmp.mp3")
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(path), "-af", TRIM, "-b:a", "64k", str(temp)], check=True)
    temp.replace(path)


def main(force: bool = False):
    env = dotenv_values(Path(__file__).resolve().parents[2] / ".env")
    key, voice = env.get("ELEVENLABS_API_KEY"), env.get("ELEVENLABS_VOICE_ID")
    if not key or not voice:
        sys.exit("Faltan ELEVENLABS_API_KEY o ELEVENLABS_VOICE_ID en .env")
    made = 0
    for lang, phrases in PHRASES.items():
        (OUT / lang).mkdir(parents=True, exist_ok=True)
        for name, text in phrases.items():
            path = OUT / lang / f"{name}.mp3"
            if path.exists() and not force:
                continue
            try:
                path.write_bytes(speak(text, lang, key, voice))
            except urllib.error.HTTPError as error:
                sys.exit(f"{lang}/{name}: ElevenLabs respondió {error.code}: {error.read()[:200].decode(errors='replace')}")
            made += 1
            print(f"{lang}/{name}.mp3")
    if shutil.which("ffmpeg"):
        for path in sorted(OUT.glob("*/*.mp3")):
            trim(path)
    else:
        print("Sin ffmpeg: los audios quedan sin recortar (la lectura de medidas irá más lenta).")
    print(f"{made} audios nuevos en {OUT}")


if __name__ == "__main__":
    main(force="--force" in sys.argv)
