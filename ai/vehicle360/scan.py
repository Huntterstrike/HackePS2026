import argparse
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import json
import math
from pathlib import Path

import cv2

from ai.vehicle360.detector import (
    Box, Observation, Segmenter, assign_part, available_cpus, damage_type, merge, session_threads,
)
from ai.vehicle360.evidence import crop_sharpness
from ai.vehicle360.fetch_models import DEFAULT_MODELS, DETECTORS, detector_weights


FPS = 2
# With a GPU the scratch detector looks twice as often: it sees fine marks in few frames.
GPU_FPS = 4
# On sharp phone footage 960 px finds about twice the real marks of 640 px, with fewer false alarms.
# Smaller recordings are enlarged to it too: at their own size compression noise adds false marks.
SIZE = 960
PART_SIZE = 640
# The review that follows discards most false marks, so the scratch detector can be more sensitive.
CONFIDENCE = {"cardd": 0.30, "colcar": 0.35}
PART_CONFIDENCE = 0.3


def iter_frames(video_path, sample_fps):
    capture = cv2.VideoCapture(str(video_path))
    try:
        if not capture.isOpened():
            raise ValueError(f"No s'ha pogut obrir el vídeo: {video_path}")
        native_fps = capture.get(cv2.CAP_PROP_FPS)
        if not math.isfinite(native_fps) or native_fps <= 0:
            raise ValueError("La freqüència de fotogrames del vídeo no és vàlida.")
        interval = 1 / min(sample_fps, native_fps)
        next_sample = 0
        index = 0
        while capture.grab():
            estimated_seconds = index / native_fps
            if estimated_seconds + 1e-6 >= next_sample:
                ok, frame = capture.retrieve()
                if ok:
                    timestamp = capture.get(cv2.CAP_PROP_POS_MSEC) / 1000
                    seconds = timestamp if math.isfinite(timestamp) and timestamp > 0 else estimated_seconds
                    yield index, seconds, frame
                next_sample += interval
            index += 1
    finally:
        capture.release()


def crop_windows(width, height):
    if height >= width:
        length = math.ceil(height * 0.6)
        return ((0, 0, width, length), (0, height - length, width, height))
    length = math.ceil(width * 0.6)
    return ((0, 0, length, height), (width - length, 0, width, height))


def detect_in_crops(frame, model, size, confidence):
    height, width = frame.shape[:2]
    candidates = []
    for x1, y1, x2, y2 in crop_windows(width, height):
        tile = frame[y1:y2, x1:x2]
        inputs, transform = model.prepare_input(tile, size)
        detections, _ = model.detect(inputs, confidence)
        tile_h, tile_w = tile.shape[:2]
        for damage in detections:
            nx, ny, nw, nh = transform.normalized(damage.box)
            if nw <= 0 or nh <= 0:
                continue
            box = Box(
                (x1 + nx * tile_w) / width,
                (y1 + ny * tile_h) / height,
                (x1 + (nx + nw) * tile_w) / width,
                (y1 + (ny + nh) * tile_h) / height,
            )
            candidates.append(replace(damage, box=box, coefficients=None))

    unique = []
    for candidate in sorted(candidates, key=lambda item: item.score, reverse=True):
        if not any(candidate.label == existing.label and candidate.box.iou(existing.box) >= 0.35
                   for existing in unique):
            unique.append(candidate)
    return unique


def infer_video(
    video_path, output, damage_model, part_model, fps, confidence, part_confidence, size, crops=False
):
    return infer_videos(
        video_path, {"single": (output, damage_model)}, part_model, fps, confidence, part_confidence, size, crops
    )["single"]


def detect_frame(frame, model, size, confidence, crops):
    """Detections with boxes normalized to the frame."""
    if crops:
        return detect_in_crops(frame, model, size, confidence)
    inputs, transform = model.prepare_input(frame, size)
    detections, _ = model.detect(inputs, confidence)
    found = []
    for damage in detections:
        x, y, w, h = transform.normalized(damage.box)
        if w > 0 and h > 0:
            found.append(replace(damage, box=Box(x, y, x + w, y + h), coefficients=None))
    return found


def infer_videos(video_path, detectors, part_model, fps, confidence, part_confidence, size, crops=False):
    """`fps` and `confidence` are one value or one per detector; `size` is the long side for the
    damage detectors, while panels keep the size their model was trained at."""
    rates = fps if isinstance(fps, dict) else dict.fromkeys(detectors, fps)
    thresholds = confidence if isinstance(confidence, dict) else dict.fromkeys(detectors, confidence)
    fastest = max(rates.values())
    strides = {name: max(1, round(fastest / rate)) for name, rate in rates.items()}
    part_size = min(PART_SIZE, size)
    tracks = {name: [] for name in detectors}
    outputs = {}
    for name, (output, _) in detectors.items():
        output.mkdir(parents=True, exist_ok=False)
        frames = output / "frames"
        frames.mkdir()
        outputs[name] = frames

    # Inference releases the GIL, so with enough cores the detectors run side by side.
    side_by_side = len(detectors) > 1 and available_cpus() >= len(detectors) * session_threads()
    analyzed = dict.fromkeys(detectors, 0)
    with ThreadPoolExecutor(max_workers=len(detectors) if side_by_side else 1) as pool:
        for position, (index, seconds, frame) in enumerate(iter_frames(video_path, fastest)):
            jobs = {
                name: pool.submit(detect_frame, frame, damage_model, size, thresholds[name], crops)
                for name, (_, damage_model) in detectors.items() if position % strides[name] == 0
            }
            for name in jobs:
                analyzed[name] += 1
            panel_result = None
            encoded = None
            frame_name = f"{index:06d}.jpg"
            frame_url = f"frames/{frame_name}"
            for name, job in jobs.items():
                candidates = job.result()
                if not candidates:
                    continue
                if panel_result is None:
                    part_input, part_transform = part_model.prepare_input(frame, part_size)
                    panels, prototypes = part_model.detect(part_input, part_confidence)
                    panel_result = (panels, prototypes, part_transform, part_input.shape[2:])
                panels, prototypes, part_transform, part_shape = panel_result

                detector_tracks = tracks[name]
                for damage in candidates:
                    bbox = damage.box.xywh()
                    part = assign_part(part_transform.pixel_box(damage.box), panels, prototypes, part_shape)
                    observation = Observation(seconds, damage, part, frame_name, bbox, crop_sharpness(frame, bbox))
                    merge(detector_tracks, observation)

                if any(view["frame_url"] == frame_url for track in detector_tracks for view in track.views):
                    if encoded is None:
                        ok, jpeg = cv2.imencode(".jpg", frame)
                        if not ok:
                            raise RuntimeError("No s'ha pogut desar el fotograma.")
                        encoded = jpeg.tobytes()
                    (outputs[name] / frame_name).write_bytes(encoded)

    if not any(analyzed.values()):
        raise ValueError("El vídeo no conté fotogrames que es puguin llegir.")
    return {name: scan_result(tracks[name], frames, analyzed[name]) for name, frames in outputs.items()}


def scan_result(tracks, frames, frames_analyzed):
    selected_frames = {Path(view["frame_url"]).name for track in tracks for view in track.views}
    for path in frames.glob("*.jpg"):
        if path.name not in selected_frames:
            path.unlink()

    damages = []
    for index, track in enumerate(sorted(tracks, key=lambda track: track.best.seconds), 1):
        observation = track.best
        damage = observation.damage
        damages.append({
            "id": f"dmg_{index:03d}",
            "type": damage_type(damage.label),
            "model_class": damage.label,
            "part": observation.part,
            "severity": None,
            "confidence": round(damage.score, 4),
            "source": "auto",
            "confirmed": False,
            "evidence": observation.view(),
            "evidence_views": track.views,
        })
    return {"frames_analyzed": frames_analyzed, "damages": damages}


def main():
    parser = argparse.ArgumentParser(description="Detecció local de danys en un vídeo 360°.")
    parser.add_argument("video", type=Path)
    parser.add_argument("--output", type=Path, required=True, help="Directori nou per al JSON i els fotogrames.")
    parser.add_argument("--models", type=Path, default=DEFAULT_MODELS)
    parser.add_argument("--detector", choices=DETECTORS, default="cardd")
    parser.add_argument("--fps", type=float, default=FPS)
    parser.add_argument("--size", type=int, default=SIZE, help="Mida del costat més llarg en píxels.")
    parser.add_argument("--crops", action="store_true", help="Analitza dos retalls solapats.")
    parser.add_argument("--confidence", type=float, help="Per defecte, el llindar propi de cada detector.")
    parser.add_argument("--part-confidence", type=float, default=PART_CONFIDENCE)
    args = parser.parse_args()
    if not args.video.is_file():
        parser.error("El vídeo no existeix.")
    if not math.isfinite(args.fps) or args.fps <= 0:
        parser.error("--fps ha de ser un nombre positiu finit.")
    if args.confidence is None:
        args.confidence = CONFIDENCE[args.detector]
    if not 0 < args.confidence < 1 or not 0 < args.part_confidence < 1:
        parser.error("El llindar de confiança ha d'estar entre 0 i 1.")

    if args.size < 320 or args.size > 1280 or args.size % 32:
        parser.error("--size ha de ser múltiple de 32 entre 320 i 1280.")

    damage_weights = detector_weights(args.models, args.detector)
    for path in (damage_weights, args.models / "car_parts_seg.onnx"):
        if not path.is_file():
            parser.error(f"Falten els models. Executa python -m ai.vehicle360.fetch_models --detector {args.detector}.")

    try:
        # A fixed-input detector such as ColCar keeps its own size whatever --size says.
        damage = Segmenter(damage_weights, antialias=args.detector == "cardd")
        parts = Segmenter(args.models / "car_parts_seg.onnx")
        result = infer_video(args.video, args.output, damage, parts, args.fps,
                             args.confidence, args.part_confidence, args.size, args.crops)
        result["settings"] = {
            "fps": args.fps, "size": args.size, "confidence": args.confidence,
            "part_confidence": args.part_confidence, "crops": args.crops, "detector": args.detector,
        }
        (args.output / "result.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    except (OSError, RuntimeError, ValueError) as error:
        parser.exit(1, f"{error}\n")
    print(f"{result['frames_analyzed']} fotogrames, {len(result['damages'])} candidats. {args.output}")


if __name__ == "__main__":
    main()
