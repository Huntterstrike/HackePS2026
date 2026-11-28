from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image

from ai.vehicle360.gemini_review import ask_gemini, build_request, settings
from backend.app.walkaround import bucket


def review_candidate(damage, view):
    key, model = settings()
    if not key:
        raise ValueError("Gemini no está configurado.")
    with Image.open(BytesIO(bucket().download(view["storage_path"]))) as original:
        x, y, width, height = view["bbox"]
        left, top = max(0, x - width * 0.15), max(0, y - height * 0.15)
        right, bottom = min(1, x + width * 1.15), min(1, y + height * 1.15)
        cropped = original.crop((
            int(left * original.width), int(top * original.height),
            int(right * original.width), int(bottom * original.height),
        )).convert("RGB")
    cropped.thumbnail((960, 960))
    with TemporaryDirectory() as temp:
        directory = Path(temp)
        cropped.save(directory / "view.jpg", "JPEG")
        case = {"candidates": [{"id": damage["id"], "views": [{"id": "view-1", "file": "view.jpg"}]}]}
        payload, references = build_request(case, directory)
        result = ask_gemini(payload, references, key, model)
    return result["reviews"][0]
