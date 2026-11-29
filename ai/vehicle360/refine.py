import argparse
from collections import Counter
from functools import lru_cache
import json
import math
from pathlib import Path
import shutil

import cv2
import numpy as np

from ai.vehicle360.detector import Box
from ai.vehicle360.evidence import review_sort_key, select_views, views_for


def pixel_box(observation, size):
    width, height = size
    x, y, w, h = observation["evidence"]["bbox"]
    return Box(x * width, y * height, (x + w) * width, (y + h) * height)


# Too few keypoints surround a thin mark to follow the camera, so the search widens step by
# step up to this share of the frame.
CONTEXT_STEPS = (0, 0.08, 0.16)
# Boxes thinner than this share of the long side are padded before they are compared: a crack
# a dozen pixels wide stops overlapping itself after the slightest drift.
MIN_SIDE = 0.06
# When the motion between two frames cannot be estimated, a mark that is alone in both, half
# a second apart and about the same size, is taken to be the same mark.
LONE_GAP = 0.6
# A partial detection of the same mark can be half its size, so the size test is loose and the
# mark must also be near where it was: at most this far, in frame units, plus this much per second.
LONE_SIZE = 2.2
LONE_SHIFT = 0.10
LONE_SPEED = 0.5
LONE_SCORE = 0.2


def padded(box, side):
    grow_x = max(0, side - (box.x2 - box.x1)) / 2
    grow_y = max(0, side - (box.y2 - box.y1)) / 2
    return Box(box.x1 - grow_x, box.y1 - grow_y, box.x2 + grow_x, box.y2 + grow_y)


def camera_motion(box, margin_x, margin_y, first_points, first_desc, next_points, next_desc, matcher):
    local = np.flatnonzero(
        (first_points[:, 0] >= box.x1 - margin_x) & (first_points[:, 0] <= box.x2 + margin_x)
        & (first_points[:, 1] >= box.y1 - margin_y) & (first_points[:, 1] <= box.y2 + margin_y)
    )
    if len(local) < 6:
        return None
    pairs = matcher.knnMatch(first_desc[local], next_desc, k=2)
    matches = []
    for pair in pairs:
        if len(pair) != 2:
            continue
        best, alternative = pair
        if best.distance < 0.8 * alternative.distance:
            matches.append(best)
    if len(matches) < 6:
        return None
    before = np.float32([first_points[local[match.queryIdx]] for match in matches])
    after = np.float32([next_points[match.trainIdx] for match in matches])
    transform, inliers = cv2.estimateAffinePartial2D(before, after, ransacReprojThreshold=4)
    if transform is None or inliers.sum() < 6 or inliers.mean() < 0.35:
        return None
    if not 0.55 <= np.linalg.norm(transform[:, 0]) <= 1.65:
        return None
    return transform


def motion_overlap(previous, current, features, matcher):
    first_points, first_desc, first_size = features(previous["evidence"]["frame_url"])
    next_points, next_desc, next_size = features(current["evidence"]["frame_url"])
    if first_desc is None or next_desc is None or len(next_desc) < 2:
        return None
    box = pixel_box(previous, first_size)
    _, _, width, height = box.xywh()
    transform, tried = None, None
    for context in CONTEXT_STEPS:
        margins = max(width * 0.65, first_size[0] * context), max(height * 0.65, first_size[1] * context)
        if margins == tried:
            continue
        tried = margins
        transform = camera_motion(box, *margins, first_points, first_desc, next_points, next_desc, matcher)
        if transform is not None:
            break
    if transform is None:
        return None

    corners = np.float32([[(box.x1, box.y1), (box.x2, box.y1), (box.x1, box.y2), (box.x2, box.y2)]])
    projected = cv2.transform(corners, transform)[0]
    left, top = projected.min(axis=0)
    right, bottom = projected.max(axis=0)
    side = MIN_SIDE * max(next_size)
    return padded(Box(left, top, right, bottom), side).iou(padded(pixel_box(current, next_size), side))


def model_class(candidate):
    return candidate.get("model_class", "").replace("_", " ")


def lone_repeat(prior_view, current_view, label, crowd):
    """The only mark of its class in two consecutive frames, of similar size and not far apart."""
    gap = abs(prior_view["timestamp_s"] - current_view["timestamp_s"])
    if gap > LONE_GAP:
        return False
    if crowd[prior_view["frame_url"], label] != 1 or crowd[current_view["frame_url"], label] != 1:
        return False
    (x, y, width, height), (other_x, other_y, other_width, other_height) = prior_view["bbox"], current_view["bbox"]
    shift = math.hypot(x + width / 2 - other_x - other_width / 2, y + height / 2 - other_y - other_height / 2)
    return (
        shift <= LONE_SHIFT + LONE_SPEED * gap
        and max(width, other_width) <= LONE_SIZE * min(width, other_width)
        and max(height, other_height) <= LONE_SIZE * min(height, other_height)
    )


def duplicate_score(first, second, features, matcher, review_only, crowd):
    different_type = first["type"] != second["type"]
    if different_type and {first["type"], second["type"]} != {"scratch", "crack"}:
        return 0.0
    if review_only and model_class(first) != model_class(second):
        return 0.0
    different_part = first["part"] and second["part"] and first["part"] != second["part"]
    label = model_class(first)
    same_class = label == model_class(second)

    best = 0.0
    for prior_view in views_for(first):
        for current_view in views_for(second):
            gap = abs(prior_view["timestamp_s"] - current_view["timestamp_s"])
            if gap > 1.05:
                continue
            prior, current = {"evidence": prior_view}, {"evidence": current_view}
            if gap < 0.001:
                overlap = pixel_box(prior, (1, 1)).iou(pixel_box(current, (1, 1)))
                if overlap >= 0.75:
                    best = max(best, overlap)
                continue
            minimum = 0.45 if different_type or different_part else 0.20
            if different_part and not review_only:
                minimum = 0.55
            overlap = motion_overlap(prior, current, features, matcher)
            # A change in viewpoint can leave too few keypoints on one side of a match.
            if overlap is None:
                overlap = motion_overlap(current, prior, features, matcher)
            if overlap is None:
                if different_type or different_part:
                    continue
                overlap = pixel_box(prior, (1, 1)).iou(pixel_box(current, (1, 1)))
                minimum = 0.60
            if overlap >= minimum:
                best = max(best, overlap)
            # A fast sweep or a blurred frame leaves no reliable motion estimate.
            elif same_class and not different_part and lone_repeat(prior_view, current_view, label, crowd):
                best = max(best, LONE_SCORE)
    return best


def group_candidates(candidates, features, *, review_only=False):
    groups = []
    matcher = cv2.BFMatcher(cv2.NORM_HAMMING)
    crowd = Counter(
        (view["frame_url"], model_class(item)) for item in candidates for view in views_for(item)
    )
    for current in sorted(candidates, key=lambda item: item["evidence"]["timestamp_s"]):
        best_score, best_group = 0.0, None
        for group in groups:
            score = max(
                duplicate_score(previous, current, features, matcher, review_only, crowd) for previous in group
            )
            if score > best_score:
                best_score, best_group = score, group
        if best_group is None:
            groups.append([current])
        else:
            best_group.append(current)
    return groups


def refine_groups(groups):
    for group in groups:
        best = max(group, key=lambda item: (item["part"] is not None, item["confidence"]))
        yield {
            **best,
            "evidence_views": select_views(best["evidence"], [view for item in group for view in views_for(item)]),
            "supporting_observations": [
                {"candidate_id": item["id"], "confidence": item["confidence"], **item["evidence"]}
                for item in group
            ],
        }


def refine_run(source: Path, output: Path):
    previous = json.loads((source / "result.json").read_text(encoding="utf-8"))
    if "refinement" in previous:
        raise ValueError("Fes servir el resultat original del detector o del mode combinat.")
    candidates = previous["damages"]
    geometric, uncertain = [], []
    for item in candidates:
        if model_class(item) in {"glass shatter", "lamp broken"}:
            uncertain.append(item)
        else:
            geometric.append(item)

    orb = cv2.ORB_create(nfeatures=2400)

    @lru_cache(maxsize=24)
    def features(reference):
        path = source / "frames" / Path(reference).name
        data = np.frombuffer(path.read_bytes(), dtype=np.uint8)
        image = cv2.imdecode(data, cv2.IMREAD_GRAYSCALE)
        if image is None:
            raise ValueError(f"No es pot llegir el fotograma {path.name}.")
        scale = min(1, 896 / max(image.shape))
        reduced = cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
        points, descriptors = orb.detectAndCompute(reduced, None)
        height, width = reduced.shape
        return np.float32([point.pt for point in points]), descriptors, (width, height)

    refined = list(refine_groups(group_candidates(geometric, features)))
    review = [
        {**item, "review_reason": "glass_or_light_needs_confirmation"}
        for item in refine_groups(group_candidates(uncertain, features, review_only=True))
    ]
    refined.sort(key=review_sort_key)
    review.sort(key=review_sort_key)
    result = {
        **previous,
        "damages": refined,
        "review_only": review,
        "refinement": {
            "input_candidates": len(candidates),
            "merged_duplicates": len(candidates) - len(refined) - len(review),
            "separate_review_count": len(review),
        },
    }
    assets = output / "frames"
    output.mkdir(parents=True, exist_ok=False)
    assets.mkdir()
    references = {Path(view["frame_url"]).name for item in candidates for view in views_for(item)}
    for name in sorted(references):
        shutil.copyfile(source / "frames" / name, assets / name)
    (output / "result.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return result


def main():
    parser = argparse.ArgumentParser(description="Agrupa danys repetits i separa els avisos de vidre i fars.")
    parser.add_argument("source", type=Path, help="Carpeta d'un resultat amb JSON i fotogrames.")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    cv2.setNumThreads(2)
    try:
        result = refine_run(args.source, args.output)
    except (KeyError, OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")
    print(f"{len(result['damages'])} candidats principals, {len(result['review_only'])} per revisar a part.")


if __name__ == "__main__":
    main()
