from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
import logging
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from PIL import Image, ImageDraw

from ai.vehicle360.gemini_review import ask_gemini, build_request, settings
from backend.app.walkaround import bucket


log = logging.getLogger(__name__)
BATCH_SIZE = 4
# Shortest side of a crop, as a share of the frame's short side.
MIN_CONTEXT = 0.4


def widened(low, high, minimum):
    """Grows a 0-1 range around its centre to a minimum length, staying inside the frame."""
    if high - low >= minimum:
        return low, high
    low = min(max(0, (low + high - minimum) / 2), 1 - minimum)
    return low, low + minimum


def save_crop(image, bbox, target):
    x, y, width, height = bbox
    if width <= 0 or height <= 0:
        raise ValueError("Candidate has an empty bounding box")
    margin_x = min(0.12, max(0.045, width * 0.35))
    margin_y = min(0.12, max(0.045, height * 0.35))
    left, top = max(0, x - margin_x), max(0, y - margin_y)
    right, bottom = min(1, x + width + margin_x), min(1, y + height + margin_y)
    # A thin mark alone gives no clue of the part it is on.
    context = MIN_CONTEXT * min(image.width, image.height)
    left, right = widened(left, right, context / image.width)
    top, bottom = widened(top, bottom, context / image.height)
    # Keep a local crop even when the detector marks nearly the entire frame.
    if right - left > 0.9:
        left = min(0.1, max(0, x + width / 2 - 0.45))
        right = left + 0.9
    if bottom - top > 0.9:
        top = min(0.1, max(0, y + height / 2 - 0.45))
        bottom = top + 0.9
    origin_x, origin_y = int(left * image.width), int(top * image.height)
    cropped = image.crop((
        origin_x, origin_y, int(right * image.width), int(bottom * image.height),
    )).convert("RGB")
    # With context around it, the candidate has to be pointed out; the frame stays clear of the mark.
    gap = max(4, round(0.012 * min(image.width, image.height)))
    ImageDraw.Draw(cropped).rectangle(
        (
            x * image.width - origin_x - gap, y * image.height - origin_y - gap,
            (x + width) * image.width - origin_x + gap, (y + height) * image.height - origin_y + gap,
        ),
        outline=(255, 221, 0), width=max(2, gap // 4),
    )
    cropped.thumbnail((960, 960))
    cropped.save(target, "JPEG")


def review_candidate(damage, view):
    key, model = settings()
    if not key:
        raise ValueError("Gemini no está configurado.")
    with TemporaryDirectory() as temp:
        directory = Path(temp)
        with Image.open(BytesIO(bucket().download(view["storage_path"]))) as image:
            save_crop(image, view["bbox"], directory / "view.jpg")
        case = {"candidates": [{"id": damage["id"], "views": [{"id": "view-1", "file": "view.jpg"}]}]}
        payload, references = build_request(case, directory)
        result = ask_gemini(payload, references, key, model)
    return result["reviews"][0]


def review_batch(damages, frames, key, model):
    with TemporaryDirectory() as temp:
        directory = Path(temp)
        candidates = []
        for index, damage in enumerate(damages):
            views = []
            for number, view in enumerate(damage.get("evidence_views", [])[:3], 1):
                name = f"{index}-{number}.jpg"
                try:
                    with Image.open(frames / Path(view["frame_url"]).name) as image:
                        save_crop(image, view["bbox"], directory / name)
                except (OSError, ValueError):
                    log.warning("Skipped an unreadable 360 candidate view.")
                    continue
                views.append({"id": f"view-{number}", "file": name})
            if views:
                candidates.append({"id": damage["id"], "views": views})
        if not candidates:
            return []
        try:
            payload, references = build_request({"candidates": candidates}, directory)
            response = ask_gemini(payload, references, key, model, timeout=18)
        except (OSError, ValueError, KeyError, IndexError, TypeError):
            log.warning("Gemini could not review a batch of %d walkaround candidates.", len(candidates))
            return []
        return response["reviews"]


def review_walkaround(damages, frames):
    if not damages:
        return {}, "not_needed"
    key, model = settings()
    if not key:
        return {}, "unavailable"
    started = perf_counter()
    batches = [damages[i:i + BATCH_SIZE] for i in range(0, len(damages), BATCH_SIZE)]
    with ThreadPoolExecutor(max_workers=3) as executor:
        requests = executor.map(lambda batch: review_batch(batch, frames, key, model), batches)
        reviews = {item["candidate_id"]: {**item, "source": "automatic"} for items in requests for item in items}
    log.info("Gemini reviewed %d/%d walkaround candidates in %.2fs.", len(reviews), len(damages), perf_counter() - started)
    if len(reviews) == len(damages):
        return reviews, "complete"
    return reviews, "partial" if reviews else "unavailable"
