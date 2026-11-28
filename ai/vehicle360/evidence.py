from itertools import combinations
import math

import cv2


MIN_VIEW_GAP = 0.45


def views_for(candidate):
    return candidate.get("evidence_views") or [candidate["evidence"]]


def separated(first, second):
    gap = abs(first["timestamp_s"] - second["timestamp_s"])
    return gap + 1e-9 >= MIN_VIEW_GAP


def select_views(primary, candidates):
    others = {}
    for view in candidates:
        if (
            view["frame_url"] == primary["frame_url"]
            or not separated(view, primary)
        ):
            continue
        existing = others.get(view["frame_url"])
        if existing is None or view.get("sharpness", 0) > existing.get("sharpness", 0):
            others[view["frame_url"]] = view

    ranked = sorted(
        others.values(), key=lambda view: (-view.get("sharpness", 0), view["timestamp_s"], view["frame_url"])
    )
    if not ranked:
        return [primary]

    pairs = [
        (first, second) for first, second in combinations(ranked, 2)
        if separated(first, second)
    ]
    if not pairs:
        return [primary, ranked[0]]
    best_pair = max(pairs, key=lambda pair: sum(view.get("sharpness", 0) for view in pair))
    return [primary, *best_pair]


def crop_sharpness(frame, bbox):
    height, width = frame.shape[:2]
    x, y, box_w, box_h = bbox
    x1, y1 = max(0, math.floor(x * width)), max(0, math.floor(y * height))
    x2, y2 = min(width, math.ceil((x + box_w) * width)), min(height, math.ceil((y + box_h) * height))
    if x2 - x1 < 3 or y2 - y1 < 3:
        return 0.0

    crop = frame[y1:y2, x1:x2]
    scale = min(1, 192 / max(crop.shape[:2]))
    if scale < 1:
        size = (max(3, round(crop.shape[1] * scale)), max(3, round(crop.shape[0] * scale)))
        crop = cv2.resize(crop, size, interpolation=cv2.INTER_AREA)
    gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
    return round(float(cv2.Laplacian(gray, cv2.CV_64F).var()), 2)


def review_sort_key(candidate):
    return (
        len(views_for(candidate)) < 2,
        candidate["part"] is None,
        -candidate["confidence"],
        candidate["evidence"]["timestamp_s"],
    )
