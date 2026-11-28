import argparse
import json
import math
from dataclasses import replace
from pathlib import Path

import cv2

from ai.vehicle360.detector import Box, Observation, Segmenter, assign_part, damage_type, merge
from ai.vehicle360.evidence import crop_sharpness
from ai.vehicle360.fetch_models import DEFAULT_MODELS, DETECTORS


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


def infer_videos(video_path, detectors, part_model, fps, confidence, part_confidence, size, crops=False):
    tracks = {name: [] for name in detectors}
    outputs = {}
    for name, (output, _) in detectors.items():
        output.mkdir(parents=True, exist_ok=False)
        frames = output / "frames"
        frames.mkdir()
        outputs[name] = frames

    frames_analyzed = 0
    for index, seconds, frame in iter_frames(video_path, fps):
        frames_analyzed += 1
        panel_result = None
        encoded = None
        frame_name = f"{index:06d}.jpg"
        frame_url = f"frames/{frame_name}"
        for name, (_, damage_model) in detectors.items():
            if crops:
                candidates = detect_in_crops(frame, damage_model, size, confidence)
            else:
                damage_input, damage_transform = damage_model.prepare_input(frame, size)
                candidates, _ = damage_model.detect(damage_input, confidence)
            if not candidates:
                continue

            same_input = not crops and damage_model.fixed_size == part_model.fixed_size
            if panel_result is None:
                if same_input:
                    part_input, part_transform = damage_input, damage_transform
                else:
                    part_input, part_transform = part_model.prepare_input(frame, size)
                panels, prototypes = part_model.detect(part_input, part_confidence)
                panel_result = (panels, prototypes, part_transform, part_input.shape[2:])
            panels, prototypes, part_transform, part_shape = panel_result

            detector_tracks = tracks[name]
            for damage in candidates:
                bbox = damage.box.xywh() if crops else damage_transform.normalized(damage.box)
                x, y, w, h = bbox
                if w <= 0 or h <= 0:
                    continue
                original_box = damage.box if crops else Box(x, y, x + w, y + h)
                part_box = damage.box if same_input else part_transform.pixel_box(original_box)
                part = assign_part(part_box, panels, prototypes, part_shape)
                observation = Observation(seconds, damage, part, frame_name, bbox, crop_sharpness(frame, bbox))
                merge(detector_tracks, observation)

            if any(view["frame_url"] == frame_url for track in detector_tracks for view in track.views):
                if encoded is None:
                    ok, jpeg = cv2.imencode(".jpg", frame)
                    if not ok:
                        raise RuntimeError("No s'ha pogut desar el fotograma.")
                    encoded = jpeg.tobytes()
                (outputs[name] / frame_name).write_bytes(encoded)

    if not frames_analyzed:
        raise ValueError("El vídeo no conté fotogrames que es puguin llegir.")
    return {name: scan_result(tracks[name], frames, frames_analyzed) for name, frames in outputs.items()}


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
    parser.add_argument("--fps", type=float, default=2)
    parser.add_argument("--size", type=int, default=640, help="Mida del costat més llarg en píxels.")
    parser.add_argument("--crops", action="store_true", help="Analitza dos retalls solapats.")
    parser.add_argument("--confidence", type=float, default=0.35)
    parser.add_argument("--part-confidence", type=float, default=0.3)
    args = parser.parse_args()
    if not args.video.is_file():
        parser.error("El vídeo no existeix.")
    if not math.isfinite(args.fps) or args.fps <= 0:
        parser.error("--fps ha de ser un nombre positiu finit.")
    if not 0 < args.confidence < 1 or not 0 < args.part_confidence < 1:
        parser.error("El llindar de confiança ha d'estar entre 0 i 1.")

    if args.size < 320 or args.size > 1280 or args.size % 32:
        parser.error("--size ha de ser múltiple de 32 entre 320 i 1280.")

    damage_filename = DETECTORS[args.detector]
    for name in (damage_filename, "car_parts_seg.onnx"):
        if not (args.models / name).is_file():
            parser.error(f"Falten els models. Executa python -m ai.vehicle360.fetch_models --detector {args.detector}.")

    try:
        damage = Segmenter(args.models / damage_filename, preoptimized=args.detector == "cardd")
        if damage.fixed_size is not None and args.size != damage.fixed_size:
            parser.error(f"El detector {args.detector} requereix --size {damage.fixed_size}.")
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
