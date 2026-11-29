"""Cloud Run job for an inspection video stored in Supabase."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import logging
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

import numpy as np

from ai.vehicle360.detector import Segmenter
from ai.vehicle360.fetch_models import DETECTORS, detector_weights
from ai.vehicle360.hybrid import combine_video
from ai.vehicle360.refine import refine_run
from ai.vehicle360.scan import CONFIDENCE, FPS, GPU_FPS, PART_CONFIDENCE, SIZE, infer_videos
from backend.app import config
from backend.app.common import db, first
from backend.app.gemini import review_walkaround
from backend.app.walkaround import bucket, job_update, timestamp


PART_LABELS = {
    "front_bumper": "parachoques delantero", "rear_bumper": "parachoques trasero",
    "hood": "capó", "roof": "techo", "trunk": "portón trasero",
    "windshield": "parabrisas", "rear_window": "luneta trasera",
}
DAMAGE_LABELS = {
    "scratch": "Rozadura", "dent": "Abolladura", "crack": "Grieta",
    "broken_part": "Posible rotura", "rim_scuff": "Rozadura de llanta",
}


def analyze(source, root):
    models = Path(config.WALKAROUND_MODELS)
    parts = Segmenter(models / "car_parts_seg.onnx")
    detectors = {
        name: (root / name, Segmenter(detector_weights(models, name), antialias=name == "cardd"))
        for name in DETECTORS
    }
    provider = detectors["cardd"][1].provider
    logging.info("Walkaround detectors run on %s.", provider)
    fps = {"cardd": GPU_FPS if provider == "CUDAExecutionProvider" else FPS, "colcar": FPS}
    results = infer_videos(source, detectors, parts, fps, CONFIDENCE, PART_CONFIDENCE, SIZE)
    for name, result in results.items():
        result["settings"] = {
            "fps": fps[name], "size": SIZE, "confidence": CONFIDENCE[name],
            "part_confidence": PART_CONFIDENCE, "detector": name,
        }
        (root / name / "result.json").write_text(json.dumps(result), encoding="utf-8")
    combined = root / "combined"
    combine_video(root / "cardd", root / "colcar", combined)
    refined = root / "refined"
    return refined, refine_run(combined, refined)


def prepare_damages(result, frames, prefix):
    storage = bucket()
    uploaded = set()
    output = []
    for damage in result["damages"] + result["review_only"]:
        views = []
        for view in damage.get("evidence_views", [])[:3]:
            name = Path(view["frame_url"]).name
            path = f"{prefix}/evidence/{name}"
            if path not in uploaded:
                storage.upload(path, (frames / name).read_bytes(), {"content-type": "image/jpeg", "upsert": "true"})
                uploaded.add(path)
            views.append({"storage_path": path, "timestamp_s": view["timestamp_s"], "bbox": view["bbox"]})
        part = damage.get("part")
        label = DAMAGE_LABELS.get(damage["type"], "Marca")
        part_label = PART_LABELS.get(part)
        output.append({
            "id": damage["id"], "type": damage["type"], "part": part, "severity": None,
            "confirmed": False, "review_status": "pending",
            "description": f"{label} en {part_label}." if part_label else f"{label} para revisar.",
            "evidence_views": views, "review_only": "review_reason" in damage,
        })
    return output


def run(inspection_id, video_id):
    row = first(db().table("inspections").select("id,video,status").eq("id", inspection_id).execute().data)
    video = row.get("video") if row else None
    if not video or video.get("id") != video_id or video.get("analysis_status") != "queued":
        return
    video = {**video, "analysis_status": "analysing", "updated_at": timestamp()}
    if not job_update(inspection_id, video, "queued"):
        return
    try:
        with TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / Path(video["storage_path"]).name
            started = perf_counter()
            source.write_bytes(bucket().download(video["storage_path"]))
            logging.info("Walkaround video downloaded in %.2fs.", perf_counter() - started)
            started = perf_counter()
            refined, result = analyze(source, root)
            logging.info("Walkaround detection and grouping finished in %.2fs.", perf_counter() - started)
            frames = refined / "frames"
            started = perf_counter()
            with ThreadPoolExecutor(max_workers=1) as executor:
                proposals = executor.submit(review_walkaround, result["damages"] + result["review_only"], frames)
                damages = prepare_damages(result, frames, video["storage_path"].rsplit("/", 1)[0])
                logging.info("Walkaround evidence uploaded in %.2fs.", perf_counter() - started)
                reviews, gemini_status = proposals.result()
            logging.info(
                "Walkaround evidence and Gemini finished in %.2fs (%d candidates; Gemini %s).",
                perf_counter() - started, len(damages), gemini_status,
            )
            for damage in damages:
                if damage["id"] in reviews:
                    damage["gemini_review"] = reviews[damage["id"]]
        job_update(inspection_id, {**video, "analysis_status": "done", "gemini_status": gemini_status, "updated_at": timestamp()},
                   "analysing", damages=damages)
    except Exception:
        logging.exception("Video analysis failed (%s).", video_id)
        job_update(inspection_id, {**video, "analysis_status": "failed", "updated_at": timestamp()}, "analysing")
        raise


def self_check():
    """Loads the scratch detector and times one blank frame, to check a deployment without an inspection."""
    started = perf_counter()
    detector = Segmenter(detector_weights(Path(config.WALKAROUND_MODELS), "cardd"), antialias=True)
    inputs, _ = detector.prepare_input(np.zeros((1280, 720, 3), dtype=np.uint8), SIZE)
    detector.detect(inputs, CONFIDENCE["cardd"])  # the first run includes one-off setup
    ready = perf_counter()
    detector.detect(inputs, CONFIDENCE["cardd"])
    logging.info(
        "Walkaround self-check: %s, %.0f ms per frame, ready in %.1fs.",
        detector.provider, (perf_counter() - ready) * 1000, ready - started,
    )


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, stream=sys.stdout)
    parser = argparse.ArgumentParser()
    parser.add_argument("inspection_id", nargs="?")
    parser.add_argument("video_id", nargs="?")
    parser.add_argument("--self-check", action="store_true", help="Check the detector and exit.")
    args = parser.parse_args()
    if args.self_check:
        self_check()
    elif args.inspection_id and args.video_id:
        run(args.inspection_id, args.video_id)
    else:
        parser.error("inspection_id and video_id are required.")
