"""Cloud Run job for an inspection video stored in Supabase."""

import argparse
import json
import logging
from pathlib import Path
from tempfile import TemporaryDirectory

from ai.vehicle360.detector import Segmenter
from ai.vehicle360.fetch_models import DETECTORS
from ai.vehicle360.hybrid import combine_video
from ai.vehicle360.refine import refine_run
from ai.vehicle360.scan import infer_video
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
    outputs = {}
    for name, model_filename in DETECTORS.items():
        target = root / name
        damage = Segmenter(models / model_filename, preoptimized=name == "cardd")
        result = infer_video(source, target, damage, parts, 2, 0.35, 0.3, 640)
        result["settings"] = {
            "fps": 2, "size": 640, "confidence": 0.35, "part_confidence": 0.3, "detector": name,
        }
        (target / "result.json").write_text(json.dumps(result), encoding="utf-8")
        outputs[name] = target
        del damage
    combined = root / "combined"
    combine_video(outputs["cardd"], outputs["colcar"], combined)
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
            source.write_bytes(bucket().download(video["storage_path"]))
            refined, result = analyze(source, root)
            frames = refined / "frames"
            damages = prepare_damages(result, frames, video["storage_path"].rsplit("/", 1)[0])
            reviews, gemini_status = review_walkaround(result["damages"] + result["review_only"], frames)
            for damage in damages:
                if damage["id"] in reviews:
                    damage["gemini_review"] = reviews[damage["id"]]
        job_update(inspection_id, {**video, "analysis_status": "done", "gemini_status": gemini_status, "updated_at": timestamp()},
                   "analysing", damages=damages)
    except Exception:
        logging.exception("Video analysis failed (%s).", video_id)
        job_update(inspection_id, {**video, "analysis_status": "failed", "updated_at": timestamp()}, "analysing")
        raise


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("inspection_id")
    parser.add_argument("video_id")
    args = parser.parse_args()
    run(args.inspection_id, args.video_id)
